# Tomato Live · Local assessment, 21 December 2026

The isolated tomato-audit Compose project used PostgreSQL, Redis, RabbitMQ, a separate Celery worker, publisher, Beat and API. The regular storefront database was not used. Alembic reported 002 (head). Readiness passed and Swagger returned 200. Ruff passed. Pytest passed 20 tests in 9.85 s.

## Local results

| Area | Evidence |
|---|---|
| API contract | Required paths and verbs present. Verified exact actor keys, counts, JWT identities, zero riders, capacity and actionable offers. Orders include id, status and total. |
| M1 | Customer, restaurant, rider and admin JWT checks passed. A temporary audit admin accessed the five protected routes and was then disabled. Public admin registration was rejected. Checked matching error envelopes and correlation headers for 401, 403, 404, 409, 422 and 429. |
| M2 | Concurrent duplicate creations returned one order. Key reuse with changed total returned 409. Tested unpaid acceptance, illegal transitions, cancellation races, cancellation after pickup and double delivery. |
| M3 | GPS ingestion, validation, ownership, ordering, closest fresh rider, exclusion of a silent rider and recovery passed. The API reported offline after 60.02 s on a real clock. |
| M4 / G1 | Verified READY and an unfinished outbox row with the worker stopped and no offer. Cancelled that order and restarted the worker. Checked duplicate queue messages and twenty orders competing for two slots. Offer expiry interval was 29.999999 s. The second rider received the offer 30.98 s after starting the READY request. Late acceptance returned 409. |
| M5 | Owner-only SSE, status and position updates passed. ETA changed from 13 to 4 minutes with a new GPS fix and became zero on delivery. |
| M6 | Used the required evaluator secret in the isolated stack. An independently signed, indented JSON body succeeded. A byte change returned 401 and replay returned 409. Eight concurrent identical events yielded one success. |
| M7 | Passed live Groq verification with openai/gpt-oss-20b. Both questions returned mode=groq through /api/support/ask on an isolated PLACED order with PAYMENT_PENDING and no GPS fix. The main API selected get_rider_location and classify_delay_reason respectively. Separate fallback tests verified active trip coordinates, OFFER_TIMEOUT, ownership and missing orders. |
| Bonus | Real API throttled support request 61 with 429. On a separate worker run with both optional flags enabled, one rider held two compatible orders in distinct slots, an incompatible second order was skipped, and a rider around 5.67 km away received an offer after radius expansion to 6 km. Both optional flags returned to false. |

## Simulator and database cross-check

| Measure | [300 orders](audit300.json) | [200 orders](audit200.json) |
|---|---:|---:|
| Riders / capacity per rider | 100 / 2 | 100 / 2 |
| Completed within 120 seconds | 300 | 200 |
| Elapsed seconds | 49.40 | 60.58 |
| Duplicate assignments / capacity violations | 0 / 0 | 0 / 0 |
| HTTP failures / payment failures | 0 / 0 | 0 / 0 |
| Ignored offers subsequently reassigned | 2 | 0 |
| GPS writes / sampled SSE snapshots | 816 / 41 | 773 / 48 |
| HTTP p95 milliseconds | 420.17 | 999.19 |
| Mean READY to first offer, seconds | 4.574 | 0.446 |
| P95 READY to first offer, seconds | 15.782 | 1.219 |
| Mean READY to accepted assignment, seconds | 8.175 | 8.052 |

PostgreSQL recorded exactly one completed offer for each of the first 500 orders in the fresh audit database. After the backend checks there were no active reservations, duplicate accepted/completed orders or unfinished outbox events. Database times start at the committed workflow's READY timestamp. The JSON client's dispatch timer starts before sending READY and includes client scheduling, HTTP latency and polling.

With 100 riders and two slots each, only 200 orders can be held simultaneously. Longer waits occurred in the 300-order burst. This is a local accelerated simulator with five sampled streams, not the evaluator's private harness or a full-day test at 50,000 orders. The 120 seconds is a deadline, and the simulator stops early when every order is delivered.

## Repeat locally

Use a separate project from the storefront. Stop tomato-check first if it occupies the assessment ports. Keep the provided evaluator secret in the isolated assessment override only.

```powershell
function Invoke-TomatoAudit {
  docker compose -p tomato-audit -f docker-compose.yml -f compose.test.yml -f compose.assessment.yml --profile frontend @args
}
Invoke-TomatoAudit up -d --build --wait
Invoke-TomatoAudit exec -T api python simulator/run.py --orders 300 --riders 100 --duration 120 --output /tmp/audit300
Start-Sleep 62
Invoke-TomatoAudit exec -T api python simulator/run.py --orders 200 --riders 100 --duration 120 --output /tmp/audit200
Invoke-TomatoAudit exec -T api pytest -q -p no:cacheprovider
Invoke-TomatoAudit exec -T api ruff check --no-cache .
Invoke-TomatoAudit stop
```

The real-clock, independent signature, live throttling, worker stop and live bonus checks were additional one-off probes. Run `python -m tests.live_support` inside the isolated assessment API container with Groq configured to repeat the live check. GitHub, public deployment and external CI are outside this local verification.

Optional frontend verification passed 5 of 5 Edge tests in 1.4 minutes. Full delivery, mobile cancellation, login gating, search and separate bags ran in the isolated stack. The fleet UI test used fixture responses.
