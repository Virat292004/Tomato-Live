import json
import time
import math
from .core import cache, env, require, Point
from redis.exceptions import RedisError
from redis.asyncio import Redis
from simulator.route import remaining

live_cache = Redis.from_url(env("REDIS_URL"), socket_timeout=5, socket_connect_timeout=2)

class Ping(Point):
    timestamp: float | None = None


def ping_args(uid, p):
    now = time.time()
    stamp = getattr(p, "timestamp", None)
    if stamp is None:
        stamp = now
    ttl = int(env("RIDER_OFFLINE_SECONDS", "60"))
    require(now - ttl < stamp <= now + 2, 422, "Stale or future ping")
    value = json.dumps(dict(lat=p.lat, lng=p.lng, timestamp=stamp))
    return (
        """
 local last=redis.call('get',KEYS[1])
 if last and cjson.decode(last).timestamp>=tonumber(ARGV[1]) then return 0 end
 redis.call('geoadd','geo',ARGV[2],ARGV[3],ARGV[4])
 redis.call('set',KEYS[1],ARGV[5],'PX',ARGV[6])
 redis.call('publish',KEYS[1],ARGV[5])
 return 1
 """,
        1,
        "gps:" + uid,
        stamp,
        p.lng,
        p.lat,
        uid,
        value,
        max(1, int(1000 * (ttl + min(0, stamp - now)))),
    )


def ping(uid, p):
    args = ping_args(uid, p)
    require(cache.eval(*args), 409, "Out of order ping")
    return json.loads(args[-2])


async def live_ping(uid, p):
    args = ping_args(uid, p)
    require(await live_cache.eval(*args), 409, "Out of order ping")
    return args[-2]


def distance(a, b):
    x, y = map(math.radians, (a["lat"], b["lat"]))
    h = (
        math.sin((x - y) / 2) ** 2
        + math.cos(x)
        * math.cos(y)
        * math.sin(math.radians(a["lng"] - b["lng"]) / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(min(1, h)))


def snapshot(db, row):
    loc = None
    if row.rider_id and row.status in ("READY", "PICKED_UP"):
        try:
            loc = json.loads(cache.get("gps:" + row.rider_id) or "null")
        except RedisError:
            pass
    km = eta = 0 if row.status == "DELIVERED" else None
    if loc and row.delivery:
        if row.status == "READY":
            pickup = db.one("select lat,lng from users where id=%s", row.restaurant_id)
            road = remaining(pickup, row.delivery)
            km = distance(loc, pickup) + (
                road if road is not None else distance(pickup, row.delivery)
            )
        else:
            road = remaining(loc, row.delivery)
            km = road if road is not None else distance(loc, row.delivery)
        eta = math.ceil(km * 60 / float(env("SPEED_KMH", "22")))
        km = round(km, 3)
    return dict(
        id=row.id,
        order_id=row.id,
        total=row.total,
        status=row.status,
        payment_status=row.payment_status,
        rider_id=row.rider_id,
        location=loc,
        eta_minutes=eta,
        distance_km=km,
        updated_at=row.updated_at,
    )
