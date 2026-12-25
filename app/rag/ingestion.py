import html
import re
import sys
from pathlib import Path
from typing import Any

import chromadb
import yaml
from docling.document_converter import DocumentConverter
from langchain_core.documents import Document
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)
from sentence_transformers import SentenceTransformer

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
COLLECTION_NAME = "engpilot_docs"

_embedding_model: SentenceTransformer | None = None


def get_embedding_model() -> SentenceTransformer:
    global _embedding_model
    if _embedding_model is None:
        _embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
    return _embedding_model


def convert_all_pdfs(directory: Path) -> None:
    pdf_files = sorted(directory.rglob("*.pdf"))
    if not pdf_files:
        print("No PDF files found!")
        return

    pdfs_to_convert = [
        pdf_path
        for pdf_path in pdf_files
        if not (
            pdf_path.with_suffix(".md").exists()
            and pdf_path.with_suffix(".md").stat().st_mtime >= pdf_path.stat().st_mtime
        )
    ]

    if not pdfs_to_convert:
        print("All PDFs are already converted to up-to-date Markdown files.")
        return

    converter = DocumentConverter()
    for pdf_path in pdfs_to_convert:
        print(f"Converting PDF to Markdown: {pdf_path.name}")
        result = converter.convert(pdf_path)
        markdown_text = html.unescape(result.document.export_to_markdown())
        output_path = pdf_path.with_suffix(".md")
        output_path.write_text(markdown_text, encoding="utf-8")
    print("PDF conversion completed!")


def _infer_pdf_metadata(file: Path, content: str) -> dict[str, Any]:
    """Extract metadata from header lines of Docling-converted PDF markdowns."""
    header_window = html.unescape(content[:800]).replace("\\_", "_")

    doc_id_match = re.search(r"Document ID:\s*([A-Za-z0-9_-]+)", header_window)
    doc_id = doc_id_match.group(1).lower() if doc_id_match else file.stem.lower()

    service_match = re.search(r"Service:\s*([A-Za-z0-9_-]+)", header_window)
    service = service_match.group(1).lower() if service_match else "general"

    if re.search(r"Access Role:\s*sre_admin\s*ONLY", header_window, re.IGNORECASE):
        allowed_roles = ["sre_admin"]
    else:
        roles_match = re.search(
            r"(?:Audience|Access Role):\s*([^\n|]+)", header_window, re.IGNORECASE
        )
        if roles_match:
            raw_roles = roles_match.group(1).lower()
            allowed_roles = [
                role for role in ("developer", "sre_admin") if role in raw_roles
            ] or ["developer", "sre_admin"]
        else:
            allowed_roles = ["developer", "sre_admin"]

    stem_lower = file.stem.lower()
    if "postmortem" in stem_lower:
        doc_type = "postmortem"
    elif "policy" in stem_lower:
        doc_type = "policy"
    elif "spec" in stem_lower:
        doc_type = "api_spec"
    elif "sop" in stem_lower or "handbook" in stem_lower:
        doc_type = "handbook"
    else:
        doc_type = "runbook"

    return {
        "doc_id": doc_id,
        "service": service,
        "doc_type": doc_type,
        "allowed_roles": allowed_roles,
    }


def extract_frontmatter(file: Path) -> tuple[dict[str, Any], str]:
    raw_text = file.read_text(encoding="utf-8")
    if raw_text.startswith("---"):
        parts = raw_text.split("---", 2)
        if len(parts) == 3:
            yaml_text, content = parts[1], parts[2]
            metadata = yaml.safe_load(yaml_text) or {}
            if "last_updated" in metadata:
                metadata["last_updated"] = str(metadata["last_updated"])
            metadata.setdefault("doc_id", file.stem.lower())
            metadata.setdefault("allowed_roles", ["developer", "sre_admin"])
            metadata["source_file"] = file.name
            return metadata, content

    clean_content = html.unescape(raw_text)
    metadata = _infer_pdf_metadata(file, clean_content)
    metadata["source_file"] = file.name
    return metadata, clean_content


def split_markdown_by_headers(markdown_content: str) -> list[Document]:
    headers_to_split_on = [
        ("#", "Header 1"),
        ("##", "Header 2"),
        ("###", "Header 3"),
    ]
    markdown_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=headers_to_split_on,
        strip_headers=False,
    )
    return markdown_splitter.split_text(markdown_content)


def merge_chunk_metadata(
    chunks: list[Document], metadata: dict[str, Any]
) -> list[Document]:
    for chunk in chunks:
        chunk.metadata.update(metadata)
    return chunks


def split_large_chunks(chunks: list[Document]) -> list[Document]:
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_overlap=150,
        chunk_size=1000,
        separators=["\n\n", "\n", " ", ""],
    )
    return text_splitter.split_documents(chunks)


def generate_chunk_ids(
    chunks: list[Document], metadata: dict[str, Any], fallback_id: str
) -> list[Document]:
    raw_doc_id = str(metadata.get("doc_id") or fallback_id)
    doc_id = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw_doc_id).strip("_").lower()
    section_counts: dict[str, int] = {}
    for chunk in chunks:
        section = (
            chunk.metadata.get("Header 2")
            or chunk.metadata.get("Header 1")
            or "general"
        )
        section = re.sub(r"[^a-zA-Z0-9]+", "_", section).strip("_").lower() or "general"
        section_counts[section] = section_counts.get(section, 0) + 1
        chunk_id = f"{doc_id}_{section}_{section_counts[section]:03d}"
        chunk.metadata["chunk_id"] = chunk_id
    return chunks


def generate_embeddings(chunks: list[Document]):
    texts = [chunk.page_content for chunk in chunks]
    model = get_embedding_model()
    return model.encode(
        texts,
        convert_to_numpy=True,
        show_progress_bar=False,
        normalize_embeddings=True
    )


def sanitize_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Convert metadata values into ChromaDB-compatible primitive values + RBAC booleans."""
    clean_metadata: dict[str, Any] = {}

    for key, value in metadata.items():
        if key == "allowed_roles":
            roles = (
                [str(r).strip().lower() for r in value]
                if isinstance(value, list)
                else [r.strip().lower() for r in str(value).split(",")]
            )
            clean_metadata["allowed_roles"] = ", ".join(roles)
            clean_metadata["role_developer"] = "developer" in roles
            clean_metadata["role_sre_admin"] = "sre_admin" in roles
        elif isinstance(value, (str, int, float, bool)):
            clean_metadata[key] = value
        elif isinstance(value, list):
            clean_metadata[key] = ", ".join(map(str, value))
        elif value is not None:
            clean_metadata[key] = str(value)

    clean_metadata.setdefault("role_developer", True)
    clean_metadata.setdefault("role_sre_admin", True)
    return clean_metadata


def store_in_chromadb(chunks: list[Document], embeddings) -> None:
    if not chunks:
        return

    client = chromadb.PersistentClient(path=str(DATA_DIR / "vector_store"))
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        configuration={
            "hnsw":{
                "space":"cosine",
                "ef_construction": 200
            }
        }
    )

    ids = [chunk.metadata["chunk_id"] for chunk in chunks]
    documents = [chunk.page_content for chunk in chunks]
    metadatas = [sanitize_metadata(chunk.metadata) for chunk in chunks]

    source_files = {
        meta["source_file"] for meta in metadatas if meta.get("source_file")
    }
    for source_file in source_files:
        collection.delete(where={"source_file": source_file})

    collection.upsert(
        ids=ids,
        documents=documents,
        metadatas=metadatas,
        embeddings=embeddings.tolist(),
    )

    print(f"Upserted {len(chunks)} chunks (total in '{COLLECTION_NAME}': {collection.count()})")

    # If retriever is already loaded in the same process (e.g., FastAPI /api/ingest),
    # clear its lru_cache so BM25 & collection reflect the updated chunks immediately.
    retriever_mod = sys.modules.get("app.rag.retriever")
    if retriever_mod is not None and hasattr(retriever_mod, "clear_retriever_cache"):
        retriever_mod.clear_retriever_cache()


def ingest_documents() -> None:
    print(f"Starting EngPilot document ingestion from {DATA_DIR}...")
    convert_all_pdfs(DATA_DIR)

    markdown_files = sorted(DATA_DIR.rglob("*.md"))
    print(f"Found {len(markdown_files)} Markdown files")

    for md_file in markdown_files:
        print(f"\nProcessing: {md_file.name}")
        metadata, content = extract_frontmatter(md_file)
        chunks = split_markdown_by_headers(content)
        chunks = merge_chunk_metadata(chunks, metadata)
        chunks = split_large_chunks(chunks)
        chunks = generate_chunk_ids(chunks, metadata, fallback_id=md_file.stem)
        embeddings = generate_embeddings(chunks)
        store_in_chromadb(chunks, embeddings)

    print("\nEngPilot document ingestion completed!")


if __name__ == "__main__":
    ingest_documents()