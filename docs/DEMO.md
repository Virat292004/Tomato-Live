# Tomato Live from scratch

[Architecture](../ARCHITECTURE.md) · [Screenshots](FRONTEND.md) · [Raw API walkthrough](WALKTHROUGH.md) · [Measured results](../reports/ASSESSMENT.md)

## 1. Choose the demonstration

Use **local** to show Groq, RabbitMQ and Grafana together. Use **Render** to prove the public application works independently of your laptop. An order exists only in the environment where you placed it.

| View | Local | Hosted |
|---|---|---|
| Storefront | [React](http://127.0.0.1:5173/) | [Render](https://tomato-live-6kdq.onrender.com/) |
| API | [Swagger](http://127.0.0.1:8000/docs) | [Swagger](https://tomato-live-6kdq.onrender.com/docs) |
| Readiness | [Local](http://127.0.0.1:8000/health/ready) | [Hosted](https://tomato-live-6kdq.onrender.com/health/ready) |
| Local Grafana | [Local Docker / Storefront](http://127.0.0.1:3000/d/tomato?var-environment=tomato&var-channel=storefront&from=now-15m&to=now&refresh=10s) | [Render / Storefront](http://127.0.0.1:3000/d/tomato?var-environment=tomato-render&var-channel=storefront&from=now-15m&to=now&refresh=10s) |

## 2. Start the local stack

Install Docker Desktop with Linux containers, Git and Python 3.12. Start Docker Desktop. On a new machine clone the repository once and enter it.

```powershell
git clone https://github.com/Virat292004/Tomato-Live.git
Set-Location Tomato-Live
```

On a machine with a checkout, open PowerShell in the existing Tomato-Live folder instead. Run these commands from that folder.

```powershell
docker version
if (!(Test-Path .env)) { python setup.py }
```

For first setup, edit .env locally. Set ENABLE_EVAL_ACTORS=true for demo identities. Set GROQ_API_KEY privately if you want live tool selection. Keep generated database, signing and broker secrets. Never display this file during screen sharing. You can skip editing if already configured.

```powershell
docker compose build api frontend
docker compose --profile frontend --profile monitoring up -d --wait
docker compose --profile frontend --profile monitoring ps
Invoke-RestMethod http://127.0.0.1:8000/health/ready
docker compose exec -T api alembic current
```

Expect ok=True. The migration container runs once and exits. The API, frontend, demo proxy, Postgres, Redis, RabbitMQ, publisher, worker, scheduler, Prometheus and Grafana should run. On subsequent starts you can skip the build unless code or dependencies changed.

For a first local operator, run `docker compose exec api python -m app.create_admin` once and enter a unique email and password at the prompts. Sign in with that local operator. Hosted users live in a different database. Grafana has a separate admin login using GRAFANA_PASSWORD or the local Compose default.

## 3. Rehearse a live delivery

**Before ordering:** open the storefront in tab A. Open the same URL in tab B, select Admin → Platform and sign in. Select Storefront. In tab C open the matching Grafana link above. Start a second PowerShell window if you want logs.

```powershell
docker compose logs --tail 15 -f api publisher worker scheduler
```

Ctrl+C stops the log view. Keep the application running. For an API-level demonstration open browser Developer Tools → Network, filter for Fetch/XHR and show paths and response bodies. Avoid displaying bearer tokens or passwords.

| Step | Action in tab A | What to point out |
|---|---|---|
| 1 | Customer → Park Street Kitchen → Chicken Biryani + Mishti Doi → Place order | ₹380 is 38,000 paise. Note the short order ID. The server creates PLACED and a separate payment state. |
| 2 | Confirm mock payment | The gateway verifies a signed event. PAID allows the restaurant to accept. |
| 3 | Open restaurant → Accept order → Mark food ready | ACCEPTED becomes READY. The API commits a dispatch event and returns. |
| 4 | Open rider view immediately → Accept offer within 30 seconds | The offer already holds capacity. Acceptance assigns the rider. The order remains READY until pickup. |
| 5 | Pick up food → Start simulated ride → Track as customer | The state becomes PICKED_UP. Watch the bike, remaining route, distance and ETA. Keep tab A open. |
| 6 | In tab B, select the same order under Live deliveries | Find the restaurant, customer and assigned rider. The map refreshes independently of Grafana. |
| 7 | Back in tab A, ask “Where is my order?” and “Why is it late?” | Compare the reply to the timeline and GPS. A healthy delivery may report NO_DELAY. |
| 8 | Rider → Confirm delivery after arrival | DELIVERED releases the slot. The active trip disappears. Find the ID in Admin → Platform → Order history. |
| 9 | Review tab C | Recent orders and deliveries increase. A rider can remain online until the last GPS fix expires. |

Do not run demo.ps1 to advance the browser order. That script creates its own fast API order. Browser role switching uses separate identities in the same session. A second customer tab can start another session.

## 4. Explain the map and AI

The browser simulates about 40 seconds of movement using the saved Kolkata route, typically one fix per second. The target rider-app cadence in the brief is five seconds. Scroll to Order support while the rider is moving. Look for **Groq** or **Verified fallback** beside the answer. The public demo defaults to fallback without a provider key. The Network response for /api/support/ask contains mode, facts, answer and delay.

- Location unavailable is a valid answer before assignment or after a heartbeat expires.
- PAYMENT_PENDING means payment has not succeeded. OFFER_TIMEOUT means a prior offer expired while the order still awaits a rider.
- RIDER_UNAVAILABLE can apply after 30 seconds waiting. RIDER_OFFLINE means an assigned rider lacks a current GPS fix.
- RESTAURANT_DELAY applies after 20 minutes in PLACED or ACCEPTED, DELIVERY_DELAY after 45 minutes in PICKED_UP. The implementation uses time since the order's last update.
- For a short delay demonstration, follow the request examples in [the API walkthrough](WALKTHROUGH.md). Pause after creation, before the payment command, and run the following in the same PowerShell session.

```powershell
Send-TomatoRequest 'support/ask' @{order_id=$id;question='Why is it late?'} $customer | ConvertTo-Json -Depth 5
```

Expect PAYMENT_PENDING. Continue with payment and compare the response. A strict live Groq check is available through `python -m tests.live_support` inside the isolated assessment API container. It creates and cancels a sandbox order and fails if either answer falls back.

## 5. Read Grafana accurately

Local Prometheus scrapes local metrics every 10 seconds and Render every 15 seconds. Grafana refreshes every 10 seconds. Allow roughly 25 seconds for a hosted change. The map is the better view for second-by-second movement.

| Panel | Meaning |
|---|---|
| Orders and delivered, last 5 min | Rolling five-minute counts. Selecting a 15-minute graph does not change the underlying five-minute calculation. |
| All time | Database counts for the selected source. Compare before and after. |
| Online riders / On the road | Fresh heartbeat versus a picked-up order. They may differ. |
| Waiting for rider | READY without an assigned rider. A short wait may fall between samples. |
| Mean / p95 assignment | READY to accepted assignment. A short time to first offer is a different metric. |
| GPS updates / tracking streams | Incoming location writes and open customer subscriptions. |
| Pending outbox / dead events | Work waiting for completion and events that exhausted retries. |
| Support answers | Responses grouped by provider mode. |
| API p95 | Time to response headers, excluding the lifetime of an open delivery stream. |

If values look wrong, match Environment to the website and select Storefront. Choose Tests and simulations for scripted orders. Check [Prometheus targets](http://127.0.0.1:9090/targets) and query `tomato_orders` in [Prometheus](http://127.0.0.1:9090/). Local monitoring must be running to collect history. Scrapes can keep the Render free service awake.

## 6. Read the code in this order

| File | Functions and responsibility |
|---|---|
| [frontend/src.jsx](../frontend/src.jsx) | App owns role, session and active order. go changes role, act wraps actions, poll refreshes data, send emits GPS, place submits checkout, action decides the next button. OrderList, Support and Admin display results. |
| [frontend/client.js](../frontend/client.js) | start creates demo actors. ensureShops and kitchen resolve restaurants. api sends authenticated requests. useTracking and connect read the SSE stream. money converts minor units. |
| [Storefront](../frontend/Storefront.jsx), [Menu](../frontend/Menu.jsx) | Browse restaurants, search dishes and keep a separate bag per restaurant. |
| [Map](../frontend/Map.jsx), [markers](../frontend/markers.jsx), [Fleet](../frontend/Fleet.jsx), [Platform](../frontend/Platform.jsx) | Draw routes and icons, refresh the fleet, sign in and page through orders. |
| [frontend/nginx.conf](../frontend/nginx.conf), [simulator/demo.py](../simulator/demo.py) | Local Nginx serves React. gateway forwards API calls and signs mock checkout server-side. demo_route supplies geometry. home serves the alternative demo. |
| [app/main.py](../app/main.py) | gateway sets request ID and source, limited enforces request windows. error, http_error and invalid standardize failures. health and ready probe the service. summary and metrics feed monitoring. dashboard, delays, admin_orders, admin_riders and live_deliveries serve operators. track, read_snapshot and stream implement SSE. |
| [app/core.py](../app/core.py) | flag parses switches. require rejects invalid conditions. transaction commits or rolls back. Store.run, one and all execute SQL. order checks ownership, event writes outbox work, public shapes API output. |
| [app/auth.py](../app/auth.py) | register, login, token, current, role and me implement JWT access. create provisions users and rider slots. actors is the flag-controlled evaluation hook. |
| [app/orders.py](../app/orders.py) | place handles retry keys. change and transition enforce rules. record saves progress. orders, get, timeline and dispatch_history read the result. |
| [app/payments.py](../app/payments.py) | webhook reads exact bytes. verify authenticates the timestamp and signature. process applies the event once. [simulator/payment.py](../simulator/payment.py) supplies signed test events. |
| [app/jobs.py](../app/jobs.py) | publish hands outbox IDs to Celery. consume guards repeated work and dispatches. sweep runs expiry checks. |
| [app/dispatch.py](../app/dispatch.py) | update accepts GPS. offers and availability report work. nearby ranks candidates. dispatch locks the order. reserve checks slots. compatible checks optional batching. accept claims the offer. expire frees timed-out slots. |
| [app/location.py](../app/location.py) | ping atomically updates Redis. distance uses the Haversine formula. snapshot joins current position, status, remaining distance and ETA. |
| [simulator/route.py](../simulator/route.py) | delta, length and blend handle geometry. remaining and itinerary use kolkata.json for the demo route. |
| [app/support.py](../app/support.py) | owned checks access. select chooses tools. get_order_status, get_payment_status, get_order_timeline, get_rider_location, get_delivery_eta and get_dispatch_status read facts. classify and classify_delay_reason derive the reason. ask assembles and records the response. |
| [app/create_admin.py](../app/create_admin.py) | main creates a local operator interactively. bootstrap can provision a missing hosted operator without overwriting an existing user. |
| [Migrations](../migrations/versions/) | initial.py creates tables, indexes and constraints. channels.py separates storefront and sandbox. Alembic runs revisions in order. |
| [docker-compose.yml](../docker-compose.yml), [setup.py](../setup.py) | Define local services, named volumes and optional profiles. Setup generates local secrets once. |
| [render.yaml](../render.yaml), [Dockerfile.render](../Dockerfile.render), [render_start.py](../render_start.py), [app/render_demo.py](../app/render_demo.py) | Define hosted resources, build React, migrate the database, run worker processes and serve the demo from the API origin. |
| [monitoring](../monitoring/) | prometheus.yml defines scrape targets. source.yml and provider.yml provision Grafana. dashboard.json defines filters and panel queries. |
| [simulator/run.py](../simulator/run.py), [tests](../tests/), [CI](../.github/workflows/ci.yml) | simulate drives synthetic traffic. test_flow covers the lifecycle. test_more covers races, repeated work and expiry. test_operations covers admin access and channels. test_unit covers helpers and model boundaries. CI runs backend checks. |

## 7. Demonstrate correctness without flooding the live site

Run the isolated commands in [the assessment report](../reports/ASSESSMENT.md). For quick targeted tests, define Invoke-TomatoAudit and start the assessment stack as shown there, then run these before stopping it.

```powershell
Invoke-TomatoAudit exec -T api pytest -q -p no:cacheprovider tests/test_more.py::test_capacity tests/test_more.py::test_repeated_message tests/test_more.py::test_expiry tests/test_more.py::test_gps_ordering
Invoke-TomatoAudit stop
```

The isolated stack has a separate database and is outside the two standard Grafana targets. Use the reports to show the local 300-order run, 100 riders, 49.40 seconds, zero duplicates and zero capacity violations. The p95 first-offer time was 15.78 seconds. With only 200 simultaneous slots, an order may wait for another delivery to finish. These measurements do not establish hosted throughput.

## 8. Stop safely

```powershell
docker compose --profile frontend --profile monitoring stop
```

This stops local collection and the demo while preserving the database. The public Render application is independent. Do not delete volumes during a rehearsal.
