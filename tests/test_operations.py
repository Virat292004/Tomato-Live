from app.main import admin_orders, admin_riders, delays, dashboard, live_deliveries


def test_operations_queries():
    user = {"role": "ADMIN"}
    data = dashboard(user)
    assert 0 <= data["online_occupied"] <= data["online_slots"] <= data["slots"]
    assert data["orders"] >= data["recent_orders"]
    assert isinstance(admin_riders(user), list)
    assert isinstance(admin_orders(user), list)
    assert isinstance(delays(user), list)
    assert len(admin_orders(user, limit=1)) <= 1
    assert all(
        o["status"] == "DELIVERED" for o in admin_orders(user, status="DELIVERED")
    )
    fleet = live_deliveries(user)
    assert all(o["status"] not in ("DELIVERED", "CANCELLED") for o in fleet["orders"])
    assert len(fleet["road"]) > 2


def test_live_requires_admin():
    from fastapi import HTTPException
    import pytest

    with pytest.raises(HTTPException) as exc:
        live_deliveries({"role": "CUSTOMER"})
    assert exc.value.status_code == 403


def test_channel_isolation():
    from tests.test_flow import client, headers
    from app.main import summary
    from app.core import transaction

    user = {"role": "ADMIN"}
    before = summary()["orders"]
    for storefront in (True, False):
        a = (
            client.post(
                "eval/actors",
                headers={"X-Tomato-Channel": "storefront" if storefront else "sandbox"},
                json={
                    "customers": 1,
                    "restaurants": 1,
                    "riders": 1,
                    "near": {"lat": 10, "lng": 10},
                },
            )
            .raise_for_status()
            .json()
        )
        actor = a["customers"][0]
        rid = a["riders"][0]["id"]
        oid = (
            client.post(
                "orders",
                headers=headers(actor),
                json={"restaurant_id": a["restaurants"][0]["id"], "total": 500},
            )
            .raise_for_status()
            .json()["id"]
        )
        try:
            assert summary()["orders"] == before + 1
            for scope in (True, False):
                fleet = live_deliveries(user, scope)
                assert (oid in {o["id"] for o in fleet["orders"]}) == (
                    scope == storefront
                )
                assert (rid in {r["rider_id"] for r in fleet["riders"]}) == (
                    scope == storefront
                )
                assert (
                    oid in {o["id"] for o in admin_orders(user, storefront=scope)}
                ) == (scope == storefront)
            with transaction() as db:
                assert (
                    db.one("select storefront from orders where id=%s", oid).storefront
                    == storefront
                )
        finally:
            client.post(
                f"orders/{oid}/status",
                headers=headers(actor),
                json={"status": "CANCELLED"},
            ).raise_for_status()
