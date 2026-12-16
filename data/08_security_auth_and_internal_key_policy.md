## Enterprise Security Policy: JWT Lifecycle, Internal Service Auth &amp; SSRF Controls (SRE Restricted)

Document ID: SEC-POL-08 | Service: security | Access Role: sre\_admin ONLY

Compliance Standard: Internal Platform Security Baseline | Last Reviewed: October 2026

## 1. Purpose &amp; Scope

This security standard governs authentication, multi-tenant authorization, service-to-service trust boundaries, secret management, and external media download protections across FraudGuard's Spring Boot backend and FastAPI AI microservice.

## 2. End-User JWT Dual-Token Authentication

Authentication is stateless on every API request via Spring Security and JwtFilter, backed by persistent refresh token tracking:

- Access Tokens: Short-lived HMAC-SHA256 signed JWTs carrying sub (userId), role (USER, INVESTIGATOR, ADMIN), and tenantId.
- Refresh Tokens: Persisted in MySQL refresh\_tokens table with expiration timestamps, enabling server-side invalidation on POST /api/v1/auth/logout.
- Pre-Authentication Guards in AuthServiceImpl:
- Deleted accounts (user.isDeleted() == true) raise AccountDeletedException.
- Unverified accounts (user.getEmailVerifiedAt() == null) raise EmailNotVerifiedException after credential verification.
- Multi-Tenant Isolation: All repository queries filter strictly by tenant\_id derived from the authenticated principal-never trusting client-supplied tenant IDs in request bodies.

## 3. Service-to-Service Internal Auth (`X-Internal-Key`)

The FastAPI endpoint POST /api/v1/analyze-claim exposes compute-heavy OCR and fraud-scoring pipelines and must NEVER be callable by arbitrary public internet clients.

Implemented in fraudguard-ai-service/app/utils/auth.py via FastAPI dependency verify\_internal\_key:

```
async def verify_internal_key(key: str = Security(_api_key_header)): auth_disabled = os.environ.get("AUTH_DISABLED", "").strip().lower() in ("true", "1", "yes") if auth_disabled: return expected = os.environ.get("AI_INTERNAL_KEY") if not expected: raise HTTPException(status_code=503, detail="AI_INTERNAL_KEY is not configured.") if not key or not hmac.compare_digest(key, expected): raise HTTPException(status_code=401, detail="Invalid or missing X-Internal-Key")
```

- Fail-Closed Design: If AI\_INTERNAL\_KEY is missing in production, the endpoint refuses all requests with 503 Service Unavailable rather than silently disabling authentication.
- Constant-Time Comparison: Uses hmac.compare\_digest instead of == to prevent timing

side-channel leaks.

- Local Development Override: Only set AUTH\_DISABLED=true on local developer laptops; never deploy with AUTH\_DISABLED=true on Render.

## 4. SSRF &amp; Untrusted Media Download Guardrails

Because the AI microservice fetches evidence URLs supplied inside JSON payloads, app/utils/ file\_downloader.py enforces strict SSRF prevention before opening any socket:

1. HTTPS-Only Scheme: Rejects http://, file://, ftp://, and metadata URLs (http://169.254.169.254/...).
2. Strict Host Allowlist: Only permits res.cloudinary.com and cloudinary.com.
3. Redirects Disabled: Uses follow\_redirects=False in httpx so an attacker cannot bypass the allowlist via HTTP 302 open redirects.
4. Streaming Byte Cap: Reads 64 KB chunks and aborts immediately if downloaded bytes exceed 25 MB (MAX\_DOWNLOAD\_SIZE\_BYTES).

## 5. Secret Management &amp; Rotation SOP (`sre\_admin` Only)

- Never Commit Credentials: Firebase Admin SDK JSONs (*firebase-adminsdk*.json), .env files, and keystore files are banned from Git history. Load Firebase credentials in Render using FIREBASE\_CREDENTIALS\_JSON environment variable.
- Rotation Steps for AI\_INTERNAL\_KEY: Generate a 32-byte random hex token -&gt; update AI\_INTERNAL\_KEY on FastAPI Render service -&gt; update AI\_FRAUD\_SERVICE\_INTERNAL\_KEY on Spring Boot Render service -&gt; trigger coordinated restart -&gt; verify 401 without key and 200 with new key.