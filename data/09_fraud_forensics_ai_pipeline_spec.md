## AI Fraud Forensics Microservice Specification (`POST /api/v1/ analyze-claim`)

Document ID: SPEC-AI-09 | Service: fastapi-ai | Audience: developer, sre\_admin

Runtime: Python 3.12 / FastAPI / PyMuPDF / Tesseract OCR / ImageHash / ExifRead

## 1. Pipeline Overview

The AI microservice receives a claim's ground-truth facts (policy vehicle number, IDV amount, incident date, incident city/GPS), accident photo URLs (with historical pHashes), and supporting document URLs (FIR, garage invoice, RC book). It returns a deterministic 0-100 risk score, recommendation tier, and explainable evidence flags.

## 2. Photo Forensics Engine (`app/api/endpoints/photos.py`)

- Perceptual Hashing (pHash Duplicate Detection):
- Computes a 64-bit DCT perceptual hash (`imagehash.phash`) for each downloaded accident photo.
- Compares Hamming distance against all valid 16-hex-char historical hashes (`existing\_hashes`). Invalid malformed hashes are safely skipped.
- If Hamming distance &lt;= 5 bits, raises DUPLICATE\_PHOTO\_HASH (catches exact copies, resized, re-compressed, or slightly cropped recycled photos).

## · EXIF Metadata &amp; Editing Software Forensics:

- Inspects EXIF software tags for editing tools (Photoshop, GIMP, Canva, Snapseed).
- If a photo contains zero EXIF metadata, raises NO\_EXIF\_DATA and marks photo status UNVERIFIABLE unless a HIGH flag promotes it to SUSPICIOUS.
- Haversine GPS Proximity Check:
- Extracts EXIF GPSLatitude and GPSLongitude and computes great-circle Haversine distance against claimed incident coordinates.
- Threshold: GPS\_PROXIMITY\_KM = 50.0 km. Example: a Pune claim paired with a photo taken in Mumbai (~120 km away) triggers PHOTO\_GPS\_MISMATCH.
- Fault Isolation in analyze.py: Each inspect\_photo() call is wrapped in try/except. A single broken/404 Cloudinary image generates a MEDIUM PHOTO\_DOWNLOAD\_FAILED flag instead of failing the entire claim analysis.

## 3. Document OCR &amp; Rule Engine (`documents.py`, `analyze.py`)

- Hybrid Text Extraction: Attempts digital PDF text extraction first (`page.get\_text()`). If empty (scanned PDF or smartphone photo), invokes Tesseract OCR via `asyncio.to\_thread` using adaptive DPI (`72-150 DPI`).
- 4-State Vehicle Registration Matcher: Normalizes OCR lookalike characters (`O &lt;-&gt; 0`, `I &lt;- &gt; 1`, `Z &lt;-&gt; 2`) and classifies license plate evidence into:
- MATCH: Exact normalized match with policy vehicle number.
- NEAR: High fuzzy similarity (e.g., 90% match like MH12AR1234 vs MH12AB1234).
- MISMATCH: Conflicting plate detected (e.g., policy is KA53C1095 but FIR states DL01AB9999).
- NOT\_FOUND: Expected plate absent from document.
- IST Timezone-Aware Incident Date Sanity Checks: Uses ZoneInfo("Asia/Kolkata") instead of UTC `date.today()` so late-night Indian claims near midnight never falsely trigger INCIDENT\_DATE\_IN\_FUTURE. Delays &gt; 365 days raise INCIDENT\_DATE\_SEVERELY\_DELAYED.
- IDV Validation: Claims exceeding the policy's Insured Declared Value trigger CLAIM\_EXCEEDS\_IDV.

## 4. Composite Risk Scoring &amp; Recommendations

Evaluated by calculate\_claim\_risk\_score (aligned with Recommendation enum):

| Recommendation            | Condition                                       | Downstream Action               |
|---------------------------|-------------------------------------------------|---------------------------------|
| FAST_TRACK                | risk_score < 25 AND 0 MEDIUM/HIGH flags         | Eligible for expedited approval |
| REVIEW                    | risk_score >= 25 OR any MEDIUM flag             | Routed to human claims assessor |
| INVESTIGATE risk_score >= | 60 OR any Escalated to Fraud Investigator queue | HIGH flag                       |