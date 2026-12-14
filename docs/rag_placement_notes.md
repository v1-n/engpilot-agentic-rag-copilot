# RAG (Retrieval-Augmented Generation) — Placement Prep Notes

> Summarized from [rag_doc.md](rag_doc.md) and the architecture diagrams in `docs/`.

---

## 1. What is RAG?

**Retrieval-Augmented Generation (RAG)** is a technique that optimizes a Large Language Model (LLM) by retrieving relevant information from an **authoritative external knowledge base** (outside its pre-training data) before generating an answer.

* **Why it matters:** LLMs are trained on massive general datasets using billions of parameters, so they don't know your private/organization-specific data and their training data becomes stale over time.
* **Key benefit:** Extends an LLM to domain-specific or internal company knowledge **cost-effectively without retraining** the model, keeping outputs relevant, accurate, and up to date.

---

## 2. Why Standalone LLMs Aren't Enough

![Standalone LLM limitations and startup data need](img.png)

### Standard LLM Flow
`User` → `Query + Prompt` → `LLM` (e.g., OpenAI GPT models trained on billions of tokens up to a cutoff date) → `Output` (generated content)

### Disadvantages of a Plain LLM
1. **Hallucinations:** When the model doesn't know an answer, it may generate plausible-sounding but factually wrong output.
2. **Stale / Static Knowledge (Knowledge Cutoff):** An LLM only knows what it was trained on (illustrated by the `1-Aug` vs `31st-Aug` timeline—events or updates after training are unknown).
3. **No Access to Private / Frequently Updated Data:** A company or startup has internal, continuously **`Updated`** data such as:
   * **Policies** (e.g., leave policy)
   * **HR** documents
   * **Finance** records

### Fine-Tuning vs. RAG (Common Interview Question)

| Aspect | Fine-Tuning | RAG |
| :--- | :--- | :--- |
| **Purpose** | Teaches the model *style, tone, format, or domain behavior* | Gives the model *up-to-date, factual external knowledge* |
| **Data Freshness** | Static until you retrain | Easily **`Updated`** by updating the Vector DB |
| **Cost & Effort** | High (training compute + curated datasets) | Lower (parse, chunk, embed, and store) |
| **Hallucination Control** | Still prone to hallucinating facts | Grounded in retrieved context + citations |
| **Best Used For** | Custom output style / specialized task patterns | Q&A over internal docs (`Policies`, `HR`, `Finance`) |

---

## 3. Traditional RAG Architecture

![Traditional RAG detailed pipeline](img_1.png)

![Traditional RAG block diagram](img_2.png)

Traditional RAG consists of **two main pipelines** connected by a **Vector Database (`VectorStore`)** acting as the **Knowledge Base**:

### A. Data Ingestion Pipeline (Offline / Indexing)
Prepares raw company data so it can be searched semantically.

1. **Data Sources:** `PDF`, `HTML`, `Excel`, `SQL Database`, etc.
2. **Data Ingestion:** Collects/loads raw files and database records.
3. **Data Parsing:** Extracts clean text from different formats.
4. **Chunking:** Splits large parsed text into smaller, manageable **chunks** (so retrieval is focused and fits inside the LLM's context window).
5. **Embedding (`Text → Vectors`):** Uses an embedding model (e.g., OpenAI embeddings) to convert each text chunk into a numerical vector representing its semantic meaning.
6. **Vector DB / VectorStore:** Stores the vectors (along with chunk text & metadata) as an updatable **Knowledge Base**.

#### Deep Dive: Parsing, Chunking, Context Size & Similarity Search
![Data ingestion, chunking, context size, and similarity search](img_3.png)

* **Metadata, Content & Structure:** During **Data Ingestion** (`PDF`, `HTML`, `Excel`, `dB`), **Data Parsing** extracts not just raw text (`Content`), but also **`Metadata`** (source file, page number, section title) and **`Document Structure`** (headings, tables, paragraphs) so chunks retain meaning.
* **Splitting into Chunks (`Chunk 1`, `Chunk 2`, `Chunk 3`, `Chunk 4`):** Large documents are broken into smaller chunks before embedding.
* **Why `Context Size` Matters (for both Embedding & LLM):**
  * Embedding models have a max input token limit (`Context size`).
  * LLMs also have a **`Context size`** window—smaller, focused chunks ensure retrieved context fits cleanly into the LLM prompt without losing important details or inflating token cost.
* **Vector DB & `Similarity Search`:** Each chunk is converted (`Text → Vectors`) and stored in the `Vector DB`. At query time, the DB performs **similarity search** (e.g., cosine similarity) to return the closest matching chunks.

### B. Retrieval & Generation Pipeline (Online / Query Time)
Runs whenever a user asks a question (e.g., *"What is the leave policy?"*).

1. **User Query:** User submits a question.
2. **Query Embedding:** The query is converted into a **vector** using the same embedding model.
3. **Retriever + VectorStore:** The retriever searches the `VectorStore` (via vector similarity) to fetch the most relevant chunks as **`Context`**.
4. **Prompt Augmentation:** Combines **`Context + Prompt`** (along with the user query).
5. **LLM Generation:** The LLM reads the retrieved context and generates the final **`Output`**.

---

dpcument striture 
page contain 
meta data


## 4. Major Limitation of Traditional RAG (Important!)

As noted in [rag_doc.md](rag_doc.md):
> *"In this 2nd image of RAG, LLM still can hallucinate if data is not present in vector DB."*

### Why does this happen?
* If the answer **doesn't exist in the Vector DB** (or the retriever fetches irrelevant chunks), the LLM may fall back on its parametric memory or guess to satisfy the prompt.
* Poor chunking, bad parsing, or weak similarity search can also pass incomplete context to the LLM.

### How to Prevent / Fix It (Interview Bonus Points)
* **Strict Grounding Prompt:** Instruct the LLM: *"Answer ONLY using the provided context. If the answer is not in the context, say 'I don't know'."*
* **Similarity Thresholding:** Only pass chunks above a minimum relevance/similarity score.
* **Better Retrieval (Hybrid Search + Reranking):** Combine keyword search (BM25) with vector search and rerank top results.
* **Agentic RAG (Next Step Beyond Traditional RAG):** Add an agent layer that evaluates whether retrieved context is sufficient—if not, it can rewrite the query, search another tool/database, or decline to answer instead of hallucinating.

---

## 5. Quick Interview Revision (Key Terms & Q&A)

### Key Terms to Know
* **Chunking:** Splitting documents into smaller segments before embedding so search is accurate and fits within the LLM's context window.
* **Embeddings:** Dense vector representations of text where semantically similar texts lie close together in vector space.
* **Vector DB / VectorStore:** Specialized database optimized for storing embeddings and running fast similarity search (ANN — Approximate Nearest Neighbor).
* **Retriever:** Component that queries the VectorStore and returns top-$k$ relevant context chunks.
* **Hallucination:** Confident but factually incorrect or ungrounded output generated by an LLM.

### Rapid-Fire Placement Q&A

1. **Q: What is RAG in one sentence?**
   **A:** RAG is an architecture that retrieves relevant external knowledge from a vector database at query time and injects it into the LLM prompt so the model generates accurate, grounded, and up-to-date answers without retraining.

2. **Q: Walk me through the two pipelines of RAG.**
   **A:**
   * *Ingestion:* Load data (`PDF`, `HTML`, `Excel`, `SQL`) → Parse → Chunk → Embed (`Text → Vectors`) → Store in `VectorStore`.
   * *Retrieval:* User Query → Embed → Retriever fetches top matching `Context` from `VectorStore` → `Context + Prompt` → LLM → Output.

3. **Q: Why do we chunk documents instead of embedding the whole file?**
   **A:** Whole files dilute semantic meaning into one vector, retrieve too much noisy text, and can exceed the LLM's context window. Small chunks improve retrieval precision and reduce token cost.

4. **Q: Why must we use the same embedding model for ingestion and querying?**
   **A:** Different embedding models produce incompatible vector spaces; query vectors and document vectors must live in the same space for similarity search to be meaningful.

5. **Q: Can a RAG system still hallucinate? How do you reduce it?**
   **A:** Yes—especially if the answer isn't in the Vector DB or retrieval fails. We reduce it with strict grounding instructions, relevance thresholds, better chunking/reranking, and Agentic RAG feedback loops.
