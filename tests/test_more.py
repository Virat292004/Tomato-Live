import time
from concurrent.futures import ThreadPoolExecutor
from .test_flow import seed, headers, client, change, accept, wait_offer, pending, race
from app.core import transaction, cache
from simulator.payment import signed


def prepare(c, shop):
    oid = (
        client.post(
            "orders", headers=headers(c), json=dict(restaurant_id=shop["id"], total=500)
        )
        .raise_for_status()
        .json()["id"]
    )
    client.post("payments/webhook", **signed(oid, 500)).raise_for_status()
    for state in ("ACCEPTED", "READY"):
        change(shop, oid, state).raise_for_status()
    return oid


def test_contract():
    paths = client.get("/../openapi.json").json()["paths"]
    for suffix in [
        "orders",
        "orders/{id}/status",
        "riders/{id}/location",
        "riders/{id}/offers/{offerId}/accept",
        "payments/webhook",
        "support/ask",
        "eval/actors",
    ]:
        assert "post" in paths["/api/" + suffix]
    for suffix in ["orders/{id}", "orders/{id}/track", "riders/{id}/offers"]:
        assert "get" in paths["/api/" + suffix]
    assert (
        paths["/api/payments/webhook"]["post"]["parameters"][0]["name"] == "X-Signature"
    )


def test_capacity():
    customers, shop, (r, other), p = seed(45, 2)
    cache.delete("gps:" + other["id"])
    c = customers[0]
    ids = race(lambda: prepare(c, shop), 20)
    wait_offer(r)
    time.sleep(2)
    offers = pending(r)
    assert len(offers) == 2
    with ThreadPoolExecutor(8) as pool:
        tasks = [pool.submit(accept, r, f["offer_id"]) for f in offers]
        tasks.extend(pool.submit(change, c, oid, "CANCELLED") for oid in ids)
        assert all(t.result().status_code in (200, 409) for t in tasks)
    with transaction() as db:
        assert not db.one(
            "select 1 from offers where order_id=any(%s) and status in ('PENDING','ACCEPTED')",
            ids,
        )
        assert (
            db.one(
                "select count(*) n from orders where id=any(%s) and status='CANCELLED'",
                ids,
            ).n
            == 20
        )
    cache.delete("gps:" + r["id"])


def test_expiry():
    customers, shop, (a, b), p = seed(40)
    client.post(
        "riders/" + b["id"] + "/location", headers=headers(b), json=p | {"lat": 40.01}
    ).raise_for_status()
    oid = prepare(customers[0], shop)
    offer = wait_offer(a)
    assert not pending(b)
    with transaction() as db:
        db.run("update offers set expires=now()-interval '1 second' where id=%s", offer)
    assert accept(a, offer).status_code == 409
    assert not pending(a)
    accept(b, wait_offer(b)).raise_for_status()
    change(customers[0], oid, "CANCELLED").raise_for_status()
    cache.delete("gps:" + a["id"], "gps:" + b["id"])


def test_support():
    (c, other), shop, _, _ = seed(50)
    oid = client.post(
        "orders", headers=headers(c), json=dict(restaurant_id=shop["id"], total=4)
    ).json()["id"]

    def ask(actor, key):
        return client.post(
            "support/ask",
            headers=headers(actor),
            json=dict(question="Where is my rider?", order_id=key),
        )

    assert ask(other, oid).status_code == 403
    assert ask(c, "missing").status_code == 404
    data = ask(c, oid).raise_for_status().json()
    assert data["delay"] == "PAYMENT_PENDING"
    assert data["facts"]["get_order_status"] == "PLACED"
    change(c, oid, "CANCELLED").raise_for_status()


def test_auth():
    import uuid

    credentials = dict(email=str(uuid.uuid4()) + "@demo.test", password="demo-password")
    client.post("auth/register", json=credentials).raise_for_status()
    login = client.post("auth/login", json=credentials).raise_for_status().json()
    assert client.get("auth/me", headers=headers(login)).json()["role"] == "CUSTOMER"
    assert client.get("admin/dashboard", headers=headers(login)).status_code == 403
    assert (
        client.get("auth/me", headers={"Authorization": "Bearer invalid"}).status_code
        == 401
    )


def test_repeated_message():
    from app.jobs import consume

    customers, shop, (a, b), p = seed(52)
    cache.delete("gps:" + b["id"])
    oid = prepare(customers[0], shop)
    with transaction() as db:
        event = db.one(
            "select id from outbox where order_id=%s and event='order.ready'", oid
        )
    race(lambda: consume.delay(event.id))
    wait_offer(a)
    time.sleep(0.5)
    with transaction() as db:
        assert db.one("select count(*) n from offers where order_id=%s", oid).n == 1
    change(customers[0], oid, "CANCELLED").raise_for_status()
    cache.delete("gps:" + a["id"])


def test_rate_limit():
    from app.main import limited
    from types import SimpleNamespace
    import uuid

    req = SimpleNamespace(
        client=None,
        url=SimpleNamespace(path="/api/support/ask"),
        method="POST",
        headers={"authorization": str(uuid.uuid4())},
    )
    assert sum(limited(req) for _ in range(61)) == 1


def test_surge(monkeypatch):
    from app.dispatch import reserve

    monkeypatch.setenv("ENABLE_SURGE", "true")
    monkeypatch.setenv("DISPATCH_RADIUS_KM", "5")
    customers, shop, (a, b), p = seed(60)
    cache.delete("gps:" + b["id"])
    client.post(
        "riders/" + a["id"] + "/location", headers=headers(a), json=p | {"lat": 60.051}
    ).raise_for_status()
    oid = prepare(customers[0], shop)
    try:
        with transaction() as db:
            order = db.one(
                "select o.*,u.lat,u.lng from orders o join users u on u.id=o.restaurant_id where o.id=%s for update of o",
                oid,
            )
            assert not reserve(db, order, 0)
            assert reserve(db, order, 1)
        assert pending(a)[0]["order_id"] == oid
    finally:
        change(customers[0], oid, "CANCELLED").raise_for_status()
        cache.delete("gps:" + a["id"], "surge_radius")


def test_gps_ordering():
    (c, _), shop, (a, b), p = seed(62)
    path = "riders/" + a["id"] + "/location"
    assert client.post(path, headers=headers(b), json=p).status_code == 403
    assert (
        client.post(
            path, headers=headers(a), json=p | {"timestamp": time.time() - 10}
        ).status_code
        == 409
    )
    assert (
        client.post(path, headers=headers(a), json=p | {"lng": 181}).status_code == 422
    )
    cache.delete("gps:" + a["id"], "gps:" + b["id"])
