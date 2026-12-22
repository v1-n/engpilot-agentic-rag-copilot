import os
from typing import Literal

from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph
from app.rag.prompts import (
    CHITCHAT_SYSTEM_PROMPT,
    ROUTER_SYSTEM_PROMPT,
    GRADER_SYSTEM_PROMPT,
    REWRITE_INTERNAL_PROMPT,
    REWRITE_WEB_PROMPT,
    GENERATE_SYSTEM_PROMPT
)
from app.rag.state import EngPilotState, RouteDecision,GradeDecision,RewriteDecision
from app.rag.retriever import ALLOWED_ROLES, hybrid_search
from app.services.web_search import search_web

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
    question = state["question"].strip()
    if not question:
        return {
            "route": "blocked",
            "allow_web": False,
            "search_query": "",
            "trace": [{"node": "route", "route": "blocked","allow_web": False, "reason": "Empty query"}],
        }

    llm=get_llm()
    router_llm = llm.with_structured_output(
        RouteDecision,
        method="json_schema",
        strict=True
    )
    messages = [
        ("system", ROUTER_SYSTEM_PROMPT),
        ("human", question),
    ]
    decision = router_llm.invoke(messages)

    return {
        "route": decision.route,
        "allow_web": decision.allow_web,
        "search_query":state["question"],
        "trace":[
            {
                "node":"route",
                "allow_web": decision.allow_web,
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
    role = state.get("role", "developer")

    docs = hybrid_search(
        query=query,
        filters=filters,
        final_top_k=4,
        role=role,
    )

    citations = [d["citation"] for d in docs if "citation" in d]

    return {
        "docs": docs,
        "trace": [
            {
                "node": "retrieve",
                "query": query,
                "filters": filters,
                "role": role,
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
            f"Question: {state['question']}\n\nCandidate Chunks:\n<context>\n{chunks_text}\n</context>",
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

def web_search_node(state:EngPilotState)->dict:
    rewriter_llm = get_llm().with_structured_output(
        RewriteDecision,
        method="json_schema",
        strict=True
    )
    messages = [
        ("system", REWRITE_WEB_PROMPT),
        ("human", state["question"]),
    ]
    decision = rewriter_llm.invoke(messages)
    web_query = decision.rewritten_query.strip() or state["question"]
    web_results = search_web(web_query, max_results=3)

    if web_results is None:
        return {
            "web_results": [],
            "web_error": True,
            "trace": [
                {
                    "node": "web_search",
                    "query": web_query,
                    "num_results": 0,
                    "web_error": True,
                }
            ],
        }

    return {
        "web_results": web_results,
        "web_error": False,
        "trace": [
            {
                "node": "web_search",
                "query": web_query,
                "num_results": len(web_results),
                "web_error": False,
            }
        ],
    }

def generate_node(state: EngPilotState) -> dict:
    relevant_docs = state.get("relevant_docs", [])
    web_results = state.get("web_results", [])

    # 1. No-evidence safety guard
    if not relevant_docs and not web_results:
        if state.get("web_error"):
            return {
                "source_type": "web_unavailable",
                "citations": [],
                "answer": (
                    "External web search is unavailable right now, and the internal "
                    "knowledge base did not have enough evidence to answer this question."
                ),
                "trace": [
                    {
                        "node": "generate",
                        "source_type": "web_unavailable",
                        "reason": "No KB docs and web_error=True.",
                    }
                ],
            }
        return {
            "source_type": "refused",
            "citations": [],
            "answer": (
                "I couldn't find enough reliable evidence in the internal knowledge base "
                "or external web search to answer your question safely."
            ),
            "trace": [
                {
                    "node": "generate",
                    "source_type": "refused",
                    "reason": "No relevant KB chunks or web results available.",
                }
            ],
        }

    # 2. Determine source_type
    if relevant_docs and web_results:
        source_type = "hybrid_web"
    elif relevant_docs:
        source_type = "private_kb"
    else:
        source_type = "external_web"

    # 3. Build context + deduplicated citations
    context_parts = []
    citations = []

    for doc in relevant_docs:
        citation = doc.get("citation", "[unknown_source]")
        document = doc.get("document", "")
        context_parts.append(f"Source {citation}:\n{document}")
        citations.append(citation)

    for res in web_results:
        title = res.get("title", "Untitled")
        url = res.get("url", "")
        content = res.get("content", "")
        context_parts.append(
            f"Web Title: {title}\nURL: {url}\nSnippet: {content}"
        )
        if url:
            citations.append(url)

    dedup_citations = list(dict.fromkeys(citations))
    context_text = "\n\n---\n\n".join(context_parts)

    # 4. Call Groq to synthesize the grounded answer
    response = get_llm().invoke([
        ("system", GENERATE_SYSTEM_PROMPT),
        (
            "human",
            f"Question: {state['question']}\n\n"
            f"Source Type: {source_type}\n\n"
            f"Context:\n<context>\n{context_text}\n</context>",
        ),
    ])

    return {
        "answer": response.content,
        "source_type": source_type,
        "citations": dedup_citations,
        "trace": [
            {
                "node": "generate",
                "source_type": source_type,
                "num_kb_docs": len(relevant_docs),
                "num_web_results": len(web_results),
                "web_error": state.get("web_error", False),
                "citations": dedup_citations,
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
) -> Literal["generate", "web_search", "rewrite_internal"]:
    verdict = state.get("grade_verdict")
    if verdict == "correct":
        return "generate"
    if state.get("retry_count", 0) < MAX_RETRIES:
        return "rewrite_internal"
    if state.get("allow_web"):
        return "web_search"
    return "generate"

def build_workflow():
    graph = StateGraph(EngPilotState)

    graph.add_node("route",route_node)
    graph.add_node("chitchat",chitchat_node)
    graph.add_node("refuse",refuse_node)
    graph.add_node("retrieve",retrieve_node)
    graph.add_node("grade",grade_node)
    graph.add_node("rewrite_internal", rewrite_internal_node)
    graph.add_node("web_search", web_search_node)
    graph.add_node("generate", generate_node)

    graph.add_edge(START,"route")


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
            "generate": "generate",
            "web_search": "web_search",
            "rewrite_internal": "rewrite_internal",
        }
    )

    graph.add_edge("rewrite_internal", "retrieve")
    graph.add_edge("web_search", "generate")
    graph.add_edge("generate", END)
    return graph.compile()

app=build_workflow()

def run_copilot(question: str,role: str = "developer", filters: dict | None = None) -> dict:

    if role not in ALLOWED_ROLES:
        raise ValueError(
            f"Workflow :Invalid role '{role}'. Allowed roles: {sorted(ALLOWED_ROLES)}"
        )
    initial_state: EngPilotState = {
        "question": question,
        "search_query": "",
        "filters": filters,
        "role": role,
        "allow_web": False,
        "web_error": False,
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
    return app.invoke(initial_state, config={"recursion_limit": 12})


if __name__ == "__main__":
    print(app.get_graph().draw_mermaid())
    test_questions = [
        # "Hey! Who are you and what can you help me with?",
        "What is the CEO's phone number?",
        # "HikariPool-1 connection timeout in Spring Boot?",
        # "What is the latest CVE for Apache Log4j?",
        "Is Render cloud experiencing an outage right now?"
    ]

    for q in test_questions:
        result = run_copilot(q)
        print("=" * 60)
        print(f"Question  : {q}")
        print(f"Route     : {result['route']}")
        print(f"Source    : {result['source_type']}")
        print(f"Citations : {result['citations']}")
        print(f"Answer    :\n{result['answer']}")
        print("Trace:")
        for step in result["trace"]:
            print(f"  - {step}")