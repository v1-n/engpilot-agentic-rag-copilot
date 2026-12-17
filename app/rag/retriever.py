import re
from pathlib import Path
import chromadb
from rank_bm25 import BM25Okapi
from app.rag.ingestion import COLLECTION_NAME, DATA_DIR, get_embedding_model
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS



BASE_DIR = Path(__file__).resolve().parents[2]
VECTOR_STORE = BASE_DIR / "data" / "vector_store"


TOP_K = 10
FINAL_TOP_K = 4
RRF_K = 60


embedding_model =get_embedding_model()

client = chromadb.PersistentClient(
    path=str(VECTOR_STORE)
)

collection = client.get_collection(
    name=COLLECTION_NAME
)

STOPWORDS = set(ENGLISH_STOP_WORDS) - {"not", "no", "never"}

def tokenize(text: str) -> list[str]:
    # 1. Unescape Docling's Markdown backslashes (e.g., user\_devices -> user_devices)
    clean_text = text.replace("\\_", "_").replace("\\-", "-")

    # 2. Extract words and code identifiers before lowercasing
    raw_tokens = re.findall(r"[a-zA-Z0-9_]+(?:-[a-zA-Z0-9_]+)*", clean_text)

    final_tokens = []
    for raw in raw_tokens:
        lower_full = raw.lower()
        if lower_full not in STOPWORDS:
            final_tokens.append(lower_full)

        # 3. Split camelCase (emailTaskExecutor -> email, task, executor)
        # and snake_case / kebab-case (user_devices -> user, devices)
        camel_split = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", raw)
        camel_split = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", camel_split)
        sub_tokens = re.split(r"[_\-\s]+", camel_split.lower())

        if len(sub_tokens) > 1:
            for sub in sub_tokens:
                if sub and sub not in STOPWORDS and sub != lower_full:
                    final_tokens.append(sub)

    return final_tokens

def build_bm25_index():
    records = collection.get(
        include=['documents','metadatas']
    )
    ids = records['ids']
    documents = records["documents"]
    metadatas = records["metadatas"]

    if not documents:
        raise ValueError("No documents found in ChromaDB!")

    tokenized_docs = [tokenize(doc) for doc in documents]
    bm25 = BM25Okapi(tokenized_docs)
    print(f"BM25 index created with {len(documents)} chunks")

    return bm25, ids, documents, metadatas

def sparse_search(
    query: str,
    bm25: BM25Okapi,
    ids: list[str],
    documents: list[str],
    metadatas: list[dict],
    top_k: int = TOP_K,
) -> list[dict]:

    tokenized_query = tokenize(query)
    if not tokenized_query:
        return []
    doc_scores = bm25.get_scores(tokenized_query)

    ranked_indices = sorted(
        range(len(doc_scores)),
        key=lambda k: doc_scores[k],
        reverse=True
    )

    ranked_results=[]
    for index in ranked_indices:
        if doc_scores[index]<=0:
            break
        ranked_results.append({
            "id": ids[index],
            "document": documents[index],
            "metadata": metadatas[index],
            "bm25_score": float(doc_scores[index])
        })
        if len(ranked_results) == top_k:
            break
    return ranked_results

def dense_search(
    query: str,
    top_k: int = TOP_K
):
    query_vec = embedding_model.encode(
        query,
        convert_to_numpy=True,
        normalize_embeddings=True
    )
    results = collection.query(
        query_embeddings=[query_vec.tolist()],
        n_results=top_k,
        include=["documents","metadatas","distances"]
    )

    ranked_results=[]
    ids = results["ids"][0]
    documents = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]
    for doc_id, doc, meta, dist in zip(ids, documents, metadatas, distances):
        ranked_results.append({
            "id": doc_id,
            "document": doc,
            "metadata": meta,
            "distance": float(dist),
        })

    return ranked_results

bm25,ids,documents,metadatas = build_bm25_index()

# sparse_results=sparse_search("UnknownHostException for MySQL Host",bm25,ids, documents, metadatas)
# print(sparse_results)

dense_results=dense_search("UnknownHostException for MySQL Host")
for i in dense_results:
    print(i,"")