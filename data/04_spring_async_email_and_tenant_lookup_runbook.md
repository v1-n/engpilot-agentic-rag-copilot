---
doc_id: sb-auth-04
title: Spring Boot Async Email Executor & Multi-Tenant Lookup Runbook
service: spring-boot
doc_type: runbook
allowed_roles: ["developer", "sre_admin"]
last_updated: 2026-10-30
---

# Spring Boot Async Email Executor & Multi-Tenant Lookup Runbook

## Overview
Covers two production registration bugs encountered in `AuthServiceImpl` and `AsyncConfig`: missing async executor bean crashes and strict tenant code mismatches.

## Symptom 1: `NoSuchBeanDefinitionException: No bean named 'emailTaskExecutor'`
**Error Signature:**
```text
org.springframework.beans.factory.NoSuchBeanDefinitionException: No bean named 'emailTaskExecutor' available: No matching Executor bean found for qualifier 'emailTaskExecutor'
```
**Root Cause:**
`EmailServiceImpl.sendVerificationEmail()` is annotated with `@Async("emailTaskExecutor")`, but in `AsyncConfig.java` the `@Bean("emailTaskExecutor")` annotation was commented out, causing user registration (`/api/v1/auth/register`) to fail after saving the pending user.

**Resolution:**
1. Restore `@Bean("emailTaskExecutor")` in `com.insurancefraud.common.config.AsyncConfig`.
2. Configure `ThreadPoolTaskExecutor` with `corePoolSize=4`, `maxPoolSize=10`, and queue capacity so registration requests return immediately without blocking on Gmail SMTP latency.
3. Verify compilation with `mvn test-compile -DskipTests`.

## Symptom 2: `TenantNotFoundException: No tenant exists with code: tata-aig`
**Root Cause:**
Active tenant codes in MySQL `tenants` table are uppercase with underscores: `TATA_AIG`, `MAHI`, `MSIL`. Mobile users frequently type lowercase or hyphenated variants such as `tata-aig` or `tata_aig`.

**Resolution (`AuthServiceImpl.registerUser`):**
Normalize tenant lookup using fallback resolution:
1. Trim whitespace (`rawCode = requestDto.getTenantCode().trim()`).
2. Try exact match `tenantRepo.findByTenantCode(rawCode)`.
3. Fallback to `rawCode.toUpperCase()`.
4. Fallback to `rawCode.toUpperCase().replace("-", "_")`.
5. If none match, throw `TenantNotFoundException` listing valid codes (`TATA_AIG, MAHI, MSIL`).
