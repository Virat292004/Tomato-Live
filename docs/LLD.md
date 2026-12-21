# Implementation guide

## Storage and lock discipline

```mermaid
erDiagram
 USERS ||--o{ SLOTS : owns
 USERS ||--o{ ORDERS : participates
 ORDERS ||--o{ HISTORY : transitions
 ORDERS ||--o{ PAYMENTS : receives
 ORDERS ||--o{ OUTBOX : emits
 ORDERS ||--o{ OFFERS : attempts
 SLOTS ||--o{ OFFERS : reserves
 ORDERS ||--o{ SUPPORT : explains
```

`core.Store` runs bound SQL through SQLAlchemy connections and Psycopg. `transaction` commits normal exits and rolls back exceptions. The initial migration contains the exact PostgreSQL checks and partial indexes. Roles share a users table. An offer row represents the whole reservation lifecycle. The number of slots is capacity. Historical rows refer to their original slots.

```mermaid
flowchart TD
  Message --> Event[Lock unfinished event] --> Order[Lock order]
  Accept & Cancel & Expire --> Order
  Order -->|Dispatch| Candidate[Lock available rider with SKIP LOCKED]
  Candidate --> Recheck[Recheck slot and heartbeat]
  Recheck --> Insert[Insert pending offer]
  Order -->|Acceptance| Deadline[Guarded update before database deadline]
  Order -->|Expiry or cancellation| Release[Change active status and free slot]
  Insert & Deadline & Release --> Commit
```

The partial unique keys on order_id and on rider_id plus slot apply to PENDING and ACCEPTED. A composite foreign key requires a real slot. Changing PENDING to ACCEPTED keeps the same key occupied. Changing to COMPLETED, CANCELLED or EXPIRED frees the key. A second release has no active row. Order locks serialize acceptance, pickup, expiry and cancellation. Duplicate active acceptance returns the existing assignment. A late acceptance fails even before the sweep runs.

`orders.place` hashes the canonical validated JSON. A unique customer and client key pair resolves races with INSERT ON CONFLICT. A second query reads the committed winner under READ COMMITTED. A matching retry returns the same order with its current state. Different fingerprints return 409. Missing keys mean independent orders. `transition` checks role, allowed previous state and payment before writing history and outbox.

## Signed mock payments

```mermaid
flowchart TD
 Raw[Read original bytes] --> Sig{Valid timestamp and constant-time HMAC?}
 Sig -->|No| Reject[Reject]
 Sig -->|Yes| Parse[Validate payment schema]
 Parse --> Lock[Lock order]
 Lock --> Match{Correct total and active order?}
 Match -->|No| Reject
 Match -->|Yes| Unique{New event ID?}
 Unique -->|No| Conflict[409]
 Unique -->|Yes| Ledger[Record event and preserve any paid state]
```

`payments.verify` computes hex HMAC-SHA256 over ASCII timestamp, a dot and the untouched body. `process` records failed payments and reconciles distinct later events. A failure cannot downgrade PAID. Repeated event IDs are conflicts. The simulator client signs on the server side.

## Location, ETA and optional rules

`location.distance` computes the great-circle distance with a 6,371 km Earth radius. Before pickup, add rider-to-shop and shop-to-customer. After pickup, use rider-to-customer. Round travel minutes up. No preparation estimate exists in the input contract. Delivery returns zero and missing data returns null.

`dispatch.reserve` orders by Redis distance and skips unavailable riders. Optional surge compares nearby unassigned demand in a ±0.05° box against free live slots. Retry count and mean wait expand the search by at most 5 km. The dashboard shows the most recent radius. Optional batching restricts second orders to READY pairs with nearby pickups, a combined pickup and drop-off separation under the detour budget and at most five extra estimated minutes. This heuristic does not optimize road routes. Normal capacity enforcement always applies.

## Support

```mermaid
flowchart LR
 Ask --> Ownership
 Ownership --> Selector{Groq available?}
 Selector -->|Yes| Names[Allowlisted tool names only]
 Selector -->|No| Intent[Keyword matching]
 Names & Intent --> Tools[Recheck ownership in each tool]
 Tools --> DB[(PostgreSQL)]
 Tools --> Redis
 Tools --> Facts[Validated Answer and deterministic text]
 Facts --> Audit[Store delay and tool names]
```

`support.select` ignores model prose and arguments. The authorized order ID comes from the validated request. Status, payment, timeline, last fix, ETA and assignment tools read server state. `classify` prioritizes terminal status, pending payment, recent timeout, unassigned READY after 30 seconds, missing assigned GPS, pickup older than 45 minutes and restaurant inactivity over 20 minutes. Missing GPS alone cannot prove why a rider stopped. A single position cannot confirm movement.

## Errors and verification

The gateway returns error.code, message, details and request_id. Use the X-Request-ID response header to correlate logs. Missing authentication returns 401, ownership failures 403, missing records 404, conflicts 409, invalid schemas 422 and exhausted windows 429. The webhook rejects malformed signatures with 400.

Run tests on a dedicated evaluation database. `tests/test_more.py` accelerates one deadline directly in SQL. The simulator uses the actual timer. For the optional broker drill, stop only the isolated project broker, run `docker compose exec api python -m tests.outage` and restart RabbitMQ in another terminal after the READY confirmation. The test waits for recovery and cancels the synthetic order.

For the fixed Kolkata demo, simulator/route.py projects the rider onto a cached road geometry and sums the remaining road segments before ETA calculation. Other trips continue to use the great-circle method. See [frontend routing](FRONTEND.md).
