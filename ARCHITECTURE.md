# Tomato Live architecture

[Run the demo and trace the code](docs/DEMO.md) · [HTTP examples](docs/WALKTHROUGH.md) · [Capacity and failure modes](docs/HLD.md) · [Schema and locking](docs/LLD.md)

![FastAPI routes HTTP requests to six modules. A separate worker dispatches ready orders.](docs/tomato-gateway-v2.svg)

The diagram shows the full local stack. One FastAPI application handles HTTP requests. Its feature modules share a database and run in the same process. Background processes handle publishing, scheduling and dispatch. The [Render demo](docs/DEPLOY.md) runs the API and a separate [outbox worker](app/outbox_worker.py) in one container. PostgreSQL holds the durable queue, and Render Key Value handles rider positions, rate limits and tracking notifications. Grafana and Prometheus run locally.

## Follow one order

```mermaid
sequenceDiagram
    participant C as Customer
    participant A as FastAPI
    participant P as PostgreSQL
    participant K as Restaurant
    participant W as Publisher / broker / worker
    participant G as Redis
    participant R as Rider
    C->>A: Place order with Idempotency-Key
    A->>P: Insert PLACED and history
    A-->>C: Order ID
    C->>A: Confirm mock payment
    A->>P: Verify signed event and mark PAID
    K->>A: ACCEPTED then READY
    A->>P: Commit READY and outbox event together
    A-->>K: Return without waiting for a rider
    R->>A: GPS heartbeat
    A->>G: Update position, expiry and subscribers
    P-->>W: Publisher reads due outbox rows
    W->>G: Search by distance and check heartbeat
    W->>P: Lock order and reserve one rider slot
    R->>A: Poll offers and accept
    A->>P: Check deadline and assign atomically
    R->>A: PICKED_UP and GPS updates
    A-->>C: SSE snapshots with position and ETA
    R->>A: DELIVERED
    A->>P: Complete offer and release capacity
    A-->>C: Final snapshot, ETA zero
```

## What the database guarantees

**Creation.** [place](app/orders.py) uses a customer-scoped idempotency key and a request fingerprint. Retrying the same payload and key returns the original order. A different payload under that key gives 409. The header is optional in this implementation. Clients must supply and reuse it for retry protection.

**Payment.** [verify and process](app/payments.py) check the timestamp and HMAC over the original bytes, validate the event and amount, and record the event ID. Replays cannot credit the same event twice. Payment and kitchen status are separate. A paid order stays PLACED until the restaurant accepts it.

**Ownership.** A JWT identifies a user. [current and role](app/auth.py) check the enabled account and role. [Store.order](app/core.py) checks participation or admin access. A rider cannot pick up another rider’s order. A customer can cancel before pickup. Cancellation and delivery close active offers.

**Dispatch.** A pending offer already occupies capacity. [The migration](migrations/versions/initial.py) defines two partial unique indexes covering PENDING and ACCEPTED rows.

| Index | Key | Guarantee |
|---|---|---|
| single_order | order_id | At most one active offer per order |
| single_slot | rider_id, slot | At most one active offer per physical slot |

[dispatch](app/dispatch.py) locks the order and checks READY, assignment and pending offers. The worker searches around the restaurant, filters by channel and availability, skips locked riders, then rechecks the slot and heartbeat. Under contention the nearest currently eligible and lockable rider wins. A two-slot rider can hold two deliveries. A third cannot reuse either slot.

**Timeout.** Acceptance locks the order and offer, checks ownership and updates only a pending offer whose deadline is still in the future according to PostgreSQL. A late request gets 409 even before cleanup. Beat schedules a sweep every second. Expiry releases the slot and emits an event for another search. The same rider is excluded for this order during a 60-second cooldown after expiry. If nobody qualifies, the order stays READY and retries back off to ten seconds.

## What happens if a process fails?

The outbox is a database table of work committed with the order. [publish](app/jobs.py) reads due records with row locks and sends IDs to Celery. It can resend unfinished work after 90 seconds. The worker locks the event, checks its done marker and commits the dispatch result with that marker. A crash before commit rolls back the transaction. A repeated message after commit finds no unfinished event. Failed task execution retries with backoff and eventually marks an event dead. Monitor dead events and investigate them. This is at-least-once delivery with guarded database writes.

## GPS and real-time tracking

[ping](app/location.py) validates timestamps and atomically updates a Redis GEO index, an expiring per-rider GPS key and a Pub/Sub notification using Lua. The 60-second TTL belongs to the GPS key. Older GEO members may remain, so [nearby](app/dispatch.py) filters them with a batched key check. The second heartbeat check happens before reservation.

At five-second intervals, 1,000 online riders produce about 200 writes per second and 10,000 produce about 2,000. These are estimated demand figures. GPS fixes avoid a PostgreSQL location write, although authentication still reads the user. A single GEO index, stale members, per-stream reads and one small hosted instance are scaling limits. Partitioning by city, pruning stale members and load testing subscriber fan-out are future work.

[stream](app/main.py) sends a current snapshot, watches order and GPS notifications and periodically rereads state. Reconnecting reconstructs the latest state. Ticks and heartbeats keep the stream open. [snapshot](app/location.py) uses the cached Kolkata route where applicable and falls back to geographic distance. Before pickup it includes travel to the restaurant. ETA rounds distance divided by configured speed up to minutes. Missing GPS can yield an unknown ETA. Delivery sets it to zero.

## Support and observability

[ask](app/support.py) checks order access before tool selection. Groq can select allowed tools. The server supplies the authenticated user and order ID, reads facts and formats the answer. Rule-based selection handles missing keys and provider failures. The delay category is recorded for operations. A request counter alone cannot verify a live model call.

[Prometheus](monitoring/prometheus.yml) scrapes each environment separately. [Grafana](monitoring/dashboard.json) filters by job and channel. The local and Render databases are independent. Storefront and sandbox are logical channels within each database. These labels are for reporting, not authorization.

## Boundaries of the demonstration

The payment provider is simulated, menu prices are client-supplied, GPS is simulated and the supported road route is precomputed. Test hooks and a known evaluation signing secret are enabled on the isolated public demo. Do not use real payment or personal data. Batching and surge are optional. The [assessment](reports/ASSESSMENT.md) reports local results separately from hosted checks.
