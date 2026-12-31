import re
from functools import lru_cache
from pathlib import Path
import chromadb
from rich.pretty import pprint
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
from app.rag.ingestion import COLLECTION_NAME, get_embedding_model

BASE_DIR = Path(__file__).resolve().parents[2]
VECTOR_STORE = BASE_DIR / "data" / "vector_store"

TOP_K = 10
FINAL_TOP_K = 4
RRF_K = 60
MIN_SIMILARITY = 0.30

STOPWORDS = set(ENGLISH_STOP_WORDS) - {"not", "no", "never"}
ALLOWED_ROLES = {"developer", "sre_admin"}


@lru_cache(maxsize=1)
def get_collection():
    client = chromadb.PersistentClient(path=str(VECTOR_STORE))
    return client.get_collection(name=COLLECTION_NAME)


def tokenize(text: str) -> list[str]:
    # 1. Unescape Docling's Markdown backslashes and strip possessives ('s / ’s)
    clean_text = text.replace("\\_", "_").replace("\\-", "-")
    clean_text = re.sub(r"['’]s\b", "", clean_text)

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


@lru_cache(maxsize=1)
def get_bm25_index():
    collection = get_collection()
    records = collection.get(include=["documents", "metadatas"])
    ids = records["ids"]
    documents = records["documents"]
    metadatas = records["metadatas"]

    if not documents:
        raise ValueError("No documents found in ChromaDB!")

    tokenized_docs = [tokenize(doc) for doc in documents]
    bm25 = BM25Okapi(tokenized_docs)
    print(f"BM25 index created with {len(documents)} chunks")

    return bm25, ids, documents, metadatas


def clear_retriever_cache() -> None:
    """Invalidate cached Chroma collection handle and BM25 index after re-ingestion."""
    get_bm25_index.cache_clear()
    get_collection.cache_clear()


def matches_filters(metadata: dict, filters: dict | None) -> bool:
    if not filters:
        return True
    for key, value in filters.items():
        if metadata.get(key) != value:
            return False
    return True


def sparse_search(
    query: str,
    bm25: BM25Okapi,
    ids: list[str],
    documents: list[str],
    metadatas: list[dict],
    filters: dict | None = None,
    top_k: int = TOP_K,
) -> list[dict]:
    if not query or not query.strip():
        return []

    tokenized_query = tokenize(query)
    if not tokenized_query:
        return []

    doc_scores = bm25.get_scores(tokenized_query)

    ranked_indices = sorted(
        range(len(doc_scores)),
        key=lambda k: doc_scores[k],
        reverse=True,
    )

    ranked_results = []
    for index in ranked_indices:
        if doc_scores[index] <= 0:
            break
        if not matches_filters(metadatas[index], filters):
            continue

        ranked_results.append({
            "id": ids[index],
            "document": documents[index],
            "metadata": metadatas[index],
            "bm25_score": float(doc_scores[index]),
        })
        if len(ranked_results) == top_k:
            break

    return ranked_results


def build_chroma_filter(filters: dict | None) -> dict | None:
    if not filters:
        return None
    if len(filters) == 1:
        key, value = next(iter(filters.items()))
        return {key: value}
    return {
        "$and": [
            {key: value}
            for key, value in filters.items()
        ]
    }


def dense_search(
    query: str,
    filters: dict | None = None,
    top_k: int = TOP_K,
    min_similarity: float = MIN_SIMILARITY,
) -> list[dict]:
    if not query or not query.strip():
        return []

    collection = get_collection()
    total_count = collection.count()
    if total_count == 0:
        return []

    embedding_model = get_embedding_model()
    query_vec = embedding_model.encode(
        query,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )

    results = collection.query(
        query_embeddings=[query_vec.tolist()],
        n_results=min(top_k, total_count),
        where=build_chroma_filter(filters),
        include=["documents", "metadatas", "distances"],
    )

    ranked_results = []
    for doc_id, doc, meta, dist in zip(
        results["ids"][0],
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
    ):
        similarity = float(1.0 - dist)
        if similarity < min_similarity:
            continue

        ranked_results.append({
            "id": doc_id,
            "document": doc,
            "metadata": meta,
            "distance": float(dist),
            "similarity": similarity,
        })

    return ranked_results


def _format_citation(metadata: dict) -> str:
    source = metadata.get("source_file", "unknown_source")
    section = metadata.get("Header 2") or metadata.get("Header 1")
    if section:
        return f"[{source} § {section}]"
    return f"[{source}]"


def reciprocal_rank_fusion(
    sparse_results: list[dict],
    dense_results: list[dict],
    final_top_k: int = FINAL_TOP_K,
) -> list[dict]:
    fused_results = {}

    for results in [sparse_results, dense_results]:
        for rank, result in enumerate(results, start=1):
            chunk_id = result["id"]
            rrf_score = 1.0 / (RRF_K + rank)

            if chunk_id not in fused_results:
                fused_results[chunk_id] = {
                    **result,
                    "citation": _format_citation(result.get("metadata", {})),
                    "rrf_score": 0.0,
                }
            else:
                if "similarity" in result:
                    fused_results[chunk_id]["similarity"] = result["similarity"]
                if "bm25_score" in result:
                    fused_results[chunk_id]["bm25_score"] = result["bm25_score"]

            fused_results[chunk_id]["rrf_score"] += rrf_score

    final_results = sorted(
        fused_results.values(),
        key=lambda item: item["rrf_score"],
        reverse=True,
    )

    return final_results[:final_top_k]


def resolve_role_filters(role: str = "developer", filters: dict | None = None) -> dict:
    if role not in ALLOWED_ROLES:
        raise ValueError(
            f"Retriever :Invalid role '{role}'. Allowed roles: {sorted(ALLOWED_ROLES)}"
        )

    effective_filters = {
        k: v
        for k, v in (filters or {}).items()
        if not k.startswith("role_")
    }
    effective_filters[f"role_{role}"] = True
    return effective_filters

def hybrid_search(
    query: str,
    filters: dict | None = None,
    top_k: int = TOP_K,
    role: str = "developer",
    final_top_k: int = FINAL_TOP_K,
) -> list[dict]:

    effective_filters = resolve_role_filters(role=role, filters=filters)

    bm25, ids, documents, metadatas = get_bm25_index()

    dense_results = dense_search(
        query=query,
        filters=effective_filters,
        top_k=top_k,
    )
    sparse_results = sparse_search(
        query=query,
        bm25=bm25,
        ids=ids,
        documents=documents,
         metadatas=metadatas,
        filters=effective_filters,
        top_k=top_k,
    )

    final_results=reciprocal_rank_fusion(
        sparse_results=sparse_results,
        dense_results=dense_results,
        final_top_k=final_top_k,
    )
    return final_results


if __name__ == "__main__":
    results = hybrid_search(
        "What is the CEO's phone number?",
        filters={"developer": True},
        final_top_k=4,
    )

    pprint(results, expand_all=True)
    print("*"*10)
