---
doc_id: render-cicd-03
title: Render Deployment, Cold-Start Timeouts & CI/CD Runbook
service: platform-cicd
doc_type: runbook
allowed_roles: ["developer", "sre_admin"]
last_updated: 2026-10-31
---

# Render Deployment, Cold-Start Timeouts & CI/CD Runbook

## Overview
Both the Spring Boot Core Backend (`https://fraudguard-backend-g3e4.onrender.com`) and the FastAPI AI Microservice (`https://fraudguard-ai-service.onrender.com`) are deployed as Docker services on Render. This runbook addresses cold-start delays, HTTP 405 browser confusion, and keep-alive automation.

## Symptom 1: Mobile Client Throws `TimeoutException: Future not completed`
**Log Signature:**
```text
[AuthProvider] Login failed. Error: TimeoutException after 0:00:12.000000: Future not completed
```
**Root Cause:**
1. Render free-tier containers spin down after **15 minutes of inactivity**.
2. Cold start (container boot + JVM/Spring Boot startup + HikariPool init) takes **15–25 seconds** (full deploy can take ~180s).
3. Flutter's `ApiClient` previously had `timeoutDuration = Duration(seconds: 12)`, aborting valid requests before the backend finished waking up.

**Resolution:**
1. Set `ApiClient.timeoutDuration = Duration(seconds: 35)` for standard API requests and `uploadTimeoutDuration = Duration(seconds: 90)` for multipart evidence uploads.
2. Enable the GitHub Actions keep-alive workflow (`.github/workflows/keep_alive.yml`) running every 10 minutes (`*/10 * * * *`) to curl both `/api/v1/health` and `/health` with `-m 60`.

## Symptom 2: `405 Method Not Allowed` on `/api/v1/analyze-claim`
**Log Signature:**
```text
INFO: 10.28.147.15:0 - "GET /api/v1/analyze-claim HTTP/1.1" 405 Method Not Allowed
```
**Explanation (Not a Bug):**
`/api/v1/analyze-claim` is a `POST`-only endpoint accepting JSON payloads from Spring Boot (`AiAnalysisClient`). Opening the URL in a browser sends a `GET` or `HEAD` request, which FastAPI correctly rejects with `405`.

**How to Verify AI Service Health Properly:**
* Browser / Uptime Monitor: `GET https://fraudguard-ai-service.onrender.com/health` (returns `{"status":"ok"}`).
* Interactive Docs: `GET https://fraudguard-ai-service.onrender.com/docs`.
* Endpoint Smoke Test: `POST /api/v1/analyze-claim` with header `X-Internal-Key`.

## CI/CD Auto-Deploy Branch Policy
* Render services track the **`main`** branch.
* Active development happens on **`dev`**.
* Changes committed to `dev` do **not** deploy until merged into `main` and pushed to `origin main`.
