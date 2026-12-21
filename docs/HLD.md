# System boundaries and operating model

[![Tomato Live request routing, asynchronous dispatch and live tracking](tomato-gateway-v2.svg)](tomato-gateway-v2.svg)

The customer needs a quick acknowledgement, a single delivery and accurate progress. A restaurant must see a successful payment first. A rider needs an actionable, time-limited offer within their capacity. PostgreSQL arbitrates conflicts across processes. Queue delivery can repeat. A reconnecting client must be able to reconstruct current progress.

## Container topology

```mermaid
flowchart TB
  Host[localhost 8000] --> API
  subgraph Compose
    Migration[Alembic] --> PG[(PostgreSQL)]
    Migration -->|success| API
    API --> PG & Redis & Rabbit
    Publisher --> PG
    Publisher & Beat --> Rabbit{{RabbitMQ}}
    Rabbit --> Worker
    Worker --> PG & Redis[(Redis)]
  end
```

The gateway and business modules share a release and schema. This keeps order changes and event insertion atomic. The trade-off is coordinated deployments. Queue workers have independent process and concurrency limits. A slow model request runs outside the SQL transaction. Connection pools are per process, so budget database connections before scaling replicas.

## One order

```mermaid
sequenceDiagram
 participant C as Customer
 participant G as Gateway
 participant P as Mock provider
 participant R as Restaurant
 participant W as Dispatch worker
 participant D as Rider
 C->>G: POST orders with key
 G-->>C: PLACED and id
 P->>G: Signed payment.succeeded
 R->>G: ACCEPTED then READY
 G-->>R: READY committed
 Note over G,W: Publisher sends outbox ID through RabbitMQ
 W->>W: Reserve nearest eligible slot in PostgreSQL
 D->>G: GET offers then POST accept
 G-->>C: SSE assignment snapshot
 D->>G: PICKED_UP and location pings
 G-->>C: SSE position and ETA
 D->>G: DELIVERED
 G-->>C: Final snapshot with zero ETA
```

## Dispatch and recovery

```mermaid
sequenceDiagram
 participant DB as PostgreSQL
 participant P as Publisher
 participant Q as RabbitMQ
 participant W as Worker
 participant R as Redis
 P->>DB: Lock due outbox batch with SKIP LOCKED
 P->>Q: Publish task with event ID
 Q-->>P: Broker confirm
 P->>DB: Commit sent timestamp
 Q->>W: consume event ID
 W->>DB: Lock event and READY order
 W->>R: GEOSEARCH then heartbeat MGET
 W->>DB: Lock candidate and verify slot
 W->>DB: Insert offer or retry and mark event done
 W->>R: Notify order subscribers
 W-->>Q: Late acknowledgement
```

The outbox stores event type, aggregate ID, timestamp and attempt. The message carries the event ID. Consumers load current state. A failed publish rolls back the sent timestamp. Unfinished events become eligible again after 90 seconds. Retryable failures back off exponentially for five retries. Exhausted events remain in PostgreSQL with dead=true. Inspect worker logs and repair the dependency before resetting dead=false and sent=NULL for a reviewed event ID. Notification loss is repaired by snapshot reads.

```mermaid
flowchart LR
  Ready --> Search{Slot available?}
  Search -->|No| Retry[Back off 1 to 10 seconds] --> Ready
  Search -->|Yes| Pending
  Pending -->|Accept before deadline| Assigned
  Pending -->|Beat sweep| Expired
  Expired --> Release[Free slot and exclude rider for 60 seconds] --> Ready
  Assigned -->|Deliver or cancel before pickup| Closed
  Pending -->|Cancel| Closed
```

## Location and tracking

```mermaid
flowchart LR
  Rider -->|JWT and coordinates| Check[Validate rider and time]
  Check --> Lua[Atomic Redis script]
  Lua --> GEO[GEOADD]
  Lua --> TTL[Heartbeat with 60 second expiry]
  Lua --> Channel[Publish rider position]
  GEO & TTL --> Worker
  Channel --> SSE
```

GEO membership can outlive presence. Dispatch intersects nearby members with live keys and available slots. Redis loss temporarily removes visibility until fresh GPS arrives. Restarting the broker does not erase committed orders.

```mermaid
sequenceDiagram
 participant C as Customer
 participant A as API replica
 participant D as SQL and Redis
 C->>A: GET track with JWT
 A->>D: Verify owner and read snapshot
 A-->>C: event snapshot
 A->>D: Subscribe to order and current rider
 loop Notification or two-second reconciliation
 A->>D: Read current state
 A-->>C: Changed snapshot or keepalive comment
 end
 C->>A: Reconnect on any replica
 A-->>C: New current snapshot
```

SSE fits one-way tracking. Clients should use authenticated streaming fetch or an HTTP client. Reconnection provides current state and can skip intermediate positions. Timeline retains status history. Pub/Sub carries no payment credentials.

## Capacity estimates

50,000 / 86,400 ≈ 0.58 orders/s. At an assumed 20× peak, plan for 11.6 orders/s. At eight business events per successful order, estimate 93 tasks/s at peak plus retries and one sweep per second. Measure queue age under sustained load before choosing concurrency.

| Riders | GPS writes/s at five seconds | Approximate Redis memory at 1 KiB per rider |
|---|---|---|
| 100 | 20 | 0.1 MiB |
| 1,000 | 200 | 1 MiB |
| 10,000 | 2,000 | 10 MiB |

Assuming 8 KiB per order including history, offers and indexes, plan for roughly 391 MiB/day or 139 GiB/year before WAL, backups and replicas. These estimates exclude allocator overhead, stale GEO members and support logs. The measurements in the README are short simulations.

## Monitoring

```mermaid
flowchart LR
 PG[(PostgreSQL)] & Redis & RabbitMQ --> Metrics[API metrics collector]
 HTTP[Gateway counters and timers] --> Metrics
 Prometheus -->|GET metrics| Metrics
 Grafana -->|PromQL| Prometheus
```

The collector reads live queue depth and database gauges. A broken broker can also interrupt scraping. Monitor target health separately. Dashboard counts represent all runs on the same stack. Support classifications are recorded on questions, so they are a sample.

## Limits and next steps

- SQL and cache are single instances. Backups and failover are operator responsibilities. Add city keys, separate regional queues, and partition history for multi-city use.
- Each open stream needs a Redis subscription and periodic SQL reads. Fan out shared subscriptions for large audiences. Limit concurrent streams at the network edge.
- Geographic search currently considers every nearby ID. Prune stale members and introduce bounded search windows for dense areas.
- The evaluator can mint identities. Keep the hook isolated, rotate test secrets and limit ingress. GPS timestamps use server time when omitted. Redis GEO latitude is limited to ±85 degrees.
- Customer coordinates and rider positions are sensitive. Only order participants may read an order. The model sees the question and tool names. Avoid sensitive data in questions.
- One simulator uses a shared pickup and artificial travel speed. Parallel scenarios in the same zone compete for the same real slots. No dedicated tenant isolation or real-world travel-time benchmark is claimed.
