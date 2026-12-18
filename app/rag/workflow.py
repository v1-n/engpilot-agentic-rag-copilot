import os
from typing import Literal

from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph

from app.rag.prompts import (
    CHITCHAT_SYSTEM_PROMPT,
    ROUTER_SYSTEM_PROMPT,
)
from app.rag.state import EngPilotState, RouteDecision
from app.rag.retriever import hybrid_search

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

def build_workflow():
    graph = StateGraph(EngPilotState)

    graph.add_node("route",route_node)
    graph.add_node("chitchat",chitchat_node)
    graph.add_node("refuse",refuse_node)
    graph.add_node("retrieve",retrieve_node)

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
    graph.add_edge("retrieve", END)

    return graph.compile()

app=build_workflow()

if __name__ == "__main__":
    test_questions = [
        "Hey! Who are you and what can you help me with?",
        "What is the CEO's phone number?",
        "HikariPool-1 connection timeout in Spring Boot?",
    ]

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

        result = app.invoke(initial_state)
        print("=" * 60)
        print(f"Question : {q}")
        print(f"Route    : {result['route']}")
        print(f"Source   : {result['source_type']}")
        print(f"Answer   : {result['answer']}")
        print(f"Trace    : {result['trace']}")