# RAG (Retrieval-Augmented Generation) — Placement Prep Notes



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

#### Hybrid Search Architecture (Dense + Sparse Retrieval)
![How Hybrid Search Works](img_4.png)

Pure vector search captures meaning well but struggles with exact error codes (`HikariPool-1`, `HTTP 405`, `Exit 137`), names, and rare identifiers. **Hybrid Search** solves this by running **two retrievers in parallel** and merging their results:

1. **Indexing (Offline):** Every document chunk is indexed in two representations:
   * **Sparse Representation (`TF-IDF` / `BoW` / `BM25`):** High-dimensional sparse matrix based on exact keyword counts and rarity.
   * **Dense Vectors (`OpenAI`, `Ollama`, `HuggingFace Embeddings`):** Low-dimensional semantic vectors (e.g., 384 dims in `all-MiniLM-L6-v2`) stored in a Vector DB.
2. **Querying (Online):** The user query is converted into **both** a dense vector and sparse keyword tokens:
   * **Vector Search (Semantic Search)** returns `Result 2` (ranked by semantic similarity).
   * **Keyword Search (`BM25`)** returns `Result 1` (ranked by exact term match).
3. **Fusion / Weighting $\rightarrow$ Final Result:** Both lists are merged (using **Reciprocal Rank Fusion** or weighted combination) into one unified top-$k$ context sent to the **LLM** to generate the response.

---

#### How BM25 (Okapi BM25) Works

**BM25** (*Best Matching 25*) is the industry-standard sparse keyword ranking algorithm—an improved, production-grade upgrade over basic TF-IDF.

Given a query $Q$ with keywords $q_1, q_2, \dots, q_n$ and a document $D$:
$$\text{BM25}(D, Q) = \sum_{i=1}^{n} \text{IDF}(q_i) \cdot \frac{f(q_i, D) \cdot (k_1 + 1)}{f(q_i, D) + k_1 \cdot \left(1 - b + b \cdot \frac{|D|}{\text{avgdl}}\right)}$$

**Three Core Ideas That Make BM25 Better Than TF / TF-IDF:**
1. **IDF (Inverse Document Frequency — Rarity Weighting):**
   * Rare technical tokens (like `HikariPool-1` or `NonUniqueResultException`) get a **very high** score; common words appearing in many chunks get a **low** score.
2. **TF Saturation ($k_1$, usually `1.2`–`1.5`):**
   * In raw TF-IDF, repeating a word 50 times gives 50x the score (spamming!). In BM25, term frequency **saturates**—seeing `HikariPool` 3 times helps, but seeing it 50 times barely adds more score.
3. **Document Length Normalization ($b$, usually `0.75`):**
   * Compares chunk length $|D|$ against the average chunk length ($\text{avgdl}$). A short focused chunk mentioning `405 Method Not Allowed` scores higher than a massive 2,000-word file that happens to mention `405` once in passing.

---

#### Reciprocal Rank Fusion (RRF) — Diagram & Calculation
![Reciprocal Rank Fusion Diagram](img_5.png)

![Reciprocal Rank Fusion Calculation](img_6.png)

**Why RRF?** Vector Search outputs Cosine/L2 distances (`0.0–1.0` or `0–2`) while BM25 outputs unbounded keyword scores (`0–25+`). Because their scales are incompatible, you **cannot** directly add raw scores. **RRF ignores raw scores and combines documents using only their rank positions ($R_d$):**

$$\text{RRF\_Score}(d) = \sum_{r \in \text{retrievers}} \frac{1}{c + R_d}$$

* $R_d$: Rank of document $d$ in that retriever's list (`1, 2, 3, ...`).
* $c$ (often written $k$): Smoothing constant (typically **`60`** in production, or **`0`** in simplified hand-calculations as shown on the whiteboard above).

**Walkthrough From the Whiteboard (`img_5.png` & `img_6.png`):**
Suppose **Dense Vector Search (`Result1`)** ranks `[Doc 1, Doc 2, Doc 3, Doc 4, Doc 5]` and **Keyword Search (`Result2`)** ranks `[Doc 4, Doc 3, Doc 2, Doc 5, Doc 1]`:

* **Simplified ($c = 0$, $\sum \frac{1}{R_d}$):**
  * **Doc 1:** $\frac{1}{1} + \frac{1}{5} = 1.0 + 0.2 = \mathbf{1.20}$
  * **Doc 2:** $\frac{1}{2} + \frac{1}{3} = 0.5 + 0.33 = \mathbf{0.83}$
  * **Doc 3:** $\frac{1}{3} + \frac{1}{2} = 0.33 + 0.5 = \mathbf{0.83}$
  * **Doc 4:** $\frac{1}{4} + \frac{1}{1} = 0.25 + 1.0 = \mathbf{1.25}$ *(Ranks #1 overall!)*
  * **Doc 5:** $\frac{1}{5} + \frac{1}{4} = 0.20 + 0.25 = \mathbf{0.45}$
* **Production ($c = 60$, used in `EngPilot`):**
  * Prevents a single #1 outlier in one list from overpowering a document that consistently ranked #2 or #3 in **both** lists.
  * Can also be combined with **alpha weighting** (e.g., `50%` semantic + `50%` keyword, or `70%` semantic + `30%` keyword) if one retriever is stronger for your domain.

---

#### ANN (Approximate Nearest Neighbor) & HNSW Diagram

**What is ANN?**
Exact vector search (**Flat / Brute Force**) compares your query against 100% of stored vectors ($O(N \cdot d)$)—too slow at millions of records. **ANN (Approximate Nearest Neighbor)** trades `< 1–2%` recall for **$100\times–1000\times$ faster search** by using smart indexes (graphs or clusters) to inspect only a tiny fraction of candidate vectors.

**How HNSW (Hierarchical Navigable Small World) Works:**
HNSW builds a **multi-layered proximity graph** (like a **Skip List** combined with express highways + local streets):

```text
Layer 2 (Express Highways — sparse long-range links):
  [Entry] ------------------------------> [Node A] --------------------> [Node X]
                                              |
                                              v  (drop down a layer)
Layer 1 (Regional Roads — medium-range links):
  [Node P] -----> [Node A] -----> [Node M] -----> [Node Q] -----> [Node X]
                                     |
                                     v  (drop to ground layer)
Layer 0 (Local Streets — ALL vectors with dense neighbor links):
  [v1] -- [v2] -- [Node M] -- [Target*] -- [v5] -- [Node Q] -- [v7] ...
```

1. **Top layers** have few nodes connected by **long jumps** to zoom across the vector space quickly.
2. **Search starts at an entry node in the top layer**, greedily hops to whichever neighbor is closest to the query, drops down when it reaches a local minimum, and repeats until **Layer 0** (where `efSearch` controls how many final candidates are checked).
3. **Key HNSW Parameters:**
   * `M`: Max neighbor links per node (higher $M$ = higher recall, more RAM).
   * `efConstruction`: Search width while building the graph (higher = better index quality, slower indexing).
   * `efSearch`: Search width at query time (higher = higher recall, slightly slower query).
4. **Complexity:** $O(\log N \cdot d)$ query time, $O(N \cdot (d + M))$ RAM (for full comparison with Flat & IVF, see Section 6).

---

#### ChromaDB Distance Metrics: `l2` vs `ip` vs `cosine`

ChromaDB supports 3 distance functions via `collection = client.get_or_create_collection(name=..., metadata={"hnsw:space": "<metric>"})`. In ChromaDB, **smaller distance always means MORE similar**:

| Metric (`hnsw:space`) | Formula in ChromaDB | Range | Sensitive to Vector Length? | Notes & When to Use |
| :--- | :--- | :--- | :--- | :--- |
| **`l2`** *(Default)* | $\sum (u_i - v_i)^2$ *(Squared Euclidean)* | $[0, \infty)$ *(or $[0, 4]$ if unit-normalized)* | **Yes** (unless normalized) | Measures straight-line distance between vector tips. Default when `metadata` is `None`. |
| **`ip`** *(Inner Product)* | $1 - (u \cdot v)$ | $(-\infty, \infty)$ | **Yes** | Fastest computation (no square roots/divisions). Used with unnormalized embeddings where magnitude encodes importance, or normalized embeddings. |
| **`cosine`** *(Recommended for Text)* | $1 - \frac{u \cdot v}{\|u\|\|v\|}$ | $[0, 2]$ ($0$ = identical, $1$ = 90°, $2$ = opposite) | **No** (angle only) | **Best for RAG text embeddings.** Easy conversion to similarity: $\text{similarity} = 1 - \text{distance} \in [-1, 1]$. |

> **Key Interview Insight:** If your embedding model produces **unit-normalized vectors** ($\|u\| = \|v\| = 1$, like `all-MiniLM-L6-v2` or `normalize_embeddings=True`), then:
> * $\text{L2}^2 = 2(1 - \cos\theta) = 2 \cdot d_{\text{cosine}}$
> * $d_{\text{ip}} = 1 - u\cdot v = d_{\text{cosine}}$
> So all three metrics produce the **exact same ranking order** for normalized vectors—only the numeric scale differs!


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
---

## 6. Scaling RAG to Millions of Records & Vector Indexing (Deep-Dive Interview Q&A)

### Q6. If a Vector Database has millions (or billions) of records, how does RAG still return answers in under 1 second?

If a system naively compared your query vector against 10 million stored vectors one by one (**exact brute-force search**), latency would spike and CPUs would saturate. Vector databases (ChromaDB, Qdrant, Pinecone, FAISS, Milvus) answer in **5–50 milliseconds** using three techniques:

1. **ANN (Approximate Nearest Neighbor) Indexes instead of Exact Scan:**
   * Rather than checking 100% of vectors, ANN data structures (**HNSW** graphs or **IVF** clusters) jump directly to the small neighborhood most likely to contain the answer—scanning `< 0.1%` of the database while keeping **95%–99%+ recall**.
2. **Metadata Pre-Filtering:**
   * Filtering by metadata first (e.g., `service = "spring-boot"` or `doc_type = "postmortem"`) shrinks the candidate pool before vector scoring even begins.
3. **Vector Quantization (Memory Compression):**
   * Techniques like **FP16**, **Int8 Scalar Quantization**, or **PQ (Product Quantization)** shrink vectors by $2\times–16\times$ so the index stays inside fast **RAM** instead of reading slow disk.

> **Interview Latency Breakdown (Important!):**
> In a 10M-record RAG app, **vector retrieval** only takes **~15–40 ms** via HNSW/IVF; the remaining **~0.5–1.5 seconds** is the **LLM generating tokens** (which streaming/SSE makes feel instant to the user).

---

### Q7. Explain Flat Index, IVF Index, and HNSW Index (with Time Complexity)

*(Note: "hnsbc" is **HNSW** — Hierarchical Navigable Small World.)*

#### 1. Flat Index (`IndexFlatL2` / `IndexFlatIP` — Exact Brute Force)
* **How it works:** No clever shortcuts or graph/cluster structures. Every query vector is compared against **every single vector** in the database using Cosine Similarity, Dot Product, or Euclidean ($L_2$) distance.
* **Build / Insert Complexity:** $O(1)$ per vector (just append to array).
* **Query Time Complexity:** **$O(N \cdot d)$** — linear in number of vectors $N$ and embedding dimension $d$. (10M vectors = 10M distance calculations per query).
* **Memory Complexity:** $O(N \cdot d)$ — zero extra index overhead.
* **Recall:** **100% exact** (zero approximation error).
* **Limitation:** Becomes too slow once $N$ grows past ~50K–100K vectors.

#### 2. IVF Index (`IVF_FLAT` / `IVF_PQ` — Inverted File Index)
* **How it works (Clustering / Voronoi Partitions):**
  1. **Training / Indexing phase:** Runs **$k$-means clustering** to divide the vector space into $n_{\text{list}}$ clusters (e.g., $\sqrt{N}$ centroids). Every vector is stored in the bucket ("inverted list") of its closest centroid.
  2. **Query phase:** First compares the query against only the $n_{\text{list}}$ centroids, picks the top **$n_{\text{probe}}$** closest clusters (e.g., check 16 buckets out of 4,096), and performs brute-force comparison **only inside those buckets**.
* **Query Time Complexity:**
  $$O\!\left(n_{\text{list}} \cdot d + \frac{n_{\text{probe}}}{n_{\text{list}}} \cdot N \cdot d\right)$$
  (When $n_{\text{list}} \approx \sqrt{N}$ and $n_{\text{probe}}$ is small, this is roughly **$O(\sqrt{N} \cdot d)$**.)
* **Memory Complexity:** Very low overhead (`vectors + cluster IDs`). With **IVF-PQ (Product Quantization)**, vectors are compressed into short byte codes, cutting RAM by $8\times–32\times$.
* **Pros & Cons:**
  * ✅ Much lower RAM than HNSW—great for 10M–1B+ vectors on tight memory budgets.
  * ❌ Requires an upfront `train()` step; if data distribution drifts heavily over time, clusters can become imbalanced.

#### 3. HNSW Index (Hierarchical Navigable Small World — Default in ChromaDB, Qdrant, Weaviate)
* **How it works (Multi-Layer Proximity Graph — like a Skip List + Highway Network):**
  * Builds a hierarchy of linked graphs where each vector is a node connected to up to $M$ nearest neighbors.
  * **Top layers** are sparse with **long-range links** ("express highways" to jump rapidly across the vector space).
  * **Layer 0 (bottom)** contains **all vectors** with dense short-range links ("local streets").
  * **Query phase:** Starts at an entry node in the top layer, greedily hops to whichever neighbor is closer to the query until it hits a local minimum, drops down one layer, and repeats until Layer 0 (`efSearch` controls how many candidates are explored for higher recall).
* **Build / Insert Complexity:** $O(N \log N \cdot d)$ (supports incremental inserts without global retraining!).
* **Query Time Complexity:** **$O(\log N \cdot d)$** — **logarithmic / sub-linear!** Going from 100K vectors to 10M vectors barely increases search hops.
* **Memory Complexity:** $O(N \cdot (d + M))$ — **high RAM usage** because you must store both the vectors and the graph adjacency links ($M$ neighbors across layers).
* **Pros & Cons:**
  * ✅ Fastest query latency (`<10–20 ms`) with very high recall (`95%–99%`) and dynamic streaming inserts.
  * ❌ Memory-hungry for very large datasets (100M+ vectors) unless combined with quantization (`HNSW + SQ8/PQ`).

---

### Q8. Summary Comparison & Which Index to Use in Which Situation?

| Index Type | Query Complexity | Recall | RAM Usage | Needs Training? | Best Situation to Use |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Flat (Exact)** | $O(N \cdot d)$ | **100%** | Low ($N \cdot d$) | No | Small KBs (**$<50\text{K}$ chunks**), exact benchmark baselines, or when 100% recall is mandatory |
| **IVF-Flat** | $O\!\left(n_{\text{list}}\cdot d + \frac{n_{\text{probe}}}{n_{\text{list}}} N d\right)$ | 90%–98% | Low | Yes ($k$-means) | Medium-to-large static datasets (**1M–50M**) where RAM is limited and slight latency (`20–50 ms`) is fine |
| **IVF-PQ** | Same as IVF (with fast ADC lookup) | 80%–93% | **Very Low** | Yes ($k$-means + PQ) | Massive scale (**50M–1B+ vectors**) when full vectors cannot fit in RAM |
| **HNSW** | **$O(\log N \cdot d)$** | **95%–99%+** | **High** ($+ M$ graph edges) | No (incremental) | **Production low-latency RAG** (**100K–50M**), frequent live document updates (**ChromaDB / Qdrant default**) |

#### Quick Decision Rule for Interviews:
* **$< 50\text{K}$ chunks (e.g., EngPilot early KB):** Flat or HNSW (ChromaDB uses HNSW out of the box, fast either way).
* **100K–50M chunks, real-time ingestion + sub-20ms latency needed (Production RAG):** **HNSW** (optionally with Int8/FP16 quantization to save RAM).
* **100M+ chunks with strict RAM/cost limits:** **IVF-PQ** (or disk-backed **DiskANN** / HNSW+PQ), optionally followed by reranking top-50 candidates with exact FP32 vectors.

---

## 7. EngPilot Project-Specific Interview Q&A

1. **Q: Why did you convert PDFs to Markdown with Docling before chunking instead of blindly splitting PDF text every 500 characters?**
   **A:** Naive fixed-size character splitting breaks error stack traces, SQL queries, and code blocks mid-line and strips heading hierarchy. Converting PDFs to Markdown with **Docling** preserves headings (`#`, `##`, `###`) and code blocks so `MarkdownHeaderTextSplitter` keeps each section semantically intact and attaches section titles as chunk metadata for exact citations.

2. **Q: Why isn't vector search alone enough for an engineering troubleshooting copilot like EngPilot?**
   **A:** Dense embeddings capture semantic meaning (*"database connection failed"*) well, but struggle on exact error tokens like `HikariPool-1`, `NonUniqueResultException`, `HTTP 405`, or `Exit 137`. Combining **BM25 keyword search + ChromaDB HNSW vector search** with **Reciprocal Rank Fusion (RRF)** ensures both exact identifiers and conceptual queries rank accurately.

3. **Q: How does EngPilot behave when an engineer asks about a brand-new library CVE or live cloud outage that isn't in the internal docs?**
   **A:** That's why EngPilot uses **Agentic RAG (LangGraph)** rather than single-pass RAG. After hybrid retrieval, an **Evidence Grader** evaluates whether the internal chunks actually answer the query. If evidence is `WEAK` (even after query rewriting), it routes to **Tavily web search**, grades the web results, and explicitly labels the response with an external-source warning and URLs.