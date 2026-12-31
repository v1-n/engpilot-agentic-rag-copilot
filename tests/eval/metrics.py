def score_precision_and_recall(
        retrieved_docs: list[dict],
        golden_relevant: list[dict]
) -> tuple[float | None, float | None]:
    if not golden_relevant:
        return None, None

    if not retrieved_docs:
        return 0.0, 0.0

    relevant_chunk_count = 0
    matched_golden_indices = set()

    for chunk in retrieved_docs:
        chunk_doc_id = str(chunk["metadata"].get("doc_id", "")).lower()
        chunk_text = chunk["document"].lower().replace("\\_", "_")

        chunk_is_relevant = False
        for idx, rel in enumerate(golden_relevant):
            if chunk_doc_id == rel["doc_id"].lower() and any(
                ev.lower() in chunk_text for ev in rel.get("evidence", [])
            ):
                chunk_is_relevant = True
                matched_golden_indices.add(idx)

        if chunk_is_relevant:
            relevant_chunk_count += 1

    precision_at_k = relevant_chunk_count / len(retrieved_docs)
    recall_at_k = (
        len(matched_golden_indices) / len(golden_relevant)
        if golden_relevant
        else 0.0
    )
    return precision_at_k, recall_at_k