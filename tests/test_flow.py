import time
import os
from concurrent.futures import ThreadPoolExecutor
import httpx
from simulator.payment import signed
from app.core import transaction, cache

client = httpx.Client(
    base_url=os.getenv("API_URL", "http://localhost:8000") + "/api/", timeout=15
)


def headers(actor):
    return {"Authorization": "Bearer " + actor["token"]}


def race(fn, n=8):
    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(lambda i: fn(), range(n)))


def seed(lat, capacity=1):
    p = dict(lat=lat, lng=88)
    a = (
        client.post(
            "eval/actors",
            json=dict(
                riders=2, customers=2, restaurants=1, near=p, rider_capacity=capacity
            ),
        )
        .raise_for_status()
        .json()
    )
    return a["customers"], a["restaurants"][0], a["riders"], p


def change(actor, oid, status):
    return client.post(
        f"orders/{oid}/status", headers=headers(actor), json=dict(status=status)
    )


def pending(r):
    return (
        client.get("riders/" + r["id"] + "/offers", headers=headers(r))
        .raise_for_status()
        .json()["offers"]
    )


def wait_offer(r, timeout=12):
    for _ in range(timeout * 4):
        offers = pending(r)
        if offers:
            return offers[0]["offer_id"]
        time.sleep(0.25)
    raise AssertionError("Missing offer")


def accept(r, offer):
    return client.post(
        "riders/" + r["id"] + "/offers/" + offer + "/accept", headers=headers(r)
    )


def test_flow():
    customers, shop, riders, p = seed(31)
    c, other = customers
    r, offline = riders
    cache.delete("gps:" + offline["id"])
    h = headers(c) | {"Idempotency-Key": "test"}
    body = dict(restaurant_id=shop["id"], total=500, delivery=p)
    results = race(
        lambda: client.post("orders", headers=h, json=body).raise_for_status().json()
    )
    oid = results[0]["id"]
    assert all(
        o["id"] == oid and o["status"] == "PLACED" and o["total"] == 500
        for o in results
    )
    assert client.post("orders", headers=h, json=body | {"total": 1}).status_code == 409
    assert client.get("orders/" + oid, headers=headers(other)).status_code == 403
    assert change(shop, oid, "ACCEPTED").status_code == 409
    url = "payments/webhook"
    pay = signed(oid, 500)
    assert (
        client.post(url, **(pay | dict(content=pay["content"] + b" "))).status_code
        == 401
    )
    assert client.post(url, **signed(oid, 500, stamp=1)).status_code == 401
    assert client.post(url, **signed(oid, 1)).status_code == 409
    assert client.post(url, **signed("missing", 500)).status_code == 404
    assert (
        client.post(url, **signed(oid, 500, "payment.failed")).json()["payment_status"]
        == "FAILED"
    )
    assert (
        sorted(r.status_code for r in race(lambda: client.post(url, **pay)))
        == [200] + [409] * 7
    )
    assert change(shop, oid, "READY").status_code == 409
    for state in ("ACCEPTED", "READY"):
        change(shop, oid, state).raise_for_status()
    offer = wait_offer(r)
    assert accept(offline, offer).status_code == 404
    assert all(x.status_code == 200 for x in race(lambda: accept(r, offer)))
    with client.stream("GET", "orders/" + oid + "/track", headers=headers(c)) as stream:
        assert "text/event-stream" in stream.headers["content-type"]
        lines = stream.iter_lines()
        assert r["id"] in next(line for line in lines if line.startswith("data:"))
        change(r, oid, "PICKED_UP").raise_for_status()
        assert "PICKED_UP" in next(line for line in lines if line.startswith("data:"))
    assert sorted(
        x.status_code for x in race(lambda: change(r, oid, "DELIVERED"), 2)
    ) == [200, 409]
    with transaction() as db:
        assert (
            db.one(
                "select count(*) n from offers where order_id=%s and status='COMPLETED'",
                oid,
            ).n
            == 1
        )
    assert client.get("orders/" + oid, headers=headers(c)).json()["eta_minutes"] == 0
    cache.delete("gps:" + r["id"])
