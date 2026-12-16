# EngPilot — Product Requirements Document (PRD)

| | |
|---|---|
| **Product** | EngPilot — Agentic RAG Engineering & Incident Troubleshooting Copilot |
| **Owner** | Vivek Narawade |
| **Status** | v0.2 in progress (Ingestion & KB shipped; Retriever, LangGraph Agent & API planned) |
| **Last updated** | 2026-12-16 |
| **Repo** | https://github.com/v1-n/engpilot-agentic-rag-copilot |

> Legend used everywhere in these docs: `✅ Implemented` · `🟡 Partial` · `🔲 Planned`

---

## 0. Project in 60 seconds (read this first, humans and AI assistants)

**What it is.** **EngPilot** is a **self-corrective Agentic RAG copilot for software engineering teams**. When backend, mobile, or AI errors occur (e.g., `HikariPool-1` timeouts, `512 MB` OCR OOM restarts, duplicate FCM token `500`s, RabbitMQ DLQ backlogs), engineers query internal engineering runbooks, postmortems, security policies, API specs, and SOPs—with **hybrid keyword + vector search**, **live web fallback for recent CVEs/outages**, and **inline citations**.

**What exists today (`✅`).**
* **10-document internal Knowledge Base** (`data/01_*.md`–`05_*.md`, `06_*.pdf`–`10_*.pdf` + Docling-converted `.md` equivalents) grounded in real production incidents from Spring Boot, MySQL, RabbitMQ, FastAPI/PyMuPDF, Render CI/CD, and Flutter.
* **Structure-aware ingestion pipeline** ([`app/rag/ingestion.py`](../app/rag/ingestion.py)): Docling PDF-to-Markdown conversion, YAML/header metadata parsing (`doc_id`, `service`, `doc_type`, `source_file`), `MarkdownHeaderTextSplitter` + recursive splitting, deterministic `chunk_id` generation, `all-MiniLM-L6-v2` embeddings, and idempotent ChromaDB upserts (`61` chunks indexed into `engpilot_docs`).
* **Interview & scaling notes** ([`docs/rag_placement_notes.md`](rag_placement_notes.md)) covering RAG fundamentals, Flat/IVF/HNSW complexity, and EngPilot design choices.

**What we are building next (`🔲`).**
* **Hybrid Retriever (`app/rag/retriever.py`):** ChromaDB HNSW vector search + `rank_bm25` keyword search merged via Reciprocal Rank Fusion (RRF), with optional service/doc-type metadata filtering and Cross-Encoder reranking.
* **LangGraph Agentic Workflow (`app/rag/workflow.py`):** Intent Router -> Hybrid Retrieve -> Structured Evidence Grader -> Self-Corrective Query Rewriter -> Tavily Web Fallback -> Grounded Answer Generator with citations and node trace.
* **FastAPI Service, Cache & Trace UI (`app/api/`, `static/`):** SSE streaming endpoint, SQLite TTL query cache + audit log, admin-key gated `/api/ingest`, and dark-mode Incident Console UI with live LangGraph execution trace.
* **Automated Evaluation & CI Gate (`tests/eval_rag.py`):** 35–40 question golden benchmark measuring Vector-Only vs. Hybrid RRF Recall@5, Routing Accuracy, Faithfulness, and Refusal Accuracy.

**Core engineering principles (do not violate):**
1. **No DevOps/K8s/Redis fluff.** The knowledge base strictly covers backend, database, messaging, AI/OCR, CI/CD, and mobile engineering workflows we own and understand deeply.
2. **Every factual claim cites a source or refuses.** Private KB answers cite `[source_file § section]`; external web answers show an explicit external-source warning and URLs; insufficient evidence triggers an honest refusal/escalation.
3. **No unbounded agent loops.** Cap query rewrites (`max_retries = 1`) and total graph steps (`max_steps = 8`) to bound latency and API cost.
4. **Measure everything.** Keep a golden dataset to prove with real numbers why Hybrid Search and Agentic grading beat naive single-pass RAG.

---

## 1. Problem

Software engineering teams accumulate critical troubleshooting knowledge across scattered Markdown runbooks, PDF incident postmortems, API specifications, and engineering SOPs. During a production error or onboarding task:
1. Engineers waste time digging through Slack threads or folders to check if a bug happened before.
2. Plain vector search misses exact error tokens (`HikariPool-1`, `NonUniqueResultException`, `HTTP 405`, `Exit 137`).
3. Naive chatbots hallucinate fake commands or ignore internal rules when a document is missing.
4. Internal docs never cover *today's* vendor cloud outage or brand-new library CVE.

---

## 2. Vision & Positioning

**Positioning statement:** *An observable, self-corrective Agentic RAG copilot for engineering teams that retrieves from internal runbooks and postmortems using hybrid search, repairs weak queries automatically, and falls back to cited public advisories only when internal evidence is insufficient.*

---

## 3. Goals and Non-Goals

### Goals
1. Structure-aware ingestion of `.md` and `.pdf` engineering docs without cutting stack traces or code blocks mid-command. `✅`
2. Hybrid retrieval (BM25 + Dense Vector RRF) to achieve high Recall@5 on both semantic questions and exact error codes. `🔲`
3. Stateful LangGraph workflow (Router -> Retrieve -> Grade -> Rewrite -> Web Fallback -> Cite/Refuse) with live step-by-step execution trace. `🔲`
4. FastAPI service with SSE streaming, SQLite query cache & audit trail, and dark-mode web UI. `🔲`
5. Automated RAG evaluation suite (`Recall@5`, `MRR`, `Routing Accuracy`, `Faithfulness`, `Refusal Accuracy`) integrated into GitHub Actions CI. `🔲`

### Non-Goals (v1)
* Automated execution of production commands (no SSH/database mutation tools—EngPilot is read-only advisory).
* Kubernetes or Redis dependency in v1 (caching uses local SQLite/TTL; KB focuses on our real application stack).
* Multi-user OAuth SSO or role-based document access control in v1 (may be layered onto metadata filters in v2).

---

## 4. Users and Personas

| Persona | Primary Need |
| :--- | :--- |
| **Software / Backend Engineer** | Quickly debug Spring Boot, MySQL, RabbitMQ, FastAPI OCR, Render, or Flutter bugs using past runbooks, postmortems, and API specs. |
| **Engineering Maintainer** | Inspect LangGraph decision traces, per-node latency, and cache hit metrics, and upload/reindex new KB documents via `POST /api/ingest`. |

---

## 5. User Stories & Acceptance Criteria

* **As an Engineer**, I paste an error (`Unable to determine Dialect without JDBC metadata` or `Outfit-Regular not found`) and get the exact root cause and fix steps with `[Source: file § section]` citations. `🔲`
* **As an Engineer**, if my query uses vague shorthand (`"rmq dead queue stuck"`), EngPilot detects weak initial evidence, rewrites the query, and retries internal retrieval before giving up. `🔲`
* **As an Engineer**, if I ask about a live third-party status/CVE (`"Is Render experiencing an outage right now?"`), EngPilot recognizes internal docs don't cover real-time status, triggers Tavily web search, and labels the answer with a `⚠️ External Web Source` warning and URLs. `🔲`
* **As an Engineer**, if I ask an off-topic or unanswerable question (`"What is the CEO's phone number?"`), EngPilot refuses cleanly instead of hallucinating. `🔲`
* **As a Maintainer**, I can inspect the exact LangGraph decision trace, per-node latency, and cache hit status for every query, and upload new `.md`/`.pdf` runbooks via `POST /api/ingest` protected by `X-Admin-Key`. `🔲`

---

## 6. Functional & Non-Functional Requirements

### Functional Requirements
1. **Ingestion (`app/rag/ingestion.py`):** Convert `.pdf` via Docling -> Markdown; parse YAML/header metadata; split by Markdown headings (`#`, `##`, `###`) + `RecursiveCharacterTextSplitter(1000, 150)`; upsert deterministically into ChromaDB. `✅`
2. **Hybrid Retrieval (`app/rag/retriever.py`):** Combine ChromaDB HNSW search + `rank_bm25` using Reciprocal Rank Fusion ($k=60$), with optional metadata filtering (`service`, `doc_type`). `🔲`
3. **Agentic Control (`app/rag/workflow.py`):** Structured Pydantic outputs for `router` (`chitchat`, `engineering_kb`, `blocked`) and `grader` (`good`, `weak`); max 1 rewrite loop; Tavily fallback; strict grounding prompt. `🔲`
4. **API & UI (`app/api/`, `static/`):** `/api/chat`, `/api/chat/stream`, `/api/ingest`, `/api/feedback`, `/api/metrics`, `/health` + dark-mode UI with live Decision Trace drawer. `🔲`

### Non-Functional Requirements
* **Security:** `.env`, `venv/`, `.idea/`, and `data/vector_store/` excluded from Git; admin ingestion guarded by `X-Admin-Key`; prompt-injection attempts refused safely.
* **Latency:** Hybrid retrieval `< 100 ms`; cached responses `< 50 ms`; uncached agentic queries bounded by hard step/retry limits.
* **Observability:** Every request records `trace` (`node`, `status`, `duration_ms`), `source_type`, `citations`, `cache_hit`, and `latency_ms` in SQLite audit storage.

---

## 7. Build Milestones

* **Milestone 1 — Knowledge Base & Ingestion (`✅ Completed`):** 10 realistic engineering docs (`5 .md` + `5 multi-page .pdf`), Docling conversion, metadata extraction, deterministic ChromaDB upsert (`61` chunks).
* **Milestone 2 — Hybrid Retriever & Retrieval Tests (`🔲 Next`):** Build `app/rag/retriever.py` (HNSW + BM25 RRF) + retrieval unit tests.
* **Milestone 3 — LangGraph Self-Corrective Agent (`🔲 Planned`):** Build `state.py`, `prompts.py`, `workflow.py`, and Tavily fallback (`app/services/web_search.py`).
* **Milestone 4 — FastAPI, Caching, UI & CI Evals (`🔲 Planned`):** Build API routes, SQLite cache/audit, Incident Console UI, `tests/eval_rag.py` benchmark table, Dockerfile, and GitHub Actions CI.
