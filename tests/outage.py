"""Run with python -m tests.outage while the local broker is stopped."""

import time
from .test_flow import seed, wait_offer, change
from .test_more import prepare
from app.core import transaction, cache

customers, shop, (rider, spare), point = seed(55)
cache.delete("gps:" + spare["id"])
oid = prepare(customers[0], shop)
with transaction() as db:
    assert db.one(
        "select id from outbox where order_id=%s and event='order.ready' and done is null",
        oid,
    )
print("READY committed while offline", flush=True)
for _ in range(18):
    from app.location import ping, Point

    ping(rider["id"], Point(**point))
    try:
        wait_offer(rider, 5)
        break
    except AssertionError:
        time.sleep(1)
else:
    raise AssertionError("No offer after restart")
change(customers[0], oid, "CANCELLED").raise_for_status()
cache.delete("gps:" + rider["id"])
print("Offer recovered")
