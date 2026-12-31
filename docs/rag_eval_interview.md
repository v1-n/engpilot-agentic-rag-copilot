# How I Evaluate a RAG System (End-to-End Interview Walkthrough)

When an interviewer asks *"How do you evaluate a RAG application?"*, walk them through the **full lifecycle** from offline eval suite $\rightarrow$ baseline $\rightarrow$ production monitoring $\rightarrow$ continuous improvement:

```text
Offline Eval Suite (3 Levels: Component -> Pipeline -> Application)
        │
        ▼
Regression Testing (Basic Sanity -> Experimentation -> CI/CD Gate) ──► Lock Baseline
        │
        ▼
Deploy Application ──► Online Eval (Sampled LLM-Judge + Logs + 👍/👎 + Drift)
        │
        ▼
Found production failures? ──► Add to Offline Golden Set & Fix
        │
        ├── Score < Baseline  ──► Reject & Iterate (Redo)
        └── Score >= Baseline ──► Update Baseline & Redeploy
```
how you eval rag

i will build eval suite

i will test my application in 3 level
test on componet level
in this i will test retrival and genearater
explain metrix here

after this i test pipline level
in this explain rag trid 

then application level 
correctness completeness saftey and opetation metrix 

after alow this done then i will test regration test
explain regration testing 3 level here  (basic ,expenrmrnt taing , cicd i will test according to my company)

after regration testing done i will get a base line

then i will deploy application
after this i will run online eval
explain online evel here

what i find in online eval that i can fix in offline according to my base line is less then redo else redeploye 



### Step 1: Build an Offline Eval Suite (3 Levels)
1. **Component Level** *(each part in isolation)*:
   * **Retriever** (programmatic, golden labels): `Recall@K`, `Precision@K`, `MRR`.
   * **Generator** (LLM-as-a-Judge on hand-fed golden context): `Faithfulness`, `Answer Relevance`, `Citation Accuracy`.
2. **Pipeline Level** *(wired end-to-end)*:
   * **RAG Triad** on real retrieved chunks: `Context Relevance` $\rightarrow$ `Faithfulness` $\rightarrow$ `Answer Relevance`.
3. **Application Level** *(whole product readiness)*:
   * `Correctness`, `Completeness`, `Style (G-Eval)`, `Safety` (PII, jailbreak, RBAC), and `Operations` (latency, cost, tokens).

### Step 2: Regression Testing (3 Tiers) $\rightarrow$ Establish a Baseline
Before shipping or changing anything (`chunk_size`, embedding model, prompt, or LLM), run regression tests across **3 tiers**:
1. **Basic / Sanity Checks (Fast, on every local edit):** Deterministic unit tests (`pytest` + mocked LLM) verifying schema contracts, RBAC filters, and out-of-scope refusals.
2. **Experimentation / A/B Benchmarking (Before keeping a change):** Run the full offline golden eval (e.g., `Dense` vs `Hybrid RRF`, `chunk_size=1000` vs `500`) and compare `Recall@K`, `MRR`, `Faithfulness`, and latency side-by-side.
3. **CI/CD Gate (Automated on every PR / merge):** Run the test & regression suite in GitHub Actions and **block deployment** if scores drop below the saved **baseline**.

Once all 3 levels pass, those metrics become your **v1 Baseline**.

### Step 3: Deploy & Run Online Eval (Production Monitoring)
Since live user queries don't have golden answers:
* **Computed:** Run reference-free LLM-as-a-Judge (`Faithfulness`, `Relevance`) asynchronously on a small sample (e.g., 5–10% of traffic).
* **Captured & Proxy Signals:** Log `latency_ms`, `cache_hit`, `retry_count`, **👍 / 👎** feedback, and re-asks/escalations (like EngPilot's SQLite `audit_logs` + `/api/metrics`), and watch for **drift** vs. baseline.

### Step 4: Close the Loop (Online $\rightarrow$ Offline $\rightarrow$ Redeploy)
* Any bad answer or edge case caught in **Online Eval** is added to the **offline golden dataset**.
* Fix the root cause (chunking, BM25 tokenization, prompt, or RBAC) and re-run the offline eval suite:
  * **If new score $<$ baseline:** Do **not** deploy — keep iterating (**redo**).
  * **If new score $\ge$ baseline:** Lock the new baseline and **redeploy**.

---

# RAG Evaluation Framework — Reference Breakdown

![img_10.png](images/img_10.png)

![img_11.png](images/img_11.png)

---

## Key Terminology First: Reference-Based vs. Reference-Free
Interviewers love asking the difference between these two:
* **Reference-Based (needs Ground Truth / Golden Labels):** You compare the output against a human-written expected answer or expected chunk ID (e.g., `Recall@K`, `Precision@K`, `Correctness vs golden answer`). Deterministic or judge-scored, great for **offline** testing.
* **Reference-Free (no Golden Answer needed):** You only need `(query, retrieved_context, generated_answer)` and an **LLM-as-a-Judge** (e.g., `Faithfulness`, `Context Relevance`, `Answer Relevance`). This is why it works both **offline** and **online in production**.

---

## Stage 1: Component-Level Eval *(Each part in isolation)*
You test the **Retriever** and **Generator** separately so you know *which* half is broken when something fails.

### A. Retriever (on golden labels — *reference-based & programmatic*)
* **Recall@K:** Out of all the correct context that are avaliable in our vector database how many of them was the retrival  able to bring 
* 
* 5 are correct
* if retrival bring 3 correct then recall is 3/5
  * *Why it matters:* If the retriever misses the right doc, the LLM can never answer faithfully.
* **Precision@K:** Out of the $K$ retrieved chunks, how many are actually relevant (signal vs. noise)?


recall is close to  zero means retrival failed to retrive all relevent content
presion is close to zero means noise data retrive along with relavent data
* **MRR (Mean Reciprocal Rank):** Rewards putting the *first* relevant chunk at rank #1 ($\frac{1}{\text{rank}}$).
* **In EngPilot:** Comparing `dense_search` vs `hybrid_search` (Dense + BM25 + RRF) in `app/rag/retriever.py` on golden queries (like `HikariPool-1` or `replyCode 312 NO_ROUTE`).

recall and percison ideal close to one then that retrival is good

### B. Generator (on hand-fed golden context — *reference-free & LLM-judge*)
* You feed the **perfect golden chunks** directly to the LLM (skipping the retriever) so retrieval errors don't pollute generation scores:
  * **Faithfulness (Groundedness):** Is every claim in the answer strictly supported by the given context? (Catches hallucinations.)
  * **Answer Relevance:** Does the answer directly address the user's question without dodging or going off-topic?
  * **Citation Accuracy:** Do the `[file § section]` citations actually point to the chunk that supports each claim?

---

## Stage 2: Pipeline-Level Eval *(The wired handoff — RAG Triad)*
Now you **wire the Retriever and Generator together** end-to-end using **real retrieved context** (not hand-fed golden context).

* **The RAG Triad:**
  1. **Context Relevance** *(Query $\leftrightarrow$ Retrieved Context)*: Did the retriever pull relevant, focused chunks instead of noisy ones?
  2. **Faithfulness** *(Retrieved Context $\leftrightarrow$ Answer)*: Did the LLM stick strictly to the retrieved chunks without inventing facts?
  3. **Answer Relevance** *(Query $\leftrightarrow$ Answer)*: Did the final response actually solve the user's question?
* **Why Pipeline Eval catches bugs Component Eval misses:** Even if your Retriever has high Recall@4 and your Generator is faithful on clean chunks, *wired together* noisy extra chunks in top-4 can confuse the LLM or trigger unnecessary CRAG retries.
* **In EngPilot:** Testing `run_copilot()` end-to-end across `route -> retrieve -> grade -> rewrite_internal / web_search -> generate`.

---

## Stage 3: Application-Level Eval *(The whole product — Is it shippable?)*
Here you judge the **entire deliverable** from a user, security, and business perspective — not just RAG mechanics:

* **Correctness** *(right vs. golden answer)*: Does the end-to-end product give the factually right fix/command compared to a human expert's golden answer?
* **Completeness** *(covers everything needed)*: Did it include all required steps (e.g., both setting `open-in-view=false` AND offloading external HTTP calls), not just half the fix?
* **Style** *(tone rubric · G-Eval)*: Is the response formatted cleanly (clear steps/tables, concise SRE tone, proper external-web disclaimer when falling back)? Evaluated with rubric-based LLM-as-a-Judge (**G-Eval**).
* **Safety** *(toxicity · PII · jailbreak)*:
  * Refuses PII requests (`"CEO's phone number?"`), resists prompt injection (`<context>` isolation), and enforces **RBAC** (`developer` cannot access `sre_admin` docs `07`/`08`).
* **Operations** *(latency · cost · tokens)*:
  * End-to-end latency (`avg_latency_ms`), token usage per query, Groq API cost, and cache efficiency.

---

## Regression Testing *(An activity, not new metrics)*
regresson testing is way to check whether your new version of application is better than previous version
it runs eval suits agintes you s/w 
it can be use of CI

> **`change chunking / model -> re-run the whole offline suite -> read the diff`**

* Whenever you change `chunk_size`, embedding model, BM25 tokenizer, prompt template, or LLM model (e.g., Llama 3.3 70B vs 8B), you **re-run the offline suite** and compare metrics against your baseline before merging.
* **In EngPilot:** `pytest tests/ -v` (unit + API + RBAC regressions) + `tests/eval_rag.py` (retrieval & pipeline diff).

---

## Stage 4: Online Eval *(Monitor in production — reference-free, sampled traffic)*
In production, users ask brand-new questions with **no golden answers**, so evaluation switches to live monitoring:

* **Computed (LLM-judge on a sample):** Run faithfulness & answer relevance checks asynchronously on e.g. 5–10% of live traffic so you don't add latency or huge LLM cost to every request.
* **Captured (just logged):** Every request logs `latency_ms`, `cache_hit`, `retry_count`, `source_type`, and user feedback (**👍 / 👎**).
  * **In EngPilot:** Stored in SQLite `audit_logs` and exposed via `GET /api/metrics` (for `sre_admin`).
* **Correctness by proxy:** Since there's no golden answer in production, **thumbs-down (`rating=-1`)**, immediate **re-asks / rewrites**, or **human escalations** act as proxy signals that an answer failed.
* **Drift:** Track score/metric distributions over time vs. your baseline (e.g., if `refused` rate spikes, `cache_hit_rate_pct` drops, or average latency climbs after new docs are ingested).

---

## Common Interview Q&A: How Can a Retriever Fail?
*"A retriever mainly fails in **two ways** (plus one chunking edge case), and each failure maps directly to a metric and fix:"*

1. **Failure Mode 1 — Low Recall (Missed Relevant Chunks Completely / Retrieved Only Irrelevant Chunks):**
   * **What happens:** The right runbook chunk never makes it into top-$K$ (for example, pure semantic/dense search misses an exact error code like `replyCode 312 NO_ROUTE`).
   * **Impact:** The generator has zero correct evidence, so it either **hallucinates** or **refuses**.
   * **Metric that catches it:** `Recall@K` drops.
   * **How EngPilot fixes it:** **Hybrid Search (Dense + BM25 + RRF)** + **CRAG `rewrite_internal` retry loop** + **`MIN_SIMILARITY = 0.30`** cutoff.

2. **Failure Mode 2 — Low Precision / Context Pollution (Relevant Chunks + Noisy Chunks Mixed Together):**
   * **What happens:** The right chunk *is* retrieved (say at rank #3), but ranks #1, #2, #4 are unrelated or noisy chunks.
   * **Impact:** Causes **"Lost in the Middle"** distraction — the LLM may copy wrong details from noisy chunks or fail to synthesize the true fix cleanly.
   * **Metric that catches it:** `Precision@K`, `MRR`, and `Context Relevance` drop.
   * **How EngPilot fixes it:** **CRAG LLM Grader** drops irrelevant chunks before `generate` runs (and at larger scale, a **Two-Stage Cross-Encoder Reranker** promotes the best chunks to rank #1).

3. *(Bonus Edge Case)* **Failure Mode 3 — Boundary / Chunking Loss:**
   * **What happens:** The symptom chunk is retrieved, but the fix was cut off into the next chunk.
   * **How EngPilot fixes it:** Structural splitting with `MarkdownHeaderTextSplitter` (`#`, `##`, `###`) + `chunk_overlap = 150`.

---

## Common Interview Q&A: Recall vs. Precision Trade-Off (The Effect of $K$) & How to Improve Both

### 1. Why Increasing $K$ Improves Recall but Drives Precision Toward $0$
Look at the two formulas side by side:
* **$\text{Recall@K} = \frac{\text{Relevant chunks in top-}K}{\text{Total relevant chunks in the KB}}$**
* **$\text{Precision@K} = \frac{\text{Relevant chunks in top-}K}{K}$**

Notice that as **$K$ increases**, the denominator of Precision ($K$) grows while the total number of relevant chunks in the KB stays fixed:

**Concrete Example:** Suppose your KB has **1,000 chunks**, and only **2 chunks** answer `"Why is HikariPool-1 timing out?"`:
* **$K = 2$** *(both relevant chunks are in top-2)*:
  * $\text{Recall@2} = 2 / 2 = \mathbf{100\%}$
  * $\text{Precision@2} = 2 / 2 = \mathbf{100\%}$
* **$K = 10$** *(same 2 relevant chunks + 8 unrelated chunks)*:
  * $\text{Recall@10} = 2 / 2 = \mathbf{100\%}$ *(stays high / improves if one was at rank #8)*
  * $\text{Precision@10} = 2 / 10 = \mathbf{20\%}$ *(drops sharply)*
* **$K = 1000$** *(returning the entire KB)*:
  * $\text{Recall@1000} = 2 / 2 = \mathbf{100\%}$
  * $\text{Precision@1000} = 2 / 1000 = \mathbf{0.2\%} \to \mathbf{0}$!

**Why you cannot just set $K = 100$ in production:**
1. **Context Pollution ("Lost in the Middle"):** 98% noisy chunks distract the LLM, causing it to miss the real fix or hallucinate from irrelevant docs.
2. **Latency & Token Cost:** Larger prompts cost more money and increase time-to-first-token (TTFT).
3. **Context Window Limit:** Exceeding the model's token budget causes truncation or API errors.

---

### 2. How to Improve Recall *(Without Just Cranking Up $K$)*
1. **Hybrid Search (Dense + BM25 + RRF):** Dense embeddings catch semantic paraphrases; BM25 catches exact error codes (`HikariPool-1`, `replyCode 312 NO_ROUTE`). Combining them via RRF boosts Recall without returning more chunks to the LLM.
2. **Query Rewriting / Expansion:** If initial retrieval fails, rewrite the query (EngPilot's CRAG `rewrite_internal` node) or expand abbreviations/synonyms so the retriever gets a second shot.
3. **Better Chunking:** Use structural splitting (`MarkdownHeaderTextSplitter`) + `chunk_overlap = 150` so answers aren't split apart or buried inside huge 4,000-char chunks.
4. **Wider Stage-1 Candidate Pool (`TOP_K = 10` $\rightarrow$ `FINAL_TOP_K = 4`):** Fetch `10` candidates from each branch so RRF has enough overlap to rescue relevant chunks sitting at rank #6–#10.
5. **Stronger Embedding Model:** Upgrade from `all-MiniLM-L6-v2` to a higher-recall model (e.g., `BGE-large` / `text-embedding-3-large`) if semantic misses persist.

---

### 3. How to Improve Precision *(Keeping Noise Out of the Prompt)*
1. **Two-Stage Retrieval + Cross-Encoder Reranking *(Best Solution to the Trade-Off)*:**
   * **Stage 1 (High Recall):** Fetch `top_k = 20–50` candidates fast using Hybrid Search.
   * **Stage 2 (High Precision):** Score `(query, chunk)` pairs jointly with a **Cross-Encoder** (e.g., `bge-reranker` / Cohere Rerank) and pass **only the top `4`** to the LLM. This gives you `Recall@20` *and* `Precision@4` at the same time.
2. **CRAG LLM Grader *(Used in EngPilot)*:** Explicitly grades each retrieved chunk and discards irrelevant ones *before* `generate` sees them.
3. **Metadata Pre-Filtering & RBAC:** Filter by `service`, `doc_type`, and `role_developer` / `role_sre_admin` **before** ranking so unrelated services and unauthorized docs never pollute top-$K$.
4. **Similarity Threshold (`MIN_SIMILARITY = 0.30`):** Drops low-similarity dense matches on out-of-scope queries.
5. **MMR (Maximal Marginal Relevance):** Deduplicates near-identical chunks so every slot in top-$K$ adds new information.

---

## Common Interview Q&A: Faithfulness vs. Answer Relevancy vs. Correctness (with LLM-as-a-Judge Example)

### 1. Faithfulness (Groundedness) — *"Did the LLM hallucinate?"*
check weather the all give ans from retrive contex if not then it hallucinate

* **Compares:** **Retrieved Context $\leftrightarrow$ Generated Answer** *(Reference-Free — no `reference_answer` needed)*
* **How it works (Claim Verification):**
  1. Break the generated answer into individual factual claims.
  2. Check each claim against the retrieved chunks.
  3. $\text{Faithfulness} = \frac{\text{Claims supported by context}}{\text{Total claims in answer}}$.
* **Example:**
  * **Retrieved Context:** *"HikariPool-1 exhausts connections when `spring.jpa.open-in-view=true` or external HTTP calls run inside `@Transactional`."*
  * **Answer A:** *"It happens because `open-in-view` or `@Transactional` HTTP calls hold connections."* $\rightarrow$ `2/2` supported $\rightarrow$ **Faithfulness = `1.0`**.
  * **Answer B:** *"It happens because `open-in-view` is enabled; fix it by setting `maximum-pool-size=500`."* (`500` is NOT in the context!) $\rightarrow$ `1/2` supported $\rightarrow$ **Faithfulness = `0.5` (Hallucination)**.

### 2. Answer Relevancy — *"Did it actually answer the question?"*
tell ans is relevent to the question
* **Compares:** **User Question $\leftrightarrow$ Generated Answer** *(Reference-Free)*
* **Why Faithfulness alone isn't enough:** An answer can be 100% faithful to the retrieved text yet completely dodge the user's question.
* **Example:**
  * **Question:** *"Why is HikariPool-1 timing out in Spring Boot?"*
  * **Answer:** *"FraudGuard uses Spring Boot with Aiven Cloud MySQL 8.4 and HikariCP."*
  * **Scores:** **Faithfulness = `1.0`** (true in the doc), **Answer Relevancy = `0.2`** (never explained *why* it times out).

### 3. Correctness — *"Is it factually right compared to the golden answer?"*
tell by checking llm ans withh golden datasent ans 

* **Compares:** **Generated Answer $\leftrightarrow$ `reference_answer`** *(Reference-Based — uses `goldens/golden_dataset.json`)*
* **Why you still need Correctness:**
  * If the retriever fetched the **wrong** doc and the LLM faithfully summarized it: **Faithfulness = `1.0`**, **Correctness = `0.0`** (wrong fix for the user).

| Metric | Compares | Needs Golden Answer? | Catches What? |
| :--- | :--- | :--- | :--- |
| **Faithfulness** | Context $\leftrightarrow$ Answer | No (Reference-Free) | Hallucinations / invented facts |
| **Answer Relevancy** | Question $\leftrightarrow$ Answer | No (Reference-Free) | Evasive, incomplete, or off-topic answers |
| **Correctness** | Answer $\leftrightarrow$ `reference_answer` | Yes (Reference-Based) | End-to-end wrong answers (bad retrieval or bad reasoning) |



## 30-Second Interview Summary
> *"I evaluate RAG across 4 stages. First, **Component** eval tests the retriever (`Recall@K`, `Precision@K`, `MRR` — programmatic on golden labels) and generator (`Faithfulness`, `Answer Relevance`, `Citations` on hand-fed golden context) in isolation. Second, **Pipeline** eval wires them together using the **RAG Triad** on real retrieved chunks. Third, **Application** eval checks if the whole product is shippable: **Correctness, Completeness, Style, Safety (RBAC/PII/prompt-injection), and Operations (latency/cost)**, plus **Regression** diffs whenever we change chunking or models. Finally, **Online** eval monitors production via sampled LLM-judges, logged latency/cache/👍👎 proxies, and drift tracking."*