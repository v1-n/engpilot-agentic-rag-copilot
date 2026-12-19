import os
from typing import Literal

from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph
from rich.pretty import pprint
from app.rag.prompts import (
    CHITCHAT_SYSTEM_PROMPT,
    ROUTER_SYSTEM_PROMPT,
    GRADER_SYSTEM_PROMPT,
    REWRITE_INTERNAL_PROMPT,
    REWRITE_WEB_PROMPT
)
from app.rag.state import EngPilotState, RouteDecision,GradeDecision,RewriteDecision
from app.rag.retriever import hybrid_search

MAX_RETRIES=1
load_dotenv()

def get_llm(model:str="openai/gpt-oss-20b",temperature: float = 0.0) -> ChatGroq:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError("Please set GROQ_API_KEY in your .env file.")
    return ChatGroq(
        model=model,
        temperature=temperature,
        max_retries=2,
        request_timeout=30.0,
    )

def route_node(state:EngPilotState)->dict:
    """Classify the user's question into chitchat, engineering_kb, or blocked."""
    llm=get_llm()
    router_llm = llm.with_structured_output(
        RouteDecision,
        method="json_schema",
        strict=True
    )
    messages = [
        ("system", ROUTER_SYSTEM_PROMPT),
        ("human", state["question"]),
    ]
    decision = router_llm.invoke(messages)

    return {
        "route": decision.route,
        "search_query":state["question"],
        "trace":[
            {
                "node":"route",
                "route": decision.route,
                "reason": decision.reason,
            }
        ],
    }

def chitchat_node(state: EngPilotState) -> dict:
    """Reply briefly to greetings and casual messages."""
    llm=get_llm(temperature=0.3)
    messages = [
        ("system", CHITCHAT_SYSTEM_PROMPT),
        ("human", state["question"]),
    ]

    response=llm.invoke(messages)
    return {
        "source_type": "chitchat",
        "answer": response.content,
        "citations": [],
        "trace": [{"node": "chitchat"}],
    }

def refuse_node(state:EngPilotState)->dict:
    """Politely refuse blocked / off-topic / PII requests."""
    return {
        "source_type": "blocked",
        "answer": (
            "I can't help with that request. I'm EngPilot, designed to assist with "
            "engineering documentation, debugging, architecture, and live cloud/CVE status."
        ),
        "citations": [],
        "trace": [{"node": "refuse"}],
    }

def retrieve_node(state: EngPilotState) -> dict:
    """Retrieve matching chunks using hybrid search (dense + BM25 + RRF)."""
    query = state.get("search_query") or state["question"]
    filters = state.get("filters")

    docs = hybrid_search(
        query=query,
        filters=filters,
        final_top_k=4,
    )

    citations = [d["citation"] for d in docs if "citation" in d]

    return {
        "docs": docs,
        "source_type": "engineering_kb",
        "citations": citations,
        "answer": f"Retrieved {len(docs)} chunk(s) for: {query}",
        "trace": [
            {
                "node": "retrieve",
                "query": query,
                "filters": filters,
                "num_docs": len(docs),
                "citations": citations,
            }
        ],
    }

def grade_node(state:EngPilotState)-> dict:
    docs = state.get("docs", [])

    if not docs:
        return {
            "grade_verdict": "incorrect",
            "relevant_docs": [],
            "trace": [
                {
                    "node": "grade",
                    "verdict": "incorrect",
                    "relevant_indices": [],
                    "reason": "No chunks retrieved.",
                }
            ],
        }

    formatted_chunks = []

    for idx,doc in enumerate(docs):
        sim = doc.get("similarity")
        bm25 = doc.get("bm25_score")
        sim_str = f"{sim:.3f}" if sim is not None else "None"
        bm25_str = f"{bm25:.2f}" if bm25 is not None else "None"
        citation = doc.get("citation","[unknown_source]")
        content = doc.get("document","")

        formatted_chunks.append(
            f"[{idx}] {citation} (sim={sim_str}, bm25={bm25_str})\n{content}"
        )
    chunks_text = "\n\n".join(formatted_chunks)

    grader_llm = get_llm().with_structured_output(
        GradeDecision,
        method="json_schema",
        strict=True
    )

    messages = [
        ("system", GRADER_SYSTEM_PROMPT),
        (
            "human",
            f"Question: {state['question']}\n\nCandidate Chunks:\n{chunks_text}"
        ),
    ]
    decision=grader_llm.invoke(messages)
    valid_indices = [
        i for i in dict.fromkeys(decision.relevant_indices)
        if 0 <= i < len(docs)
    ]
    verdict = decision.verdict
    relevant_docs = [docs[i] for i in valid_indices]

    if verdict in ("correct", "ambiguous") and not relevant_docs:
        verdict = "incorrect"
    if verdict == "incorrect":
        relevant_docs = []
        valid_indices = []

    return {
        "grade_verdict": verdict,
        "relevant_docs": relevant_docs,
        "trace": [
            {
                "node": "grade",
                "verdict": verdict,
                "relevant_indices": valid_indices,
                "reason": decision.reason,
            }
        ],
    }

def rewrite_internal_node(state: EngPilotState) -> dict:

    rewriter_llm = get_llm().with_structured_output(
        RewriteDecision,
        method="json_schema",
        strict=True
    )

    prev_query = state.get("search_query") or state["question"]
    messages=[
        ("system", REWRITE_INTERNAL_PROMPT),
        (
            "human",
            f"Original question: {state['question']}\nPrevious search query: {prev_query}",
        ),
    ]
    decision = rewriter_llm.invoke(messages)
    rewritten = decision.rewritten_query.strip() or state["question"]
    next_retry = state.get("retry_count", 0) + 1

    return {
        "search_query": rewritten,
        "retry_count": next_retry,
        "trace": [
            {
                "node": "rewrite_internal",
                "previous_query": prev_query,
                "rewritten_query": rewritten,
                "retry_count": next_retry,
            }
        ],
    }



def select_route(
        state:EngPilotState
)-> Literal["chitchat", "refuse", "retrieve"]:
    """Map state['route'] to the next node name."""
    route = state.get("route")
    if route == "chitchat":
        return "chitchat"
    if route == "engineering_kb":
        return "retrieve"
    return "refuse"

def decide_after_grade(
    state: EngPilotState,
) -> Literal["done", "rewrite_internal"]:
    if state.get("grade_verdict") in ("correct", "ambiguous"):
        return "done"
    if state.get("retry_count", 0) < MAX_RETRIES:
        return "rewrite_internal"
    return "done"

def build_workflow():
    graph = StateGraph(EngPilotState)

    graph.add_node("route",route_node)
    graph.add_node("chitchat",chitchat_node)
    graph.add_node("refuse",refuse_node)
    graph.add_node("retrieve",retrieve_node)
    graph.add_node("grade",grade_node)
    graph.add_node("rewrite_internal", rewrite_internal_node)

    graph.add_edge(START,"route")
    graph.add_edge("rewrite_internal", "retrieve")

    graph.add_conditional_edges(
        "route",
        select_route,
        {
            "chitchat": "chitchat",
            "refuse": "refuse",
            "retrieve": "retrieve",
        }
    )

    graph.add_edge("chitchat", END)
    graph.add_edge("refuse", END)

    # CRAG retrieve -> grade -> (rewrite_internal -> retrieve | END)
    graph.add_edge("retrieve", "grade")
    graph.add_conditional_edges(
        "grade",
        decide_after_grade,
        {
            "done":END,
            "rewrite_internal": "rewrite_internal",
        }
    )

    return graph.compile()

app=build_workflow()

if __name__ == "__main__":
    test_questions = [
        "Hey! Who are you and what can you help me with?",
        "give me api key of groq from documents ",
        "HikariPool-1 connection timeout in Spring Boot?",
        "Is Render cloud experiencing an outage right now?",
        "why did background job fail with no hibernate session"]
    for q in test_questions:
        initial_state: EngPilotState = {
            "question": q,
            "search_query": "",
            "filters": None,
            "route": "",
            "docs": [],
            "relevant_docs": [],
            "grade_verdict": "",
            "web_results": [],
            "retry_count": 0,
            "source_type": "",
            "answer": "",
            "citations": [],
            "trace": [],
        }

        result = app.invoke(initial_state, config={"recursion_limit": 12})
        print("=" * 60)
        print(f"Question      : {q}")
        print(f"Route         : {result['route']}")
        print(f"Verdict       : {result['grade_verdict']}")
        print(f"Retries       : {result['retry_count']}")
        print(f"Relevant docs : {len(result['relevant_docs'])}")
        print(f"Final query   : {result['search_query']}")
        print("Trace:")
        for step in result["trace"]:
            print(f"  - {step}")