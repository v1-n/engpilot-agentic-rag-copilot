---
doc_id: eng-sop-05
title: Engineering Onboarding, Git Workflow & Incident Response SOP
service: engineering-ops
doc_type: handbook
allowed_roles: ["developer", "sre_admin"]
last_updated: 2026-10-31
---

# Engineering Onboarding, Git Workflow & Incident Response SOP

## 1. Git Branching & Release Workflow
* **`dev` branch:** Primary integration branch for all feature work and bug fixes.
* **`main` branch:** Protected production branch tracked by Render auto-deploy.
* **Standard Promotion Flow:**
  1. Develop and run unit/compile tests on `dev` (`mvn test-compile`, `unittest`, `flutter analyze`).
  2. Commit changes cleanly with conventional prefixes (`fix(...)`, `feat(...)`, `ci(...)`).
  3. Push `dev`, switch to `main`, fast-forward merge `dev` into `main`, and push `origin main`.
* **Secrets Hygiene:** Never commit `.env` files, `*firebase-adminsdk*.json`, API secrets, or database passwords. Use environment variables (`FIREBASE_CREDENTIALS_JSON`, `AI_INTERNAL_KEY`, `JWT_SECRET`).

## 2. Incident Severity Matrix & Escalation SLAs

| Severity | Definition | Initial Response SLA | Escalation Path |
| :--- | :--- | :--- | :--- |
| **SEV-1 (Critical)** | Complete service outage, login 500s affecting all users, or data corruption | **15 minutes** | Primary On-Call -> Backend Lead -> Rollback `main` commit |
| **SEV-2 (High)** | AI claim analysis degraded, DLQ backlog growing, or single-tenant failure | **1 hour** | Primary On-Call -> Service Owner -> Inspect Render & CloudAMQP logs |
| **SEV-3 (Medium)** | Non-blocking UI glitches, elevated latency during cold starts, single-doc OCR warning | **Next business day** | File GitHub issue on `dev` with reproduction steps |

## 3. Standard First-5-Minutes Triage Checklist
1. Check `/api/v1/health` (Spring Boot) and `/health` (FastAPI AI Service) to confirm container liveness.
2. Check Render deployment logs for recent restarts (`Instance restarted`, OOM, or `HikariPool` errors).
3. Check CloudAMQP queue depth (`fraudguard.claim.analysis` and `fraudguard.claim.analysis.dlx`).
4. Never test fixes directly against production user data without verifying locally or backing up affected records.
