## Postmortem: Login 500 Internal Server Error Due to Duplicate FCM Device Tokens

Document ID: PM-2026-1030-LOGIN | Service: spring-boot | Severity: SEV-1 | Audience: developer, sre\_admin

Author: Backend Platform Team | Status: Resolved &amp; Verified in Production

## 1. Executive Summary

On October 30, 2026, end users attempting to sign into the FraudGuard Android mobile application via POST /api/v1/auth/login experienced intermittent HTTP 500 Internal Server Error responses ("An unexpected error occurred. Please try again later"), even when supplying completely valid email and password credentials.

Crucially, entering wrong credentials returned the expected 401 Unauthorized ("Invalid email or password"), whereas entering correct credentials for affected accounts triggered a server crash right after JWT generation.

## 2. Customer &amp; Business Impact

- Affected customers with existing multi-registered device records could not access active policies, file new claims, or inspect claim statuses from the mobile app.
- Initial authentication logs misleadingly showed User logged in: viveknarawade7264@gmail.com followed milliseconds later by an unhandled exception rollback in GlobalExceptionHandler.
- Because authenticateUser() was annotated with @Transactional, the exception rolled back the newly saved RefreshToken too.

## 3. Technical Root Cause Analysis

During early mobile testing and registration retries from the same physical handset, the identical 142character Firebase Cloud Messaging (FCM) device token was inserted three separate times into the Aiven MySQL user\_devices table for user\_id = 12 and tenant\_id = 1:

```
mysql> SELECT device_token_id, LEFT(token, 32), user_id, tenant_id FROM user_devices; +-----------------+----------------------------------+---------+-----------+ | device_token_id | LEFT(token, 32) | user_id | tenant_id | +-----------------+----------------------------------+---------+-----------+ | 1 | dNATANm2R0eMmyl-z21KMX:APA91bFl6 | 12 | 1 | | 2 | dNATANm2R0eMmyl-z21KMX:APA91bFl6 | 12 | 1 | | 3 | dNATANm2R0eMmyl-z21KMX:APA91bFl6 | 12 | 1 | +-----------------+----------------------------------+---------+-----------+
```

Why did MySQL allow duplicate rows? The JPA entity UserDevice.java defined @Column(name = "token", nullable = false, length = 512) without a unique composite constraint on (token, user\_id, tenant\_id).

During every subsequent login, AuthServiceImpl.authenticateUser() called userDeviceService.registerDevice(...), which executed:

```
UserDevice device = userDeviceRepo
```

```
.findByTokenAndUser_UserIdAndTenant_TenantId(token, user.getUserId(), tenant.getTenantId()) .orElseGet(UserDevice::new);
```

Because the Spring Data JPA repository method returned Optional&lt;UserDevice&gt;, Hibernate enforced single-row uniqueness at query execution time. Finding 3 matching rows caused Hibernate to throw:

```
org.springframework.dao.IncorrectResultSizeDataAccessException: Query did not return a unique result: 3 results were returned at com.insurancefraud.service.impl.UserDeviceServiceImpl.registerDevice(UserDeviceServiceImpl.java:29) at com.insurancefraud.auth.service.impl.AuthServiceImpl.authenticateUser(AuthServiceImpl.java:177) Caused by: org.hibernate.NonUniqueResultException: Query did not return a unique result: 3 results were returned
```

## 4. Debugging &amp; Isolation Timeline (IST)

- 23:07 IST: Mobile debug logs captured exact payload and &lt;-- 500 POST /api/v1/auth/ login.
- 23:12 IST: Replay with a synthetic short-token returned 200 OK, ruling out DB outage, JWT signing, or password encoder bugs.
- 23:14 IST: Binary bisection of the 142-char FCM token proved cuts up to 141 chars succeeded (200 OK), while the exact 142-char string failed (500).
- 23:17 IST: Direct MySQL inspection confirmed 3 duplicate records (`device\_token\_id` 1, 2, 3) for that exact token.
- 23:18 IST: Cleaned duplicate rows in production MySQL and added unique index.
- 23:20 IST: Updated repository queries, compiled with Maven, merged dev to main, and pushed to Render.
- 23:21 IST: Re-tested exact mobile login payload against live Render backend; received 200 OK in 1.8s.

## 5. Permanent Remediation &amp; Prevention

## 1. Database Cleanup &amp; Constraint Enforcement:

```
DELETE FROM user_devices WHERE device_token_id IN (2, 3); CREATE UNIQUE INDEX uq_user_device_token ON user_devices (token(255), user_id, tenant_id);
```

Using a 255-char prefix index satisfies MySQL InnoDB's 3072-byte index key limit on utf8mb4 VARCHAR(512) columns.

2. Repository Defensive Querying: Updated UserDeviceRepo.java and UserDeviceServiceImpl.java to use findFirstByTokenAndUser\_UserIdAndTenant\_TenantId(...) so JPA translates it to LIMIT 1 and never crashes if legacy duplicates exist.
3. Also Audited Sibling Method: Updated findByUser\_UserIdAndTenant\_TenantId to findFirstByUser\_UserIdAndTenant\_TenantId in UserDeviceRepo.java for multi-device users.

## 6. Verification Checklist for Future Engineers

- Always run SHOW INDEX FROM user\_devices; after schema migrations to confirm uq\_user\_device\_token exists (Non\_unique = 0).
- Never expose Optional&lt;Entity&gt; repository finders on non-unique columns; either add a database UNIQUE constraint or prefix the Spring Data method with findFirstBy... / findTopBy....
- Verify login using a real multi-login curl sequence (sending the exact same fcmToken twice back-to-back) before cutting a mobile APK release.