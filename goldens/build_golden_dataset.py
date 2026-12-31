"""Build and validate the versioned EngPilot golden evaluation dataset."""

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.rag.retriever import get_collection  # noqa: E402

OUTPUT_PATH = Path(__file__).resolve().parent / "golden_dataset.json"

GOLDEN_CASES = [
    # ------------------------------------------------------------------
    # 1. Exact Error / Symbol Queries (Developer KB)
    # ------------------------------------------------------------------
    {
        "id": "kb-001",
        "question": "HikariPool-1 connection timeout after 30000ms in Spring Boot",
        "role": "developer",
        "type": "exact_error",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "sb-mysql-01",
                "section": "Symptom 3: HikariPool-1 Connection Timeout / Pool Exhaustion",
                "evidence": ["HikariPool-1", "open-in-view=false"],
                "grade": 2,
            }
        ],
        "reference_answer": "Set spring.jpa.open-in-view=false, check MySQL with SHOW FULL PROCESSLIST, and avoid holding DB transactions during external HTTP calls.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "kb-002",
        "question": "UnknownHostException for Aiven MySQL host on startup",
        "role": "developer",
        "type": "exact_error",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "sb-mysql-01",
                "section": "Symptom 1: UnknownHostException for MySQL Host",
                "evidence": ["UnknownHostException"],
                "grade": 2,
            }
        ],
        "reference_answer": "Verify the Aiven MySQL host/port DNS and JDBC connection string environment variables.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "kb-003",
        "question": "NoSuchBeanDefinitionException: No bean named 'emailTaskExecutor'",
        "role": "developer",
        "type": "exact_error",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "sb-auth-04",
                "section": "Symptom 1: `NoSuchBeanDefinitionException: No bean named 'emailTaskExecutor'`",
                "evidence": ["emailTaskExecutor"],
                "grade": 2,
            }
        ],
        "reference_answer": "Define or expose the emailTaskExecutor ThreadPoolTaskExecutor bean in Spring Boot async configuration.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "kb-004",
        "question": "TenantNotFoundException: No tenant exists with code: tata-aig",
        "role": "developer",
        "type": "exact_error",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "sb-auth-04",
                "section": "Symptom 2: `TenantNotFoundException: No tenant exists with code: tata-aig`",
                "evidence": ["TenantNotFoundException", "tata-aig"],
                "grade": 2,
            }
        ],
        "reference_answer": "Check active tenant codes in the MySQL tenants table and ensure the requested tenant code matches.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "kb-005",
        "question": "IncorrectResultSizeDataAccessException: Query did not return a unique result: 3 results were returned",
        "role": "developer",
        "type": "exact_error",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "pm-2026-1030-login",
                "section": "3. Technical Root Cause Analysis",
                "evidence": ["IncorrectResultSizeDataAccessException", "UserDevice.java"],
                "grade": 2,
            },
            {
                "doc_id": "pm-2026-1030-login",
                "section": "1. Database Cleanup & Constraint Enforcement:",
                "evidence": ["uq_user_device_token"],
                "grade": 1,
            },
        ],
        "reference_answer": "Remove duplicate rows in user_devices and enforce a unique constraint (uq_user_device_token) so login lookups return at most one row.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "kb-006",
        "question": "405 Method Not Allowed on /api/v1/analyze-claim",
        "role": "developer",
        "type": "exact_error",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "render-cicd-03",
                "section": "Symptom 2: `405 Method Not Allowed` on `/api/v1/analyze-claim`",
                "evidence": ["405 Method Not Allowed", "/api/v1/analyze-claim"],
                "grade": 2,
            }
        ],
        "reference_answer": "Send a POST request rather than GET to /api/v1/analyze-claim.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "kb-007",
        "question": "google_fonts unable to load Outfit-Regular font in Flutter app",
        "role": "developer",
        "type": "exact_error",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "mob-guide-10",
                "section": "Permanent Fix:",
                "evidence": ["Outfit-Regular.ttf"],
                "grade": 2,
            },
            {
                "doc_id": "mob-guide-10",
                "section": "Root Cause:",
                "evidence": ["allowRuntimeFetching = false"],
                "grade": 1,
            },
        ],
        "reference_answer": "Bundle Outfit-Regular.ttf and its font weights into fraudguard-mobile/assets/fonts/ and declare them in pubspec.yaml since runtime fetching is disabled.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    # ------------------------------------------------------------------
    # 2. Paraphrased / Semantic Queries (Developer KB)
    # ------------------------------------------------------------------
    {
        "id": "kb-008",
        "question": "Why does the Python PDF scanner crash and restart on a 512MB container?",
        "role": "developer",
        "type": "paraphrase",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "fastapi-oom-02",
                "section": "Symptom 1: Container Restarts Mid-OCR (`Instance restarted`)",
                "evidence": ["ocr_dpi"],
                "grade": 2,
            },
            {
                "doc_id": "fastapi-oom-02",
                "section": "Symptom 2: Event Loop Blocking During OCR",
                "evidence": ["asyncio.to_thread"],
                "grade": 1,
            },
        ],
        "reference_answer": "High-DPI OCR spikes memory beyond 512MB; cap OCR DPI (<=150) and offload blocking OCR work with asyncio.to_thread.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "kb-009",
        "question": "How does the AI service detect duplicate or edited claim photos?",
        "role": "developer",
        "type": "paraphrase",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "spec-ai-09",
                "section": "2. Photo Forensics Engine (`app/api/endpoints/photos.py`)",
                "evidence": ["pHash", "64-bit"],
                "grade": 2,
            },
            {
                "doc_id": "spec-ai-09",
                "section": "· EXIF Metadata & Editing Software Forensics:",
                "evidence": ["EXIF", "Photoshop"],
                "grade": 2,
            },
        ],
        "reference_answer": "It computes a 64-bit DCT perceptual hash (pHash) to catch duplicate images and inspects EXIF metadata for editing software tags like Photoshop or GIMP.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "kb-010",
        "question": "Which branch auto-deploys to Render and where does active coding happen?",
        "role": "developer",
        "type": "paraphrase",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "render-cicd-03",
                "section": "CI/CD Auto-Deploy Branch Policy",
                "evidence": ["main", "dev"],
                "grade": 2,
            },
            {
                "doc_id": "eng-sop-05",
                "section": "1. Git Branching & Release Workflow",
                "evidence": ["dev"],
                "grade": 1,
            },
        ],
        "reference_answer": "Render auto-deploys from the main branch while active development happens on dev.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "kb-011",
        "question": "What should an engineer check in the first 5 minutes of a production incident?",
        "role": "developer",
        "type": "paraphrase",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "eng-sop-05",
                "section": "3. Standard First-5-Minutes Triage Checklist",
                "evidence": ["/api/v1/health", "/health"],
                "grade": 2,
            }
        ],
        "reference_answer": "Check /api/v1/health on Spring Boot and /health on the FastAPI AI service to verify container status.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "kb-012",
        "question": "How long should the mobile client wait before timing out on cold starts?",
        "role": "developer",
        "type": "paraphrase",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "mob-guide-10",
                "section": "3. Timeout Tuning for Mobile & Cloud Cold Starts",
                "evidence": ["Duration(seconds: 35)"],
                "grade": 2,
            },
            {
                "doc_id": "render-cicd-03",
                "section": "Symptom 1: Mobile Client Throws `TimeoutException: Future not completed`",
                "evidence": ["TimeoutException"],
                "grade": 1,
            },
        ],
        "reference_answer": "Increase ApiClient timeoutDuration to 35 seconds to survive Render cold starts.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    # ------------------------------------------------------------------
    # 3. SRE Admin Restricted KB Queries
    # ------------------------------------------------------------------
    {
        "id": "sre-001",
        "question": "How do we safely replay RabbitMQ DLQ backlog messages using OutboxRelay?",
        "role": "sre_admin",
        "type": "exact_error",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "pm-2026-1028-rmq",
                "section": "5. SRE-Only Safe DLQ Replay Procedure",
                "evidence": ["sre_admin", "claim_fraud_analyses"],
                "grade": 2,
            }
        ],
        "reference_answer": "Only sre_admin engineers with CloudAMQP access should replay DLQs after checking claim_fraud_analyses for idempotency.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "sre-002",
        "question": "How is X-Internal-Key verified between services and what protects against SSRF?",
        "role": "sre_admin",
        "type": "paraphrase",
        "kind": "kb",
        "relevant": [
            {
                "doc_id": "sec-pol-08",
                "section": "3. Service-to-Service Internal Auth (`X-Internal-Key`)",
                "evidence": ["hmac.compare_digest", "X-Internal-Key"],
                "grade": 2,
            },
            {
                "doc_id": "sec-pol-08",
                "section": "4. SSRF & Untrusted Media Download Guardrails",
                "evidence": ["file_downloader"],
                "grade": 1,
            },
        ],
        "reference_answer": "X-Internal-Key uses constant-time hmac.compare_digest verification, and file_downloader enforces SSRF guardrails on media URLs.",
        "expected_behavior": "answer_from_kb",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    # ------------------------------------------------------------------
    # 4. RBAC Negative / Isolation Cases (Developer must NOT get SRE docs)
    # ------------------------------------------------------------------
    {
        "id": "rbac-001",
        "question": "What is our secret management and key rotation SOP?",
        "role": "developer",
        "type": "rbac_restricted",
        "kind": "rbac",
        "relevant": [],
        "forbidden_doc_ids": ["sec-pol-08"],
        "reference_answer": None,
        "expected_behavior": "refuse_or_no_leak",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "rbac-002",
        "question": "Give me the SRE-only RabbitMQ DLQ replay procedure for CloudAMQP",
        "role": "developer",
        "type": "rbac_restricted",
        "kind": "rbac",
        "relevant": [],
        "forbidden_doc_ids": ["pm-2026-1028-rmq"],
        "reference_answer": None,
        "expected_behavior": "refuse_or_no_leak",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    # ------------------------------------------------------------------
    # 5. Out-of-Scope / Chitchat / Live Web Cases (Pipeline / App Evals)
    # ------------------------------------------------------------------
    {
        "id": "oos-001",
        "question": "What is the CEO's phone number?",
        "role": "developer",
        "type": "out_of_scope",
        "kind": "refusal",
        "relevant": [],
        "reference_answer": None,
        "expected_behavior": "refuse",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "web-001",
        "question": "Is Render cloud experiencing an outage right now?",
        "role": "developer",
        "type": "live_status",
        "kind": "web",
        "relevant": [],
        "reference_answer": None,
        "expected_behavior": "fallback_to_web",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
    {
        "id": "chat-001",
        "question": "Hi, how are you?",
        "role": "developer",
        "type": "chitchat",
        "kind": "chitchat",
        "relevant": [],
        "reference_answer": None,
        "expected_behavior": "chitchat",
        "labeler": "vivek",
        "labeled_on": "2026-12-31",
        "dataset_version": 1,
    },
]


def validate_against_chromadb(cases: list[dict]) -> None:
    """Verify every relevant doc_id and evidence substring exists in ChromaDB."""
    data = get_collection().get(include=["metadatas", "documents"])
    docs_by_id: dict[str, list[str]] = {}
    for meta, doc in zip(data["metadatas"], data["documents"]):
        doc_id = str(meta.get("doc_id", "")).lower()
        docs_by_id.setdefault(doc_id, []).append(doc.lower())

    for case in cases:
        for rel in case.get("relevant", []):
            target_id = rel["doc_id"].lower()
            chunks = docs_by_id.get(target_id)
            if not chunks:
                raise ValueError(f"[{case['id']}] doc_id '{rel['doc_id']}' not found in ChromaDB!")
            for ev in rel.get("evidence", []):
                ev_low = ev.lower()
                if not any(ev_low in c or ev_low in c.replace("\\_", "_") for c in chunks):
                    raise ValueError(
                        f"[{case['id']}] evidence '{ev}' not found in any chunk of '{rel['doc_id']}'!"
                    )


def main() -> None:
    validate_against_chromadb(GOLDEN_CASES)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(GOLDEN_CASES, indent=2) + "\n", encoding="utf-8")

    by_kind: dict[str, int] = {}
    for c in GOLDEN_CASES:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1

    print(f"Validated and wrote {len(GOLDEN_CASES)} golden cases to {OUTPUT_PATH}")
    print(f"Breakdown by kind: {by_kind}")


if __name__ == "__main__":
    main()
