# ⚙️ EngPilot — Agentic RAG Engineering & Incident Copilot

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agentic%20RAG-1C3C3C?logo=langchain&logoColor=white)](https://www.langchain.com/langgraph)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.168+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-HNSW-FF6F00)](https://www.trychroma.com/)
[![Docling](https://img.shields.io/badge/Docling-PDF%20to%20MD-2563EB)](https://github.com/DS4SD/docling)

**EngPilot** is a self-corrective **Agentic RAG copilot** built for software engineering teams to troubleshoot production errors, query past incident postmortems, verify API specs, and consult internal security/onboarding SOPs—with **hybrid BM25 + vector search**, **live web fallback for recent CVEs/outages**, and **observable decision traces**.

> **Status:** Ingestion pipeline & 10-doc engineering Knowledge Base are implemented (`61` chunks indexed). Hybrid Retriever, LangGraph workflow, FastAPI console, and automated evaluation suite are actively being built.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    User["Software Engineer"] --> API["FastAPI Service\n(/api/chat, /api/ingest)"]
    API --> Router["LangGraph Router\n(chitchat | kb | blocked)"]
    Router --> Retriever["Hybrid Retriever\nChromaDB HNSW + BM25 (RRF)"]
    Retriever --> Grader["Evidence Grader\n(good | weak)"]
    Grader -->|good| Gen["Grounded Generator\n([Source: file § section])"]
    Grader -->|weak, retry < 1| Rewrite["Query Rewriter"] --> Retriever
    Grader -->|weak after retry| Tavily["Tavily Web Search\n(Live Outages & CVEs)"] --> Gen
```

---

## ✨ Core Capabilities

* **Structure-Aware Ingestion (`✅ Implemented`):** Converts PDFs to clean Markdown using **Docling**, parses YAML/header metadata, splits by Markdown headings (`#`, `##`, `###`) so stack traces and code snippets stay intact, and upserts deterministic chunk IDs into **ChromaDB** (`all-MiniLM-L6-v2`).
* **Hybrid Search with RRF (`🔲 Planned`):** Combines dense semantic similarity (ChromaDB HNSW) with sparse keyword matching (`rank_bm25`) using Reciprocal Rank Fusion so exact error codes (`HikariPool-1`, `NonUniqueResultException`, `HTTP 405`) rank reliably.
* **Self-Corrective LangGraph Agent (`🔲 Planned`):** Routes intent, grades retrieved evidence, rewrites weak queries (capped at 1 retry), falls back to **Tavily** web search for live vendor outages/CVEs with explicit external-source warnings, and records a step-by-step latency trace.
* **FastAPI Console & Caching (`🔲 Planned`):** Exposes SSE streaming responses, SQLite TTL query caching, audit logging, and an admin-key protected `/api/ingest` endpoint.
* **Evaluation & CI Gate (`🔲 Planned`):** Golden dataset benchmarking `Vector-Only` vs `Hybrid RRF` vs `Agentic Loop` (`Recall@5`, `MRR`, `Routing Accuracy`, `Refusal Accuracy`).

---

## 📚 Internal Engineering Knowledge Base (`data/`)

The knowledge base contains **10 engineering documents** (`5` authored Markdown runbooks/SOPs + `5` multi-page PDF postmortems, policies, and specs) grounded in real production incidents:

| # | Document | Category |
| :--- | :--- | :--- |
| 01 | `01_spring_boot_mysql_hikari_runbook.md` | Runbook |
| 02 | `02_fastapi_ocr_oom_memory_runbook.md` | Runbook |
| 03 | `03_render_deployment_coldstart_cicd_runbook.md` | Runbook |
| 04 | `04_spring_async_email_and_tenant_lookup_runbook.md` | Runbook |
| 05 | `05_engineering_onboarding_and_incident_sop.md` | Handbook |
| 06 | `06_postmortem_fcm_device_token_500_error.pdf` | Postmortem (3 pages) |
| 07 | `07_postmortem_rabbitmq_outbox_dlq_backlog.pdf` | Postmortem (2 pages) |
| 08 | `08_security_auth_and_internal_key_policy.pdf` | Security Policy (2 pages) |
| 09 | `09_fraud_forensics_ai_pipeline_spec.pdf` | API Spec (2 pages) |
| 10 | `10_mobile_release_and_fcm_troubleshooting_guide.pdf` | Runbook (2 pages) |

---

## 💻 Local Setup & Ingestion

```bash
# 1. Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment variables
cp .env.example .env
# Add your GROQ_API_KEY / GEMINI_API_KEY / TAVILY_API_KEY / ADMIN_INGEST_KEY

# 4. Run document ingestion (Docling PDF->MD + chunking + ChromaDB upsert)
python -m app.rag.ingestion
```

---

## 📖 Documentation Index

* [Product Requirements Document (PRD)](docs/prd.md)
* [System Architecture & Design](docs/architecture.md)
* [RAG & Vector Indexing Placement Notes](docs/rag_placement_notes.md)

---

## 👤 Author
**Vivek Narawade**
* B.Tech in Artificial Intelligence & Data Science, AISSMS IOIT, Pune
* [LinkedIn](https://www.linkedin.com/in/vivek-narawade-095a6431b/) • [GitHub](https://github.com/v1-n)
