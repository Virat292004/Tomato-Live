# Tomato Live

[Architecture and concurrency guarantees](ARCHITECTURE.md) · [Step-by-step demo and code guide](docs/DEMO.md)

**[Try the live storefront](https://tomato-live-6kdq.onrender.com/) · [API documentation](https://tomato-live-6kdq.onrender.com/docs) · [Health check](https://tomato-live-6kdq.onrender.com/health/ready)**

This public evaluation demo uses simulated riders and mock payments. Use test data only. The free web service can take a minute to wake up. The [Render deployment](docs/DEPLOY.md) uses a PostgreSQL dispatch queue, Redis GEO and Groq with a grounded fallback. The architecture below describes the full local stack.

**Real-time food delivery in Kolkata** · FastAPI · PostgreSQL · Redis GEO · RabbitMQ · Celery · React

When a restaurant marks food ready, a worker offers the delivery to the nearest eligible rider. The rider has **30 seconds** to accept. Customers can follow the bike on a map, see the ETA change and ask why an order is late.

[Run locally](#run-locally) · [Architecture](#architecture) · [Requirements](#requirements) · [Grafana](#grafana) · [API contract](#http-contract) · [Test report](reports/ASSESSMENT.md)

![Tomato Live restaurant directory in Kolkata](docs/screenshots/restaurants.png)

## Local results

**500 deliveries across two simulations.** PostgreSQL recorded exactly one completed assignment per order. Neither run exceeded a rider’s two-slot capacity.

| Run | Riders | Delivered | Elapsed | First offer p95 | Duplicate assignments | Capacity violations |
|---|---:|---:|---:|---:|---:|---:|
| [Evaluation workload](reports/audit300.json) | 100 | 300/300 | 49.40 s | 15.78 s | 0 | 0 |
| [Simulator](reports/audit200.json) | 100 | 200/200 | 60.58 s | 1.22 s | 0 | 0 |

The 300-order run finished within the two-minute budget. With 200 slots available at once, some orders waited for capacity. First-offer time starts at READY and ends when a rider receives an offer. The simulator accelerates travel. Sustained operation at the design target of 50,000 orders per city per day remains unverified.

[Measurements and reproduction steps](reports/ASSESSMENT.md) · [Capacity estimates](docs/HLD.md)

## Architecture

[![Tomato Live high-level design showing HTTP routing, queued dispatch and live GPS tracking](docs/tomato-gateway-v2.svg)](docs/tomato-gateway-v2.svg)

The React client sends requests to **FastAPI on port 8000**. The gateway routes each request to a module in the same application. Orders, payments, riders, tracking, support and admin share one API process. The outbox publisher, scheduler and Celery worker run separately, so checkout can finish without waiting for a rider.

PostgreSQL owns order history and rider capacity. Redis keeps recent GPS fixes and expires a silent rider’s heartbeat after 60 seconds. Groq selects support tools, while the API reads the actual order facts. Prometheus scrapes the gateway and Grafana displays the resulting metrics.

### What happens when food is ready?

```mermaid
flowchart LR
    Kitchen[Restaurant] -->|Mark ready| API[FastAPI]
    API -->|Save READY and event| DB[(PostgreSQL)]
    DB -->|Outbox| P[Publisher]
    P --> Q{{RabbitMQ}}
    Q --> W[Celery worker]
    GPS[Rider GPS] -->|Every 5 s via API| R[(Redis GEO)]
    R -->|Nearby online riders| W
    W --> S{Free slot?}
    S -->|No| Retry[Schedule retry]
    Retry --> Q
    S -->|Yes| O[Offer to nearest rider]
    O --> A{Accepted in 30 s?}
    A -->|Timeout| Retry
    A -->|Yes| Lock[Commit assignment]
    Lock --> T[Tracking API]
    R -->|Live fixes| T
    T -->|SSE| C[Customer map and ETA]
```

The worker reserves a slot before sending the offer. On acceptance, the API locks the order and checks the deadline. Unique indexes prevent two active assignments for one order or two orders occupying the same rider slot. A late acceptance returns HTTP 409. After timeout the worker tries another eligible rider.

[Open full-size diagram](docs/tomato-gateway-v2.svg) · [System design](docs/HLD.md) · [Database constraints](docs/LLD.md) · [Code walkthrough](docs/WALKTHROUGH.md)

## Run locally

Use Docker Desktop with Linux containers and Python 3.12. In PowerShell, start from the repository root.

```powershell
if (!(Test-Path .env)) { python setup.py }
```

Set `ENABLE_EVAL_ACTORS=true` in `.env` for the local demo. For live AI tool selection, set `GROQ_API_KEY`. Without a key the API uses the same order tools through a rule-based fallback. Keep evaluation hooks and demo credentials off public deployments.

```powershell
docker compose build api frontend
docker compose --profile frontend --profile monitoring up -d --wait
Invoke-RestMethod http://localhost:8000/health/ready
```

[Storefront](http://127.0.0.1:5173/) · [Swagger UI](http://localhost:8000/docs) · [OpenAPI JSON](http://localhost:8000/openapi.json) · [Grafana](http://localhost:3000/d/tomato) · [Prometheus](http://localhost:9090)

### Follow one order

Keep one storefront tab open and switch roles in the header.

1. **Customer** → Choose dishes, place the order and confirm mock payment.
2. **Restaurant** → Accept the order and mark it ready.
3. **Rider** → Accept within 30 seconds, pick up the food and start the ride.
4. **Customer** → Watch the remaining route shrink. Ask “Where is my order?” or “Why is it late?”
5. **Rider** → Confirm delivery. Open **Admin → This session** to review the trip.

### One delivery in five screens

Follow the same ₹380 order from Park Street Kitchen across the four roles. Select any screenshot to open it at full size.

| Customer · Review the bag | Restaurant · Prepare the order |
|---|---|
| [![Chicken biryani and mishti doi in the customer bag](docs/screenshots/cart.png)](docs/screenshots/cart.png) | [![Kitchen ticket after acceptance with the Mark food ready action](docs/screenshots/kitchen.png)](docs/screenshots/kitchen.png) |

**Rider · Pickup** — After accepting the offer, the rider sees the pickup action, route and order details.

[![Assigned rider with the pickup route and order details](docs/screenshots/rider.png)](docs/screenshots/rider.png)

**Customer · Live tracking** — The bike moves along the road as the remaining red line shortens. The support answer below the map uses the order’s last GPS fix.

[![Customer map, ETA, order timeline and support answer](docs/screenshots/live.png)](docs/screenshots/live.png)

**Admin · This session** — The operator can compare the paid amount, assignment time and accepted offer with the rider’s current position.

[![Session operations showing the same delivery and rider position](docs/screenshots/admin.png)](docs/screenshots/admin.png)

For a fleet map, create an operator with `docker compose exec api python -m app.create_admin`. Sign in under **Admin → Platform** in another tab before starting the ride. [Full demo guide](docs/FRONTEND.md)

## Requirements

All seven mandatory features, both additional deliverables and three bonus features were exercised locally. The [assessment report](reports/ASSESSMENT.md) records the test conditions and limitations.

| Area | What was checked | Evidence |
|---|---|---|
| M1 · Access | JWTs for four roles, ownership, validation and consistent errors | [Auth tests](tests/test_more.py) |
| M2 · Orders | Legal transitions, cancellation and safe retries | [Order tests](tests/test_flow.py) |
| M3 · Location | Redis GEO, offline exclusion after 60 seconds and recovery | [Location store](app/location.py) |
| M4 · Dispatch | Nearest eligible rider, timeout, reassignment and parallel accepts | [Dispatch](app/dispatch.py) · [Race tests](tests/test_flow.py) |
| M5 · Tracking | Live SSE positions and ETA changing from 13 to 4 to 0 minutes | [Tracking](app/main.py) · [Results](reports/ASSESSMENT.md) |
| M6 · Payment | Signed webhook accepted, forgery rejected with 401, replay rejected with 409 | [Webhook](app/payments.py) |
| M7 · Support | Live Groq selected tools for both questions. The API reads facts and classifies delays from order data. | [Live check](tests/live_support.py) · [Tools](app/support.py) |
| G1 · Integration | Concurrent acceptance and capacity checks | [Test suite](tests/) |
| G2 · Simulation | 200 orders with 100 moving riders | [Simulator](simulator/run.py) |
| Bonus | Two-order batching, surge radius expansion and HTTP 429 rate limiting | [Checks](reports/ASSESSMENT.md) |

Batching and surge are opt-in. The simulation figures above use the standard dispatch configuration.

## Grafana

Choose **Environment → Render** for the hosted website or **Local Docker** for localhost. Then select **Storefront** for browser orders or **Tests and simulations** for sandbox activity. Each panel filters by both choices. The five-minute cards use a rolling window. Use **Orders · all time** for older orders and **Admin → Platform** on the corresponding website for order IDs and the rider map.

Local Prometheus samples Docker every 10 seconds and Render every 15 seconds. Collection starts when Prometheus runs. It cannot reconstruct past GPS or rider activity. Polling can keep the free web service awake and consume shared Render hours. Pause collection with `docker compose --profile monitoring stop prometheus` and resume with `docker compose --profile monitoring start prometheus`.

Open [Tomato Live operations](http://localhost:3000/d/tomato) as `admin` with your configured `GRAFANA_PASSWORD`. Select **Last 5 minutes** and a **10s** refresh. Use **Order source → Storefront** for frontend orders or **Tests and simulations** for API and simulator traffic.

### Render storefront · One delivery in five minutes

![Render storefront dashboard showing one new order and one delivery](docs/screenshots/grafana-render-orders.png)

With **Render → Storefront** selected, total orders and completed deliveries both rise from 2 to 3. One rider comes online during the trip. No orders are waiting for a rider at the end of the window.

### Assignment time and rider capacity

![Mean and p95 assignment times with online and assigned slot utilisation](docs/screenshots/grafana-render-assignment.png)

The all-time mean assignment time was **3.96 seconds** at the highlighted sample. Both slot utilisation charts briefly reach 100% and return to zero.

### Payments and live tracking

![Paid orders, payment failures, expired offers, API latency, GPS updates, live tracking and support](docs/screenshots/grafana-render-tracking.png)

The paid share stays at 100%. GPS traffic peaks near 0.5 updates per second, and the live tracking stream closes as the trip ends.

### Dispatch health

![Pending and dead outbox events, last rider search radius and offer conflicts](docs/screenshots/grafana-render-outbox.png)

The last search radius stays at 5 km. The dashboard shows zero pending outbox events, dead events and offer conflicts throughout the sampled window.

[Dashboard definition](monitoring/dashboard.json) · [Monitoring configuration](monitoring/) · [Dispatch and payment assertions](tests/test_flow.py)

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

Follow the [isolated assessment commands](reports/ASSESSMENT.md) to run tests and simulations without adding orders to the storefront database. For the browser suite, see [frontend checks](docs/FRONTEND.md). The [CI workflow](.github/workflows/ci.yml) defines the automated checks.

<details>
<summary>Local services, configuration and alternative demo</summary>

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

### Alternative single-page demo

After local setup with evaluation actors enabled, run `docker compose --profile demo --profile monitoring up -d --wait`. Open [the guided delivery](http://127.0.0.1:8080/) beside [Grafana](http://127.0.0.1:3000/d/tomato). Keep the delivery tab open until completion. It holds the session tokens in memory. This optional local client uses the API gateway for all actions. Never enable the demo profile in production.

Click Place order, Pay with mock provider, Accept at restaurant and Mark food ready. The rider automatically accepts the queued offer. Click Pick up food, then Start rider movement. For 40 seconds the client posts simulated positions and the customer stream updates distance and ETA. Click Confirm delivery to release the slot. Try Ask support during the trip. Leaflet and OpenStreetMap require internet for street detail. Movement follows a cached Kolkata street route.

The original `.\demo.ps1` is an independent fast test. It finishes its own order. Grafana opens on Storefront. Choose Tests and simulations under Order source for the port 8080 demo, direct API requests and test runs. Set its time range to Last 5 minutes and refresh every 10 seconds. Use `docker compose --profile demo --profile monitoring stop` to stop all local services.

Stop the full local stack with `docker compose --profile frontend --profile monitoring down`. Named data volumes persist. See [deployment instructions](docs/DEPLOY.md) before public hosting.

</details>

## Repository

- `app/` contains the gateway, auth, order, payment, location, dispatch, worker, support and database modules.
- `migrations/` and `alembic.ini` version the PostgreSQL schema.
- `simulator/`, `reports/` and `tests/` contain runnable clients, measurements and assertions.
- `Dockerfile`, Compose files, `Caddyfile`, `monitoring/` and `.github/workflows/ci.yml` define operations and CI.
- `docs/` contains design, deployment and the interview demo.

The VM design has single points of failure. Further work includes managed failover, a server-managed catalogue, routing by road network, location retention controls, city partitioning and multi-restaurant checkout. See [operational limitations](docs/HLD.md).

**Virat Krishna** · B.Tech Computer Science and Engineering · IIIT Kalyani · [GitHub](https://github.com/Virat292004)
