---
doc_id: sb-mysql-01
title: Spring Boot, Hibernate & Aiven MySQL Runbook
service: spring-boot
doc_type: runbook
allowed_roles: ["developer", "sre_admin"]
last_updated: 2026-10-30
---

# Spring Boot, Hibernate & Aiven MySQL Runbook

## Overview
This runbook covers database connectivity, HikariCP connection pool exhaustion, and Hibernate dialect failures observed in our Spring Boot backend (`fraudguard-backend`) running on Java 21 with Aiven Cloud MySQL 8.4.

## Symptom 1: UnknownHostException for MySQL Host
**Error Signature:**
```text
java.net.UnknownHostException: mysql-6f7d9b4-fraudguard-db.b.aivencloud.com: Name or service not known
```
**Root Cause:**
1. The managed Aiven MySQL instance was powered off, suspended after trial expiry, or DNS hostname changed.
2. Quotes were accidentally included around `DB_URL` in Render environment variables (e.g., `DB_URL="jdbc:mysql://..."` instead of raw string).

**Resolution Steps:**
1. Open the Aiven Cloud Console and verify the MySQL service status is `RUNNING`.
2. Copy the fresh Service URI host and port (default Aiven port e.g. `13347`).
3. Verify `DB_URL` in Render Environment Variables has **no surrounding quotes** and follows:
   ```text
   jdbc:mysql://<host>:<port>/defaultdb?useSSL=true&serverTimezone=UTC&allowPublicKeyRetrieval=true
   ```
4. Test TCP/MySQL connectivity from an authorized shell:
   ```bash
   mysql -h <host> -P <port> -u avnadmin -p defaultdb -e "SELECT 1;"
   ```

## Symptom 2: Hibernate Unable to Determine Dialect Without JDBC Metadata
**Error Signature:**
```text
org.hibernate.service.spi.ServiceException: Unable to create requested service [org.hibernate.engine.jdbc.env.spi.JdbcEnvironment] due to: Unable to determine Dialect without JDBC metadata (please set 'jakarta.persistence.jdbc.url' for common cases or 'hibernate.dialect' when a custom Dialect implementation must be provided)
```
**Root Cause:**
When `DB_URL` is unreachable during container boot, Hibernate cannot inspect JDBC metadata and falls back to failing startup because no explicit SQL dialect is configured.

**Permanent Fix:**
Ensure `application.properties` explicitly declares the MySQL dialect:
```properties
spring.jpa.database-platform=org.hibernate.dialect.MySQLDialect
spring.jpa.properties.hibernate.dialect=org.hibernate.dialect.MySQLDialect
spring.jpa.open-in-view=false
```
Note: Once database connectivity is restored, Hibernate logs `HHH90000025: MySQLDialect does not need to be specified explicitly`, which is a harmless deprecation warning and safe to ignore.

## Symptom 3: HikariPool-1 Connection Timeout / Pool Exhaustion
**Error Signature:**
```text
HikariPool-1 - Connection is not available, request timed out after 30000ms.
```
**Triage & Resolution:**
1. Check if `spring.jpa.open-in-view=false` is set so HTTP threads do not hold DB connections while waiting on external APIs (such as Cloudinary or AI microservice calls).
2. Inspect active long-running queries in MySQL:
   ```sql
   SHOW FULL PROCESSLIST;
   ```
3. Never call external HTTP services (`AiAnalysisClient`, `Cloudinary`) inside a `@Transactional` method; commit the DB write first and offload external I/O to async RabbitMQ consumers.
