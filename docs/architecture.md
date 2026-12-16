# EngPilot — System Architecture & Technical Design

> Technical blueprint of **EngPilot**, an observable, self-corrective Agentic RAG copilot for software engineering runbooks, postmortems, API specs, and live vendor/CVE advisories.
>
> Legend: `✅ Implemented` · `🟡 Partial` · `🔲 Planned`

---

## 1. End-to-End System Architecture

```mermaid
flowchart TD
    subgraph Client["Web Client Layer (static/ HTML/CSS/JS) [Planned]"]
        UI["Engineering Console UI\n- Query Input & Service Filter\n- Markdown + Code Copy\n- Live LangGraph Trace Drawer"]
        UploadUI["KB Upload Drawer\n- Admin Key Protected Ingestion"]
    end

    subgraph API["FastAPI Service Layer (app/api/) [Planned]"]
        Routes["REST & SSE Endpoints\n- POST /api/chat & /api/chat/stream\n- POST /api/ingest (X-Admin-Key)\n- GET /api/metrics & /api/audit\n- GET /health"]
        Cache[("SQLite TTL Cache\n- Normalized Query Hash\n- Auto-invalidated on /ingest")]
        Audit[("SQLite Audit Trail\n- Node Trace, Latency, Feedback")]
    end

    subgraph Agent["LangGraph Agentic Workflow (app/rag/workflow.py) [Planned]"]
        Router["1. Intent & Guardrail Router\n- chitchat / engineering_kb / blocked"]
        Grader["3. Evidence Grader (Pydantic)\n- Evaluates Relevance: good / weak"]
        Rewriter["4. Query Rewriter (max 1 retry)\n- Expands Shorthand & Error Terms"]
        WebFallback["5. Tavily Web Search\n- Live Cloud Status & CVEs"]
        Generator["6. Grounded Answer Generator\n- Inline Citations or Safe Refusal"]
    end

    subgraph Retrieval["Hybrid Retrieval Layer (app/rag/retriever.py) [Planned]"]
        Dense["Dense Vector Search\n- ChromaDB HNSW (all-MiniLM-L6-v2)"]
        Sparse["Sparse Keyword Search\n- rank_bm25 (Exact Error Codes)"]
        RRF["Reciprocal Rank Fusion (RRF)\n- Top-K Ranked Chunks + Metadata"]
    end

    subgraph Ingestion["Document Ingestion Pipeline (app/rag/ingestion.py) [Implemented]"]
        RawDocs["Knowledge Base (data/)\n- 5 Markdown Runbooks/SOPs\n- 5 Multi-Page PDF Postmortems/Specs"]
        Docling["Docling DocumentConverter\n- PDF to Markdown + HTML Unescape"]
        Splitter["Structure-Aware Splitter\n- YAML/Header Metadata Inference\n- MarkdownHeader + Recursive (1000/150)"]
        Chroma[("ChromaDB Persistent Store\n- data/vector_store (engpilot_docs)\n- 61 Upserted Chunks")]
    end

    UI -->|POST /api/chat| Routes
    UploadUI -->|POST /api/ingest| Routes
    Routes <--> Cache
    Routes --> Audit
    Routes --> Router
    Router -->|engineering_kb| Dense
    Router -->|engineering_kb| Sparse
    Dense --> RRF
    Sparse --> RRF
    RRF --> Grader
    Grader -->|good| Generator
    Grader -->|weak & retry < 1| Rewriter
    Rewriter --> Dense
    Rewriter --> Sparse
    Grader -->|weak after retry| WebFallback
    WebFallback --> Generator
    Generator --> Routes

    RawDocs --> Docling --> Splitter --> Chroma
    Chroma -.-> Dense
    Chroma -.-> Sparse
```

---

## 2. Document Ingestion & Chunking Pipeline (`✅ Implemented`)

Implemented in [`app/rag/ingestion.py`](../app/rag/ingestion.py):

1. **Incremental PDF-to-Markdown Conversion (`convert_all_pdfs`):**
   * Uses **Docling** (`DocumentConverter`) to convert `.pdf` postmortems, policies, and API specs (`06`–`10`) into structured Markdown while preserving headings, lists, and code blocks.
   * Skips PDFs whose `.md` file already exists and has a newer modification timestamp (`st_mtime`).
   * Runs `html.unescape()` to clean HTML entities emitted during conversion.

2. **Metadata Extraction & Normalization (`extract_frontmatter`, `_infer_pdf_metadata`):**
   * Reads YAML frontmatter (`--- ... ---`) from authored Markdown runbooks (`01`–`05`).
   * For Docling-converted PDFs without YAML frontmatter, parses `Document ID`, `Service`, and document category from header lines.
   * Attaches `source_file` to every chunk for verifiable citations.

3. **Structure-Aware Chunking (`split_markdown_by_headers`, `split_large_chunks`):**
   * First splits on Markdown headers (`#`, `##`, `###`) with `strip_headers=False` so headings stay inside `page_content` and in `Header 1/2/3` metadata.
   * Sub-splits oversized sections with `RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)`.

4. **Deterministic IDs & Vector Upsert (`generate_chunk_ids`, `sanitize_metadata`, `store_in_chromadb`):**
   * Generates deterministic chunk IDs: `{doc_id}_{sanitized_header}_{seq:03d}`.
   * Sanitizes metadata into ChromaDB-compatible primitive types (`61` chunks indexed across all `10` documents).
   * Encodes embeddings with `SentenceTransformer("all-MiniLM-L6-v2")` (384-dim) and executes `collection.upsert(...)` into `engpilot_docs`.

---

## 3. Hybrid Retrieval Design (`🔲 Planned`)

Why single-strategy vector search is insufficient for engineering troubleshooting:
* **Dense vectors** match phrasing (*"connection pool ran out"* $\leftrightarrow$ *"HikariPool exhaustion"*), while **BM25** matches exact symbols (`Exit 137`, `HTTP 405`, `NonUniqueResultException`, `emailTaskExecutor`).

**Planned pipeline (`app/rag/retriever.py`):**
1. **Optional Metadata Pre-Filter:** Support optional filtering by `service` (e.g., `spring-boot`, `fastapi-ai`, `rabbitmq`) or `doc_type` (`runbook`, `postmortem`).
2. **Dual Retrieval:** Fetch top-10 from ChromaDB HNSW (`cosine` distance) and top-10 from `rank_bm25` (`BM25Okapi`).
3. **Reciprocal Rank Fusion (RRF):**
   $$\text{RRF}(d) = \frac{1}{60 + \text{rank}_{\text{dense}}(d)} + \frac{1}{60 + \text{rank}_{\text{bm25}}(d)}$$
4. Return top-4 fused chunks with `source_file`, section header, and score metadata.

---

## 4. LangGraph Self-Corrective Agent Flow (`🔲 Planned`)

```mermaid
stateDiagram-v2
    [*] --> RouteQuestion
    RouteQuestion --> SafeRefusal: blocked (prompt injection / off-topic)
    RouteQuestion --> DirectAnswer: chitchat
    RouteQuestion --> HybridRetrieve: engineering_kb

    HybridRetrieve --> GradeEvidence
    GradeEvidence --> GenerateAnswer: grade == "good" (source = private_kb)
    GradeEvidence --> RewriteQuery: grade == "weak" and retry_count < 1
    RewriteQuery --> HybridRetrieve: retry_count += 1
    GradeEvidence --> TavilyWebSearch: grade == "weak" and retry_count >= 1

    TavilyWebSearch --> GradeWebEvidence
    GradeWebEvidence --> GenerateAnswer: grade == "good" (source = web_fallback)
    GradeWebEvidence --> InsufficientEscalation: grade == "weak"

    SafeRefusal --> [*]
    DirectAnswer --> [*]
    GenerateAnswer --> [*]
    InsufficientEscalation --> [*]
```

* **Execution Trace:** Every node appends `{node, status, duration_ms, detail}` to `state["trace"]` for UI observability and audit logs.
* **Safety Caps:** `max_retries = 1` and `max_steps = 8` prevent infinite loops or runaway token spend.

---

## 5. Security, Privacy & Reliability Boundaries

1. **Admin Ingestion Auth:** `POST /api/ingest` validates `X-Admin-Key` using constant-time comparison (`hmac.compare_digest`).
2. **Secret Hygiene:** `.env`, `venv/`, `.idea/`, and `data/vector_store/` are excluded in `.gitignore`.
3. **Prompt-Injection Guardrails:** Router blocks off-topic or adversarial prompt-injection requests before retrieval/generation.
4. **Honest Grounding:** Generator prompts forbid fabricating CLI commands or SQL queries outside retrieved context.

---

## 6. Current Repository Layout

```text
engpilot-agentic-rag-copilot/
├── app/
│   ├── __init__.py                     ✅
│   └── rag/
│       ├── __init__.py                 ✅
│       └── ingestion.py                ✅ Docling + Header Chunking + Chroma Upsert
├── data/
│   ├── 01..05_*.md                     ✅ Authored Markdown Runbooks & SOPs
│   ├── 06..10_*.pdf                    ✅ Multi-page Engineering Postmortems, Policies & Specs
│   ├── 06..10_*.md                     ✅ Docling-converted Markdown files
│   └── vector_store/                   ✅ ChromaDB persistence (61 chunks, gitignored)
├── docs/
│   ├── prd.md                          ✅ Product Requirements Document
│   ├── architecture.md                 ✅ System Architecture & Design
│   ├── rag_placement_notes.md          ✅ RAG + Vector Indexing (Flat/IVF/HNSW) Study Notes
│   └── rag_doc.md / img*.png           ✅ Reference RAG study diagrams
├── .env.example                        ✅ Environment template
├── .gitignore                          ✅ Excludes .env, venv/, data/vector_store/
├── requirements.txt                    ✅ Python dependencies
└── README.md                           ✅ Project documentation
```
