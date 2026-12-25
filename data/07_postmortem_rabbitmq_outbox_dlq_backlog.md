## Postmortem &amp; Recovery Guide: RabbitMQ Outbox Lag &amp; DLQ Backlog (SRE Restricted)

```
Document ID: PM-2026-1028-RMQ | Service: rabbitmq | Access Role: sre_admin ONLY Broker Provider: CloudAMQP (Little Lemur / AMQP 0-9-1) | Owner: Platform SRE
```

## 1. Messaging Architecture Overview

FraudGuard decouples claim submission from slow AI computer-vision/OCR inspection and Firebase push notifications using RabbitMQ and the Transactional Outbox Pattern. This guarantees that a MySQL claim commit never succeeds while its RabbitMQ event is silently lost (solving the classic dual-write problem).

- Topic Exchange: fraudguard.events
- Claim Analysis Queue: fraudguard.claim.analysis (bound to routing key claim.submitted)
- Dead Letter Exchange / Queue (DLQ): fraudguard.claim.analysis.dlx
- Push Notification Queue: fraudguard.notify.push (bound to routing key notify.push)

## 2. How OutboxRelay Works

1. When a customer submits a claim, ClaimService writes both the claims row and an outbox\_events row (status PENDING) inside the same MySQL ACID transaction.
2. A scheduled poller (OutboxRelay) reads PENDING events and publishes them to fraudguard.events.
3. Broker delivery uses Correlated Publisher Confirms (`spring.rabbitmq.publisher-confirm-type=correlated`, `publisher-returns=true`, `template.mandatory=true`). An event is only marked PUBLISHED after CloudAMQP sends a positive ACK.

## 3. Incident Pattern: Consumer Retry Storms &amp; DLQ Spikes

When the downstream FastAPI AI microservice experiences an OOM restart, cold-start delay, or Cloudinary network timeout, ClaimAnalysisConsumer throws an exception. Spring AMQP applies the configured exponential backoff policy in application.properties:

```
spring.rabbitmq.listener.simple.retry.enabled=true spring.rabbitmq.listener.simple.retry.max-attempts=3 spring.rabbitmq.listener.simple.retry.initial-interval=5s spring.rabbitmq.listener.simple.retry.multiplier=3 spring.rabbitmq.listener.simple.default-requeue-rejected=false
```

Retry Timeline per Message: Attempt 1 (immediate) -&gt; wait 5s -&gt; Attempt 2 -&gt; wait 15s -&gt; Attempt 3 -&gt; fail &amp; reject without requeue -&gt; routed automatically to Dead Letter Queue

fraudguard.claim.analysis.dlx (total ~20s-65s depending on HTTP read timeout).

Setting default-requeue-rejected=false is critical: without it, a poison message (e.g., corrupted PDF) would loop endlessly at 100% CPU.

## 4. Stuck-Run Sweeper Behavior

If an AI container crashes mid-request or a broker disconnect drops a message before DLQ transition, claims can remain stuck in PENDING\_ANALYSIS status. A background Stuck-Run Sweeper periodically queries MySQL for claims stuck beyond the threshold and re-queues or marks them for manual review.

## 5. SRE-Only Safe DLQ Replay Procedure

Access Restriction: Only sre\_admin engineers with CloudAMQP dashboard credentials may execute DLQ replays.

1. Verify Downstream Health First: Confirm both `https://ai-service.example.onrender.com/health` and `https://backend.example.onrender.com/api/v1/health` return HTTP 200 OK.
2. Inspect Poison Payloads: In CloudAMQP Management UI -&gt; Queues -&gt; fraudguard.claim.analysis.dlx, use Get Messages (Ack Mode: Nack message requeue true) to inspect headers (`x-death`) and identify why the message failed (e.g., OOM on oversized image vs transient 502).
3. Check Idempotency: Query MySQL claim\_fraud\_analyses for the `claim\_id` to verify the analysis wasn't already persisted prior to timeout.
4. Controlled Shovel Replay: Configure a CloudAMQP Shovel from source queue fraudguard.claim.analysis.dlx to destination exchange fraudguard.events with routing key claim.submitted. Monitor AI service RAM usage closely while draining so concurrent OCR jobs do not exceed 512 MB.
5. Verify Notifications: Confirm fraudguard.notify.push drains cleanly and PushNotificationConsumer saves in-app alerts + dispatches FCM push banners.

## 6. Connection Troubleshooting Notes

- CloudAMQP Little Lemur listens on port 5672 (plain AMQP) and 5671 (TLS / amqps://).
- Always ensure RABBITMQ\_VIRTUAL\_HOST matches the username (e.g., `your_rmq_user`) on shared CloudAMQP instances; using default `/` results in `ACCESS_REFUSED - Login was refused`.