# A 12-minute interview demo

Run from the project root in PowerShell. Start the local stack with evaluation enabled. Use an isolated stack without competing local riders. [Swagger](http://localhost:8000/docs) shows each request schema.

## Minutes 0–2 · Explain the boundary

A customer should not wait for a rider search to finish. Show the README diagram. FastAPI validates requests and exposes OpenAPI, then dispatches to a module in the same process. PostgreSQL handles financial and assignment invariants. Redis handles temporary positions. Celery runs the background work with RabbitMQ delivery and Beat scheduling. Point to `app/main.py`, `app/core.py` and `app/jobs.py`.

## Minutes 2–5 · Create and pay

```powershell
$api = 'http://127.0.0.1:8000/api'
function Send-TomatoRequest($path,$payload,$headers=@{}) {
  Invoke-RestMethod -Method Post -Uri "$api/$path" -Headers $headers -ContentType 'application/json' -Body ($payload | ConvertTo-Json -Depth 6 -Compress)
}
$point = @{lat=22.5726;lng=88.3639}
$actors = Send-TomatoRequest 'eval/actors' @{customers=1;restaurants=1;riders=1;rider_capacity=2;near=$point}
$customer = @{Authorization="Bearer $($actors.customers[0].token)"}
$shop = @{Authorization="Bearer $($actors.restaurants[0].token)"}
$r = $actors.riders[0]
$rider = @{Authorization="Bearer $($r.token)"}
$body = @{restaurant_id=$actors.restaurants[0].id;total=500;delivery=@{lat=22.58;lng=88.37}}
$key = $customer + @{'Idempotency-Key'=[guid]::NewGuid().ToString()}
$order = Send-TomatoRequest 'orders' $body $key
$id = $order.id
$order | Select-Object id,status,total
if ((Send-TomatoRequest 'orders' $body $key).id -ne $id) { throw 'Duplicate' }
docker compose exec -T api python simulator/payment.py $id 500
Send-TomatoRequest "orders/$id/status" @{status='ACCEPTED'} $shop
```

Show PLACED and total 500. Repeated keys resolve to one row. A changed total with that key gives 409. Before payment, restaurant acceptance gives 409. The payment client signs the exact bytes sent. The gateway checks the timestamp and signature before parsing. Unique event IDs stop replay. Show `orders.place` and `payments.verify`.

## Minutes 5–8 · Dispatch and capacity

```powershell
Send-TomatoRequest "riders/$($r.id)/location" $point $rider
Send-TomatoRequest "orders/$id/status" @{status='READY'} $shop
$offer = $null
for ($i=0; $i -lt 30 -and !$offer; $i++) {
  Start-Sleep -Milliseconds 500
  $offer = (Invoke-RestMethod "$api/riders/$($r.id)/offers" -Headers $rider).offers | Where-Object order_id -eq $id
}
if (!$offer) { throw 'Check the worker and competing riders' }
Send-TomatoRequest "riders/$($r.id)/offers/$($offer.offer_id)/accept" @{} $rider
```

Show the worker logs and `dispatch.reserve`. A PostgreSQL slot key holds either a reservation or an assignment. Duplicate deliveries cannot free a slot twice. A late rider cannot accept after 30 seconds. The sweep frees capacity and schedules another search. No available slot leaves the order waiting. A silent rider disappears from consideration after 60 seconds. Surge expands distance when demand exceeds nearby supply. Batching checks pickup and delivery separation before sharing a route.

## Minutes 8–10 · Live tracking and support

```powershell
Send-TomatoRequest "orders/$id/status" @{status='PICKED_UP'} $rider
Send-TomatoRequest "riders/$($r.id)/location" @{lat=22.576;lng=88.367} $rider
curl.exe -sN --max-time 3 -H "Authorization: $($customer.Authorization)" "$api/orders/$id/track"
Send-TomatoRequest 'support/ask' @{order_id=$id;question='Where is my order and how long until delivery?'} $customer
Send-TomatoRequest "orders/$id/status" @{status='DELIVERED'} $rider
Invoke-RestMethod "$api/orders/$id/timeline" -Headers $customer
```

The three-second curl timeout ends an intentionally open stream. Check the snapshot and ETA. Haversine distance divided by configured speed gives travel time. A GPS ping updates Redis without a database write. With a provider key, Groq chooses tools. Only verified tool outputs enter the answer. Without a key, show fallback mode. Missing GPS produces unavailable location. After delivery ETA is zero.

## Minutes 10–12 · Defend the design

Show the [repeat scenario](../reports/final300.json) and Grafana. Explain why the deadline is a maximum and accelerated travel is synthetic. Show `tests/test_more.py` for races and `tests/outage.py` for broker recovery. When a worker crashes before commit, its transaction rolls back. After commit a repeated task finds the done marker. Redis recovery needs fresh pings. For growth, split geographic indexes by city and partition historical records. Review [trade-offs](HLD.md) and [the lock diagram](LLD.md).

