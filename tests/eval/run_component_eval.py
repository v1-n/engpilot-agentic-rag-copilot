from pathlib import Path
import json
from rich.console import Console
from rich.table import Table
from app.rag.retriever import (
    dense_search,
    get_bm25_index,
    hybrid_search,
    resolve_role_filters,
    sparse_search,
)
from tests.eval.metrics import score_precision_and_recall

cases = json.loads(
    Path("/home/vivek/Dev/engpilot-agentic-rag-copilot/goldens/golden_dataset.json").read_text()
)
bm25, ids, documents, metadatas = get_bm25_index()
kb_cases = [c for c in cases if c["kind"] == "kb"]

scores = {
    "Dense": {"p": [], "r": []},
    "Sparse": {"p": [], "r": []},
    "Hybrid": {"p": [], "r": []},
}

for case in kb_cases:
    effective_filters = resolve_role_filters(role=case["role"])

    results = {
        "Dense": dense_search(query=case["question"], filters=effective_filters, top_k=4),
        "Sparse": sparse_search(
            query=case["question"],
            bm25=bm25,
            ids=ids,
            documents=documents,
            metadatas=metadatas,
            filters=effective_filters,
            top_k=4,
        ),
        "Hybrid": hybrid_search(query=case["question"], role=case["role"], final_top_k=4),
    }

    for mode, docs in results.items():
        p, r = score_precision_and_recall(docs, case["relevant"])
        scores[mode]["p"].append(p)
        scores[mode]["r"].append(r)

table = Table(title="Retrieval Component Eval (K=4)")
table.add_column("Mode")
table.add_column("Avg Precision@4", justify="right")
table.add_column("Avg Recall@4", justify="right")

for mode, vals in scores.items():
    avg_p = sum(vals["p"]) / len(vals["p"])
    avg_r = sum(vals["r"]) / len(vals["r"])
    table.add_row(mode, f"{avg_p:.3f}", f"{avg_r:.3f}")

Console().print(table)
