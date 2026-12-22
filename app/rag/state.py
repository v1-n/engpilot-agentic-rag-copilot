import operator
from typing import Annotated, Literal, TypedDict

from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()


class RouteDecision(BaseModel):
    route: Literal["chitchat", "engineering_kb", "blocked"] = Field(
        description="The destination route for the user's query."
    )
    reason: str = Field(description="Brief reason for choosing this route.")
    allow_web: bool = Field(
        default=False,
        description=(
            "True ONLY for live vendor/cloud outages, third-party library status, "
            "or public CVEs. False for purely internal company/app questions."
        ),
    )


class GradeDecision(BaseModel):
    verdict: Literal["correct", "incorrect", "ambiguous"] = Field(
        description=(
            "'correct' if at least one chunk directly and completely answers the question; "
            "'ambiguous' if chunks are related or partially helpful but miss key details; "
            "'incorrect' if none of the chunks are relevant."
        )
    )
    relevant_indices: list[int] = Field(
        description=(
            "0-based indices of retrieved chunks that actually help answer the question. "
            "Must be [] if verdict is 'incorrect'."
        )
    )
    reason: str = Field(description="Brief reason for choosing this grade/verdict.")


class RewriteDecision(BaseModel):
    rewritten_query: str = Field(
        description=(
            "A concise, search-friendly rewrite of the user's question optimized "
            "for vector/hybrid retrieval or web search."
        )
    )


class EngPilotState(TypedDict):
    question: str
    search_query: str
    filters: dict | None
    route: Literal["chitchat", "engineering_kb", "blocked", ""]
    docs: list[dict]
    relevant_docs: list[dict]
    grade_verdict: Literal["correct", "incorrect", "ambiguous", ""]
    web_results: list[dict]
    retry_count: int
    source_type: str
    answer: str
    citations: list[str]
    trace: Annotated[list[dict], operator.add]
    role:str
    allow_web:bool
    web_error: bool



if __name__ == "__main__":
    from langchain_groq import ChatGroq

    llm = ChatGroq(model="openai/gpt-oss-20b", temperature=0.0)
    structured_model = llm.with_structured_output(
        RouteDecision,
        method="json_schema",
        strict=True,
    )

    messages = [
        (
            "system",
            "Classify the user query into one route:\n"
            "- chitchat: greetings, casual talk\n"
            "- engineering_kb: technical, engineering, or documentation questions\n"
            "- blocked: private info (PII), phone numbers, secrets, or off-limits requests",
        ),
        ("human", "HikariPool-1 connection timeout?"),
    ]

    res = structured_model.invoke(messages)
    print(f"Route: {res.route}")
    print(f"Reason: {res.reason}")