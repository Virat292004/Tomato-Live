# Tomato Live · Real-time order dispatch and tracking

![Python](https://img.shields.io/badge/Python-3.12-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-HTTP%20%2B%20SSE-teal) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-blue)

A customer places an order, a signed mock payment unlocks restaurant acceptance, and a nearby rider gets 30 seconds to take the delivery. Customers follow the trip over a live HTTP stream. The design target is one city processing 50,000 orders per day.

**[Open the storefront](http://127.0.0.1:5173/) · [Frontend setup and guided delivery](docs/FRONTEND.md)** · [Swagger](http://localhost:8000/docs) · [OpenAPI](http://localhost:8000/openapi.json) · [Readiness](http://localhost:8000/health/ready) · [Grafana](http://localhost:3000/d/tomato) · [Walkthrough](docs/WALKTHROUGH.md)

Public hosting has not been verified. See [deployment](docs/DEPLOY.md).

## High-level design

```mermaid
flowchart LR
  Client[Customer / restaurant / rider / admin] -->|HTTP| Gateway
  Mock[Mock payment provider] -->|Signed bytes| Gateway
  subgraph API[FastAPI modular monolith]
    Gateway[Gateway · routing and limits] --> Auth[JWT and ownership]
    Gateway --> Payment[Webhook verification]
    Auth --> Orders[Order service]
    Auth --> Riders[Rider service]
    Auth --> Tracking[SSE tracking]
    Auth --> Support[Support tools]
    Auth --> Admin[Operations]
  end
  Orders & Payment & Riders & Admin --> DB[(PostgreSQL)]
  Riders --> Cache[(Redis GEO and heartbeat)]
  Support -->|Question and tool definitions| Groq[Groq]
  Support & Tracking --> DB
  Cache -. Pub/Sub .-> Tracking
  Support --> Cache
  DB -->|Read outbox| Publisher
  Publisher & Beat[Celery Beat] -. AMQP .-> MQ{{RabbitMQ}}
  MQ -. Tasks .-> Worker[Celery workers]
  Worker --> DB
  Worker --> Cache
  Prometheus -->|Scrape| Gateway
  Grafana --> Prometheus
```

FastAPI is the API gateway. It matches the HTTP method and path, applies request limits and correlation IDs, and invokes the matching service module. JWT dependencies authenticate users. Each module checks the resource owner. A single backend image runs four long-lived processes plus a one-shot migration. Only the worker looks for a rider. [HLD and capacity estimates](docs/HLD.md) · [LLD and database constraints](docs/LLD.md)

## Run on Windows

### React frontend

After local setup with evaluation enabled, run `docker compose build api frontend` and `docker compose --profile frontend --profile monitoring up -d --wait`. Open [Tomato Live](http://127.0.0.1:5173/). Follow the [four-role walkthrough](docs/FRONTEND.md) for customer checkout, restaurant acceptance, rider dispatch, the road map and admin sign-in.

![Restaurant directory](docs/screenshots/restaurants.png)

### Alternative single-page demo

After local setup with evaluation actors enabled, run `docker compose --profile demo --profile monitoring up -d --wait`. Open [the guided delivery](http://127.0.0.1:8080/) beside [Grafana](http://127.0.0.1:3000/d/tomato). Keep the delivery tab open until completion. It holds the session tokens in memory. This optional local client uses the API gateway for all actions. Never enable the demo profile in production.

Click Place order, Pay with mock provider, Accept at restaurant and Mark food ready. The rider automatically accepts the queued offer. Click Pick up food, then Start rider movement. For 40 seconds the client posts simulated positions and the customer stream updates distance and ETA. Click Confirm delivery to release the slot. Try Ask support during the trip. Leaflet and OpenStreetMap require internet for street detail. Movement follows a cached Kolkata street route.

The original `.\demo.ps1` is an independent fast test. It finishes its own order. Grafana opens on Storefront. Choose Tests and simulations under Order source for the port 8080 demo, direct API requests and test runs. Set its time range to Last 5 minutes and refresh every 10 seconds. Use `docker compose --profile demo --profile monitoring stop` to stop all local services.

Use Docker Desktop with Linux containers and Python 3.12. Run in PowerShell from the project root. Skip setup if `.env` already exists. The setup script creates random local secrets and refuses to overwrite a file.

```powershell
if (!(Test-Path .env)) { python setup.py }
(Get-Content .env).Replace('ENABLE_EVAL_ACTORS=false','ENABLE_EVAL_ACTORS=true') | Set-Content -Encoding ascii .env
docker compose build api
docker compose up -d
docker compose ps
docker compose logs --tail 20 worker
Invoke-RestMethod http://localhost:8000/health/ready
docker compose exec api alembic current
```

Migrations run at startup. To apply a new revision manually use `docker compose run --rm migrate alembic upgrade head`. Rebuild the image after editing code. Use `docker compose --profile monitoring down` to stop without deleting persistent data.

| Component | Port | Responsibility |
|---|---|---|
| frontend, demo | localhost 5173 / 8080 | React storefront, role views and local payment client |
| api | localhost 8000 | JWT, routing, orders, payment, support, SSE |
| postgres | internal 5432 | Users, slots, orders, ledger, offers, history, outbox |
| redis | internal 6379 | GPS, heartbeat, Pub/Sub, rate counters |
| rabbitmq | internal 5672 / 15672 | Durable task transport and management |
| publisher, worker, scheduler | internal | Publish, consume and schedule expiry |
| prometheus, grafana | localhost 9090 / 3000 | Metrics history and panels |
| production Caddy | 80 / 443 | HTTPS and streaming proxy |

### Configuration

Start with [.env.example](.env.example). Compose derives connection URLs from the generated passwords. Use URL-safe values. Set independent JWT and webhook secrets. Access tokens default to 120 minutes. GPS expires in 60 seconds, offers in 30 seconds and signature tolerance is 300 seconds. `DISPATCH_RADIUS_KM` defaults to 5 and `SPEED_KMH` to 22. The isolated evaluator needs its specified webhook secret and actor hook. Never use that known secret outside evaluation.

`ENABLE_RATE_LIMITING` enables fixed minute windows. Configure `LIMIT_LOGIN`, `LIMIT_REGISTER`, `LIMIT_ORDERS`, `LIMIT_LOCATION`, `LIMIT_ASK` and `LIMIT_ACTORS`. Optional surge and batching are disabled by default. Add `GROQ_API_KEY` to enable model selection. [Groq tool documentation](https://console.groq.com/docs/tool-use/overview).

## HTTP contract

All paths below start with `/api`. Use `Authorization: Bearer <token>` except login, registration, actor generation and signed payment. See [executable examples](docs/WALKTHROUGH.md).

| Method and path | Caller and input |
|---|---|
| POST /auth/register, /auth/login | email, password, registration role and restaurant location |
| GET /auth/me | current identity |
| POST /eval/actors | synthetic counts, near, rider_capacity |
| POST /orders | customer, restaurant_id, positive integer total, optional delivery and items. Supply Idempotency-Key for retry safety |
| GET /orders, /orders/{id}, /orders/{id}/timeline | participants, scoped to their orders |
| POST /orders/{id}/status | owner in the appropriate role, status and optional reason |
| POST /payments/webhook | X-Signature and raw event JSON |
| POST /riders/{id}/location | rider, lat, lng and optional Unix timestamp in seconds |
| GET /riders/{id}/offers | rider, actionable offer_id and order_id pairs |
| POST /riders/{id}/offers/{offerId}/accept | addressed rider, empty body |
| GET /orders/{id}/track | customer, SSE event named snapshot |
| POST /support/ask | customer, order_id and question |
| GET /admin/dashboard, /admin/riders, /admin/orders, /admin/delays | administrators only |

Money uses integer minor units. The assessment has no catalogue, so a customer supplies the total and optional item metadata. Production checkout would calculate prices server-side. Delivery coordinates are optional. ETA is null without enough information. Registration cannot create admins. An operator can promote a verified account via a controlled PostgreSQL role update.

```mermaid
stateDiagram-v2
 [*] --> PLACED
 PLACED --> ACCEPTED: Paid and accepted by restaurant
 ACCEPTED --> READY: Restaurant
 READY --> PICKED_UP: Assigned rider
 PICKED_UP --> DELIVERED: Assigned rider
 PLACED --> CANCELLED
 ACCEPTED --> CANCELLED
 READY --> CANCELLED
 CANCELLED --> [*]
 DELIVERED --> [*]
```

Only the customer can cancel before pickup. Cancellation closes active offers and clears the rider. Mock payments do not perform refunds. An accepted offer holds its slot until cancellation or delivery. A timed-out rider is excluded for 60 seconds. With no eligible rider, READY persists and queued retries back off to ten seconds.

## Verification

```powershell
docker compose exec api ruff check --no-cache .
docker compose exec api pytest -q -p no:cacheprovider tests/test_unit.py
docker compose exec api pytest -q -p no:cacheprovider tests/test_flow.py tests/test_more.py tests/test_operations.py
docker compose exec api python simulator/run.py --orders 200 --riders 100 --output /tmp/run200
docker compose cp api:/tmp/run200.json reports/
docker compose cp api:/tmp/run200.md reports/
Start-Sleep 62
docker compose exec api python simulator/run.py --orders 300 --riders 100 --duration 120 --output /tmp/run300
docker compose cp api:/tmp/run300.json reports/
docker compose cp api:/tmp/run300.md reports/
```

Use an isolated stack. Wait for prior simulated heartbeats to expire before repeating in the same area. The simulator stops at completion or the deadline and accelerates travel. It samples five SSE streams. Latency excludes streaming and client-side semaphore waits. Dispatch time includes waiting for capacity and acceptance. These are local measurements, taken before later tracking and support refinements.

| Orders | Delivered | Seconds | Ignored then reassigned | Duplicate / over capacity | HTTP p50 / p95 / p99 ms |
|---|---|---|---|---|---|
| [200](reports/run200.json) | 200 | 58.16 | 2 | 0 / 0 | 231 / 1247 / 1705 |
| [300](reports/run300.json) | 300 | 65.02 | 5 | 0 / 0 | 72 / 388 / 488 |

The [repeat 300-order run](reports/final300.json) with asynchronous SSE subscriptions delivered 300 in 55.1 seconds. Three ignored offers were reassigned. HTTP p95 was 286 ms. No duplicate assignment, capacity violation or HTTP failure was observed. Run `.\demo.ps1` for the walkthrough in one command.

## Monitoring and assessment

Run `docker compose --profile monitoring up -d`. Use the Order source selector to switch between Storefront and Tests and simulations. Grafana local login is admin with `GRAFANA_PASSWORD` (default `local-demo-only`, change before deployment). Select **Tomato Live — Operations Command Centre**. [Prometheus](http://localhost:9090) scrapes `/metrics` every ten seconds. Gateway logs include request ID, route template and status. Counters reset on restart. Database gauges persist.

| Goal | Source and route | Verification | Evidence |
|---|---|---|---|
| M1 | auth.py · /auth | test_auth | Local pass |
| M2 | orders.py · /orders | test_flow, test_capacity | Local pass |
| M3 | location.py · /location | test_expiry, test_flow | Local pass |
| M4 | jobs.py, dispatch.py · /offers | test_capacity, test_repeated_message, outage.py | Local pass |
| M5 | main.py · /track | test_flow | Local pass |
| M6 | payments.py · /payments/webhook | test_flow | Local pass |
| M7 | support.py · /support/ask | test_support, test_model_cannot_write_facts | Fallback and stub tested, Groq live pending |
| G1 | tests/ | pytest commands above | Local pass, hosted CI pending |
| G2 | simulator/ | HTTP simulations | Reports above |
| Limits | main.py · /support/ask | test_rate_limit | Redis counter tested |
| Surge | dispatch.py · /admin/dashboard | test_surge | Local pass, disabled by default |
| Batching | dispatch.py · /offers | test_batch | Compatibility unit tested |
| Monitoring | monitoring/ · /metrics | Prometheus query and Grafana dashboard API | Provisioning verified |

## Repository

- `app/` contains the gateway, auth, order, payment, location, dispatch, worker, support and database modules.
- `migrations/` and `alembic.ini` version the PostgreSQL schema.
- `simulator/`, `reports/` and `tests/` contain runnable clients, measurements and assertions.
- `Dockerfile`, Compose files, `Caddyfile`, `monitoring/` and `.github/workflows/ci.yml` define operations and CI.
- `docs/` contains design, deployment and the interview demo.

The VM design has single points of failure. Further work includes managed failover, a server-managed catalogue, routing by road network, location retention controls, city partitioning and multi-restaurant checkout. See [operational limitations](docs/HLD.md).

**Virat Krishna** · B.Tech Computer Science and Engineering · IIIT Kalyani · [GitHub](https://github.com/Virat292004)





