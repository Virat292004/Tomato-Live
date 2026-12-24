from fastapi import APIRouter, Depends
from .auth import User, role, subject
from fastapi.responses import Response
from .fastdb import fetch, order_result
from .core import transaction, cache, env, flag, require
from .location import live_ping, Ping, distance

router = APIRouter(prefix="/api/riders/{id}")


@router.post("/location")
async def update(id: str, body: Ping, user: User):
    role(user, "RIDER", id)
    return Response(await live_ping(id, body), media_type="application/json")


@router.get("/offers")
async def offers(id: str, uid: str = Depends(subject)):
    # Check the authenticated, enabled rider in the same query as the poll.
    row = await fetch("""
        select role, (select json_build_object('offers',coalesce(json_agg(
            json_build_object('offer_id',id,'order_id',order_id)), '[]'::json))
        from offers where rider_id=$1 and status='PENDING' and expires>clock_timestamp())
        from users where id=$1 and enabled
    """, uid)
    require(row, 401, "Inactive account")
    require(uid == id and row["role"] == "RIDER", 403, "Forbidden")
    return Response(row[1], media_type="application/json")


@router.get("/availability")
def availability(id: str, user: User):
    role(user, "RIDER", id)
    with transaction() as db:
        rows = db.all(
            """
            select id offer_id,order_id,expires,
            greatest(0,extract(epoch from expires-clock_timestamp())) seconds_left
            from offers where rider_id=%s and status='PENDING' and expires>clock_timestamp()
        """,
            id,
        )
        return {
            "online": bool(cache.exists("gps:" + id)),
            "offers": [dict(row) for row in rows],
        }


@router.post("/offers/{offerId}/accept")
async def accept(id: str, offerId: str, uid: str = Depends(subject)):
    require(uid == id, 403, "Forbidden")
    return await order_result(
        """select case when role='RIDER' then take_offer($1,$2) end
           from users where id=$1 and enabled""", uid, offerId
    )


def compatible(a, b):
    if not a.delivery or not b.delivery or b.status != "READY":
        return False
    detour = distance(a, b) + distance(a.delivery, b.delivery)
    return (
        distance(a, b) < 0.5
        and detour <= float(env("MAX_DETOUR_KM", "1.5"))
        and detour * 60 / float(env("SPEED_KMH", "22")) <= 5
    )


def reserve(db, order, attempt):
    radius = float(env("DISPATCH_RADIUS_KM", "5"))
    if flag("ENABLE_SURGE"):
        demand = db.one(
            """select count(*) n,avg(extract(epoch from now()-ready_at)) age from orders o join users u on u.id=o.restaurant_id where o.storefront=%s and status='READY' and rider_id is null and abs(u.lat-%s)<0.05 and abs(u.lng-%s)<0.05""",
            order.storefront,
            order.lat,
            order.lng,
        )
        supply = db.one(
            """select count(*) n from slots s join users u on u.id=s.rider_id where u.storefront=%s and rider_id=any(%s::text[]) and not exists(select 1 from offers f where (s.rider_id,s.slot)=(f.rider_id,f.slot) and status in ('PENDING','ACCEPTED'))""",
            order.storefront,
            nearby(order, radius),
        )
        if demand.n > supply.n:
            radius += min(5, attempt + int(demand.age or 0) // 30)
        cache.set(f"surge_radius:{order.storefront}", radius, ex=60)
    ids = nearby(order, radius)
    if not ids:
        return
    if not flag("ENABLE_BATCHING"):
        # Claim only the first eligible, unlocked rider. The unique indexes
        # arbitrate a slot that changed between the snapshot and this insert.
        selected = db.one("""
            select u.id,s.slot from unnest(%s::text[]) with ordinality c(id,pos)
            join users u on u.id=c.id join slots s on s.rider_id=u.id
            where u.enabled and u.storefront=%s
            and not exists(select 1 from offers f where f.rider_id=s.rider_id
                and f.slot=s.slot and f.status in ('PENDING','ACCEPTED'))
            and not exists(select 1 from offers where order_id=%s and rider_id=u.id
                and status='EXPIRED' and expires>now()-interval '60 seconds')
            order by pos,s.slot limit 1 for no key update of u skip locked
        """, ids, order.storefront, order.id)
        if not selected or not cache.exists("gps:" + selected.id):
            return False
        return bool(db.one("""
            with reserved as (
                insert into offers(order_id,rider_id,slot,expires)
                values(%s,%s,%s,clock_timestamp()+%s*interval '1 second')
                on conflict do nothing returning order_id
            )
            insert into outbox(order_id,event)
            select order_id,'offer.created' from reserved returning id
        """, order.id, selected.id, selected.slot, int(env("OFFER_TIMEOUT_SECONDS", "30"))))
    candidates = db.all(
        """select u.id from unnest(%s::text[]) with ordinality as c(id,pos)
 join users u on u.id=c.id where u.enabled and u.storefront=%s and exists(select 1 from slots s where s.rider_id=u.id and not exists(
 select 1 from offers f where f.rider_id=u.id and f.slot=s.slot and status in ('PENDING','ACCEPTED')))
 and not exists(select 1 from offers where order_id=%s and rider_id=u.id and status='EXPIRED' and expires>now()-interval '60 seconds')
 order by pos""",
        ids,
        order.storefront,
        order.id,
    )
    for candidate in candidates:
        uid = candidate.id
        if not db.one(
            "select id from users where id=%s for no key update skip locked", uid
        ):
            continue
        slot = db.one(
            """select slot from slots s where rider_id=%s and not exists(
    select 1 from offers f where f.rider_id=s.rider_id and f.slot=s.slot and status in ('PENDING','ACCEPTED')) limit 1""",
            uid,
        )
        if not slot or not cache.exists("gps:" + uid):
            continue
        if flag("ENABLE_BATCHING"):
            active = db.all(
                """select o.*,u.lat,u.lng from offers f join orders o on o.id=f.order_id join users u on u.id=o.restaurant_id where f.rider_id=%s and f.status in ('PENDING','ACCEPTED')""",
                uid,
            )
            if len(active) > 1 or (active and not compatible(order, active[0])):
                continue
        db.run(
            "insert into offers(order_id,rider_id,slot,expires) values(%s,%s,%s,clock_timestamp()+%s*interval '1 second')",
            order.id,
            uid,
            slot.slot,
            int(env("OFFER_TIMEOUT_SECONDS", "30")),
        )
        db.event(order.id, "offer.created")
        return True


def nearby(order, radius):
    ids = cache.geosearch(
        "geo",
        longitude=order.lng,
        latitude=order.lat,
        radius=radius,
        unit="km",
        sort="ASC",
    )
    return (
        [uid for uid, value in zip(ids, cache.mget(["gps:" + i for i in ids])) if value]
        if ids
        else []
    )


def dispatch(db, event):
    order = db.one(
        """select o.*,u.lat,u.lng from orders o join users u on u.id=o.restaurant_id where o.id=%s for update of o""",
        event.order_id,
    )
    if order.status != "READY" or order.rider_id:
        return
    if db.one("select id from offers where order_id=%s and status='PENDING'", order.id):
        return
    if not reserve(db, order, event.attempt):
        db.event(
            order.id,
            "dispatch.retry",
            min(2 ** min(event.attempt, 4), 10),
            event.attempt + 1,
        )


def expire(db):
    for row in db.all(
        """select o.id from orders o join offers f on o.id=f.order_id where f.status='PENDING' and expires<=clock_timestamp() order by expires limit 100 for update of o skip locked"""
    ):
        if db.one(
            "update offers set status='EXPIRED' where order_id=%s and status='PENDING' and expires<=clock_timestamp() returning id",
            row.id,
        ):
            db.event(row.id, "offer.expired")
