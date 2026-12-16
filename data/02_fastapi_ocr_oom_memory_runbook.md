---
doc_id: fastapi-oom-02
title: FastAPI AI Service OOM & OCR Memory Runbook
service: fastapi-ai
doc_type: runbook
allowed_roles: ["developer", "sre_admin"]
last_updated: 2026-10-30
---

# FastAPI AI Service OOM & OCR Memory Runbook

## Overview
Our Python 3.12 FastAPI AI Forensics Service (`fraudguard-ai-service`) runs on Render Free Tier containers capped at **512 MB RAM**. High-resolution smartphone photos processed by PyMuPDF + Tesseract OCR can cause sudden Out-Of-Memory (OOM) `SIGKILL` restarts if DPI scaling or download streaming is misconfigured.

## Symptom 1: Container Restarts Mid-OCR (`Instance restarted`)
**Log Signature:**
```text
WARNING | app.api.endpoints.documents | [Doc #13 | Page 1] No digital text found; invoking Tesseract OCR...
Warning: Parameter not found: merge_fragments_in_matrix
==> Instance srv-... restarted
```
**Root Cause:**
Calling `page.get_textpage_ocr(dpi=300, full=True)` on a portrait smartphone camera photo (`1080 x 1920` points / `1440 x 2560` pixels) forces PyMuPDF to rasterize a `4500 x 8000` RGB bitmap (~**108 MB** raw bitmap) before Tesseract allocates internal matrix buffers, pushing container RSS above 512 MB and triggering the Linux OOM killer.

**Resolution (Adaptive DPI Scaling):**
In `app/api/endpoints/documents.py`, compute an adaptive DPI capped to keep max pixel dimension around 1600px:
```python
max_dim = max(page.rect.width, page.rect.height) if max(page.rect.width, page.rect.height) > 0 else 800
ocr_dpi = max(72, min(int((1600.0 / max_dim) * 72), 150))
ocr_page = await asyncio.to_thread(
    page.get_textpage_ocr, language=OCR_LANGUAGES, dpi=ocr_dpi, full=True
)
```
* **Camera Photo (`1080x1920`):** Runs at `72 DPI` (~6 MB bitmap instead of 108 MB).
* **Standard A4 PDF (`595x842`):** Runs at ~`136 DPI`, preserving crisp OCR text within safe RAM limits.

## Symptom 2: Event Loop Blocking During OCR
**Problem:**
`page.get_textpage_ocr(...)` is CPU-bound C/C++ work. Running it directly inside an `async def` FastAPI handler freezes the Uvicorn event loop, causing `/health` checks to time out.

**Resolution:**
Always offload OCR execution to a worker thread using `asyncio.to_thread(...)`.

## Symptom 3: Memory Spike From Unbounded File Downloads
**Problem:**
Downloading remote evidence files with `res = await client.get(url)` buffers the entire body into RAM before checking `len(res.content)`. A malicious or oversized 500 MB file can OOM the service before rejection.

**Resolution (`app/utils/file_downloader.py`):**
1. Stream downloads in 64 KB chunks (`response.aiter_bytes(chunk_size=65_536)`).
2. Enforce `MAX_DOWNLOAD_SIZE_BYTES = 25 * 1024 * 1024` (25 MB) incrementally during streaming and abort immediately if exceeded.
3. Enforce HTTPS-only scheme, host allowlist (`res.cloudinary.com`, `cloudinary.com`), and `follow_redirects=False` to block SSRF via open redirects.
