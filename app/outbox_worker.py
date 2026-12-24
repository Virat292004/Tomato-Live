"""Small Render instances use the PostgreSQL outbox itself as a durable queue."""
import logging
import time
from concurrent.futures import ThreadPoolExecutor

from psycopg.types.json import Jsonb
from .core import cache, env, flag, transaction
from .dispatch import dispatch, expire

DISPATCH = ("order.ready", "dispatch.retry", "offer.expired")


def reserve_batch(db, events):
    # Share each GEO lookup only within this short transaction, never across polls.
    locations = {}
    for e in events:
        locations.setdefault((e.lat, e.lng), e)
    pipe = cache.pipeline(transaction=False)
    for lat, lng in locations:
        pipe.geosearch("geo", longitude=lng, latitude=lat, unit="km", sort="ASC",
                       radius=float(env("DISPATCH_RADIUS_KM", "5")))
    ranked = dict(zip(locations, pipe.execute()))
    ids = list({uid for group in ranked.values() for uid in group})
    active = set()
    if ids:
        keys = ["gps:" + uid for uid in ids]
        active = {uid for uid, fix in zip(ids, cache.mget(keys)) if fix}
    groups = {str(i): [r for r in ranked[point] if r in active]
              for i, point in enumerate(locations)}
    indices = {p: str(i) for i, p in enumerate(locations)}
    db.run("""
        select dispatch_ranked(t.oid,
            array(select jsonb_array_elements_text((%s::jsonb)->t.g)),
            t.attempt,%s)
        from unnest(%s::text[], %s::text[], %s::int[]) as t(oid,g,attempt)
    """, Jsonb(groups), int(env("OFFER_TIMEOUT_SECONDS","30")),
        [e.order_id for e in events], [indices[e.lat,e.lng] for e in events],
        [e.attempt for e in events])


def claim():
    """Lock each queued event until assignment and acknowledgement commit."""
    standard = not flag("ENABLE_BATCHING") and not flag("ENABLE_SURGE")
    with transaction() as db:
        events = db.all("""
            select b.*,u.lat,u.lng from outbox b join orders o on b.order_id=o.id
            join users u on o.restaurant_id=u.id
            where b.done is null and not b.dead
            and b.event=any(%s::text[]) and b.due<=now()
            order by b.due,b.id limit %s for update of b,o skip locked
        """, list(DISPATCH), 16 if standard else 1)
        if not events:
            return False
        ids = [e.id for e in events]
        try:
            with db.conn.begin_nested():
                if standard:
                    reserve_batch(db, events)
                else:
                    dispatch(db, events[0])
        except Exception:
            logging.exception("Dispatch failed for events %s", ids)
            db.run("""update outbox set dead=failures>=5, failures=failures+1,
                      due=now()+power(2,least(failures,5))*interval '1 second'
                      where id=any(%s::bigint[])""", ids)
            return True
        db.run("update outbox set done=clock_timestamp() where id=any(%s::bigint[])", ids)
    pipe = cache.pipeline(transaction=False)
    for event in events:
        pipe.publish("order:" + event.order_id, event.event)
    pipe.execute()
    return True


def notify():
    # Snapshots are rebuilt from durable state. One wakeup per order is sufficient.
    with transaction() as db:
        rows = db.all("""
            select id,order_id,event from outbox where done is null and not dead
            and not (event=any(%s::text[])) and due<=now()
            order by due,id limit 128 for update skip locked
        """, list(DISPATCH))
        if not rows:
            return False
        pipe = cache.pipeline(transaction=False)
        for oid, name in {r.order_id: r.event for r in rows}.items():
            pipe.publish("order:" + oid, name)
        pipe.execute()
        db.run("update outbox set done=clock_timestamp() where id=any(%s::bigint[])",
               [r.id for r in rows])
    return True


def sweep():
    with transaction() as db:
        expire(db)


def loop(task, idle):
    while True:
        try:
            if not task():
                time.sleep(idle)
        except Exception:
            logging.exception("Worker loop failed: %s", task.__name__)
            time.sleep(1)


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=4) as pool:
        for delay in (0.25, 0.6, 1.0):
            pool.submit(loop, claim, delay)
        pool.submit(loop, notify, 0.35)
        loop(sweep, 1)
