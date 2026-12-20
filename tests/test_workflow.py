from types import SimpleNamespace

from app.rag import workflow
from app.rag.state import GradeDecision, RewriteDecision, RouteDecision


# ---------------------------------------------------------------------------
# 1. Tiny FakeLLM helper (replaces ChatGroq during tests)
# ---------------------------------------------------------------------------
class FakeLLM:
    def __init__(self, structured_responses=None, text_response="Mocked answer."):
        # Queue of Pydantic objects (RouteDecision, GradeDecision, RewriteDecision)
        self.structured_responses = list(structured_responses or [])
        self.text_response = text_response

    def with_structured_output(self, schema, **kwargs):
        llm = self

        class _StructuredRunner:
            def invoke(self, messages):
                assert llm.structured_responses, f"No mock left for {schema.__name__}"
                item = llm.structured_responses.pop(0)
                assert isinstance(item, schema), f"Expected {schema.__name__}, got {type(item).__name__}"
                return item

        return _StructuredRunner()

    def invoke(self, messages):
        # Text calls (chitchat / generate)
        return SimpleNamespace(content=self.text_response)


# ---------------------------------------------------------------------------
# Helper to quickly patch get_llm, hybrid_search, and search_web
# ---------------------------------------------------------------------------
def patch_deps(monkeypatch, llm, hybrid_fn=None, web_fn=None):
    monkeypatch.setattr(workflow, "get_llm", lambda *args, **kwargs: llm)
    if hybrid_fn is not None:
        monkeypatch.setattr(workflow, "hybrid_search", hybrid_fn)
    if web_fn is not None:
        monkeypatch.setattr(workflow, "search_web", web_fn)


def nodes_visited(out: dict) -> list[str]:
    return [step["node"] for step in out["trace"]]


# ---------------------------------------------------------------------------
# 2. The 6 pytest functions
# ---------------------------------------------------------------------------

def test_empty_and_blocked_query_refuses(monkeypatch):
    # Case A: Empty query (should NOT even need a RouteDecision)
    llm_empty = FakeLLM(structured_responses=[])
    patch_deps(monkeypatch, llm_empty)

    out_empty = workflow.run_copilot("   ")
    assert out_empty["source_type"] == "blocked"
    assert out_empty["citations"] == []
    assert out_empty["retry_count"] == 0
    assert nodes_visited(out_empty) == ["route", "refuse"]

    # Case B: Blocked query classified by router
    llm_blocked = FakeLLM(
        structured_responses=[
            RouteDecision(route="blocked", reason="Asks for PII.")
        ]
    )
    patch_deps(monkeypatch, llm_blocked)

    out_blocked = workflow.run_copilot("What is the CEO's phone number?")
    assert out_blocked["source_type"] == "blocked"
    assert out_blocked["citations"] == []
    assert out_blocked["retry_count"] == 0
    assert nodes_visited(out_blocked) == ["route", "refuse"]


def test_chitchat_skips_retrieval(monkeypatch):
    llm = FakeLLM(
        structured_responses=[
            RouteDecision(route="chitchat", reason="Simple greeting.")
        ],
        text_response="Hi! I'm EngPilot.",
    )
    patch_deps(monkeypatch, llm)

    out = workflow.run_copilot("Hey there!")
    assert out["source_type"] == "chitchat"
    assert out["citations"] == []
    assert out["retry_count"] == 0
    assert out["answer"] == "Hi! I'm EngPilot."
    assert nodes_visited(out) == ["route", "chitchat"]


def test_correct_filters_chunks_and_sets_private_kb(monkeypatch):
    fake_docs = [
        {
            "citation": "[01_hikari.md § Timeout]",
            "similarity": 0.82,
            "bm25_score": 18.4,
            "document": "Increase maximum-pool-size.",
        },
        {
            "citation": "[04_gitlab.md § Runner]",
            "similarity": None,  # BM25-only noisy chunk
            "bm25_score": 2.1,
            "document": "Unrelated GitLab runner setup.",
        },
    ]

    llm = FakeLLM(
        structured_responses=[
            RouteDecision(route="engineering_kb", reason="Spring Boot issue."),
            GradeDecision(
                verdict="correct",
                relevant_indices=[0],  # keeps [0], drops noisy [1]
                reason="Chunk 0 answers the question.",
            ),
        ],
        text_response="Increase maximum-pool-size [01_hikari.md § Timeout].",
    )
    patch_deps(monkeypatch, llm, hybrid_fn=lambda **kwargs: fake_docs)

    out = workflow.run_copilot("HikariPool-1 timeout?")
    assert out["source_type"] == "private_kb"
    assert out["citations"] == ["[01_hikari.md § Timeout]"]
    assert out["retry_count"] == 0
    assert nodes_visited(out) == ["route", "retrieve", "grade", "generate"]


def test_ambiguous_merges_kb_and_web(monkeypatch):
    fake_docs = [
        {
            "citation": "[03_render.md § Cold Start]",
            "similarity": 0.65,
            "bm25_score": 10.0,
            "document": "Render free tier sleeps after inactivity.",
        }
    ]
    fake_web = [
        {
            "title": "Render Status",
            "url": "https://status.render.com",
            "content": "All services operational.",
        }
    ]

    llm = FakeLLM(
        structured_responses=[
            RouteDecision(route="engineering_kb", reason="Deployment question."),
            GradeDecision(
                verdict="ambiguous",
                relevant_indices=[0],
                reason="Partial KB info; need live status.",
            ),
            RewriteDecision(rewritten_query="Render current outage status"),
        ],
        text_response="Combined KB and live web answer.",
    )
    patch_deps(
        monkeypatch,
        llm,
        hybrid_fn=lambda **kwargs: fake_docs,
        web_fn=lambda *args, **kwargs: fake_web,
    )

    out = workflow.run_copilot("Why is Render timing out right now?")
    assert out["source_type"] == "hybrid_web"
    assert out["citations"] == [
        "[03_render.md § Cold Start]",
        "https://status.render.com",
    ]
    assert out["retry_count"] == 0
    assert nodes_visited(out) == ["route", "retrieve", "grade", "web_search", "generate"]


def test_incorrect_retries_once_then_succeeds(monkeypatch):
    # 1st call returns bad doc, 2nd call returns good doc
    bad_docs = [
        {
            "citation": "[04_gitlab.md § Noise]",
            "similarity": 0.40,
            "bm25_score": None,
            "document": "Unrelated CI doc.",
        }
    ]
    good_docs = [
        {
            "citation": "[07_rabbitmq.md § DLQ]",
            "similarity": 0.85,
            "bm25_score": 21.0,
            "document": "Stuck-run sweeper clears DLQ backlog.",
        }
    ]
    retrieval_calls = iter([bad_docs, good_docs])

    llm = FakeLLM(
        structured_responses=[
            RouteDecision(route="engineering_kb", reason="RabbitMQ issue."),
            GradeDecision(verdict="incorrect", relevant_indices=[], reason="Not relevant."),
            RewriteDecision(rewritten_query="RabbitMQ DLQ backlog sweeper"),
            GradeDecision(verdict="correct", relevant_indices=[0], reason="Direct match."),
        ],
        text_response="Run the stuck-run sweeper.",
    )
    patch_deps(
        monkeypatch,
        llm,
        hybrid_fn=lambda **kwargs: next(retrieval_calls),
    )

    out = workflow.run_copilot("rmq dead queue stuck")
    assert out["source_type"] == "private_kb"
    assert out["citations"] == ["[07_rabbitmq.md § DLQ]"]
    assert out["retry_count"] == 1
    assert nodes_visited(out) == [
        "route",
        "retrieve",
        "grade",
        "rewrite_internal",
        "retrieve",
        "grade",
        "generate",
    ]


def test_incorrect_exhausts_retry_falls_back_or_refuses(monkeypatch):
    # When hybrid_search returns [], grade_node skips the LLM call and marks 'incorrect'.
    empty_docs = []

    # Case A: Web search finds results -> external_web
    llm_web = FakeLLM(
        structured_responses=[
            RouteDecision(route="engineering_kb", reason="CVE question."),
            RewriteDecision(rewritten_query="Apache Log4j CVE latest"),
            RewriteDecision(rewritten_query="latest Apache Log4j CVE 2026"),
        ],
        text_response="Latest Log4j advisory from NVD.",
    )
    patch_deps(
        monkeypatch,
        llm_web,
        hybrid_fn=lambda **kwargs: empty_docs,
        web_fn=lambda *args, **kwargs: [
            {"title": "NVD", "url": "https://nvd.nist.gov", "content": "CVE details."}
        ],
    )

    out_web = workflow.run_copilot("Latest Apache Log4j CVE?")
    assert out_web["source_type"] == "external_web"
    assert out_web["citations"] == ["https://nvd.nist.gov"]
    assert out_web["retry_count"] == 1
    assert nodes_visited(out_web) == [
        "route",
        "retrieve",
        "grade",
        "rewrite_internal",
        "retrieve",
        "grade",
        "web_search",
        "generate",
    ]

    # Case B: Web search returns [] -> refused
    llm_refuse = FakeLLM(
        structured_responses=[
            RouteDecision(route="engineering_kb", reason="Unknown issue."),
            RewriteDecision(rewritten_query="obscure internal code xyz"),
            RewriteDecision(rewritten_query="obscure internal code xyz"),
        ],
    )
    patch_deps(
        monkeypatch,
        llm_refuse,
        hybrid_fn=lambda **kwargs: empty_docs,
        web_fn=lambda *args, **kwargs: [],
    )

    out_refuse = workflow.run_copilot("obscure internal code xyz")
    assert out_refuse["source_type"] == "refused"
    assert out_refuse["citations"] == []
    assert out_refuse["retry_count"] == 1
    assert nodes_visited(out_refuse) == [
        "route",
        "retrieve",
        "grade",
        "rewrite_internal",
        "retrieve",
        "grade",
        "web_search",
        "generate",
    ]