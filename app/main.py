import asyncio
from redis.asyncio import Redis
import time
import json
import logging
import uuid
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.concurrency import run_in_threadpool
from prometheus_client import (
    Histogram,
    Gauge,
    Counter,
    generate_latest,
    CONTENT_TYPE_LATEST,
)
from redis.exceptions import RedisError
from . import auth, orders, payments, dispatch, support
from .core import transaction, cache, flag, env, require
from .jobs import queue
from .location import live_cache, snapshot

app = FastAPI(title="Tomato Live", version="1.0")
for module in (auth, orders, payments, dispatch, support):
    app.include_router(module.router)
latency = Histogram(
    "http_seconds", "Gateway latency to headers", ["route", "status", "channel"]
)
streams = Gauge("tracking_connections", "Open streams", ["channel"])
errors = Counter("gateway_errors", "Errors", ["route", "status", "channel"])


def error(req, status, message, details=None):
    return JSONResponse(
        {
            "error": dict(
                code=str(message).upper().replace(" ", "_"),
                message=message,
                details=details or {},
                request_id=req.state.id,
            )
        },
        status_code=status,
    )


@app.exception_handler(HTTPException)
async def http_error(req, exc):
    return error(req, exc.status_code, exc.detail)


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    return error(
        req,
        422,
        "Validation failed",
        [dict(field=e["loc"], message=e["msg"]) for e in exc.errors()],
    )


limits = {
    "login": 30,
    "register": 30,
    "orders": 600,
    "location": 600,
    "ask": 60,
    "actors": 20,
}


def limit_rule(req):
    name = req.url.path.split("/")[-1]
    if req.method != "POST" or name not in limits or not flag("ENABLE_RATE_LIMITING"):
        return None
    identity = req.client.host if req.client else "unknown"
    if name in ("orders", "location", "ask"):
        import hashlib

        identity += hashlib.sha256(
            req.headers.get("authorization", "").encode()
        ).hexdigest()
    key = f"limit:{identity}:{name}:{int(time.time()) // 60}"
    return key, int(env("LIMIT_" + name.upper(), str(limits[name])))


def limited(req):
    rule = limit_rule(req)
    if not rule:
        return False
    key, limit = rule
    return cache.pipeline().incr(key).expire(key, 65).execute()[0] > limit


async def over_limit(req):
    rule = limit_rule(req)
    if not rule:
        return False
    key, limit = rule
    result = await live_cache.pipeline().incr(key).expire(key, 65).execute()
    return result[0] > limit


class Gateway:
    """Record headers without creating a streaming proxy task per request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        req = Request(scope)
        req.state.id = uuid.uuid4().hex
        if getattr(req.app.state, "hosted_demo", False):
            req.state.storefront = (req.headers.get("x-demo") == "1"
                                    and req.headers.get("x-automation") != "1")
        else:
            req.state.storefront = req.headers.get("x-tomato-channel") == "storefront"
        channel = "storefront" if req.state.storefront else "sandbox"
        start = time.monotonic()
        started = False

        async def respond(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                route = getattr(scope.get("route"), "path", "other")
                status = str(message["status"])
                latency.labels(route, status, channel).observe(time.monotonic() - start)
                if message["status"] >= 400:
                    errors.labels(route, status, channel).inc()
                message["headers"] = list(message.get("headers", [])) + [
                    (b"x-request-id", req.state.id.encode())
                ]
                if message["status"] >= 400 or not flag("RENDER_OUTBOX_WORKER"):
                    print(json.dumps(dict(route=route, status=status, request_id=req.state.id)), flush=True)
            await send(message)

        try:
            if (req.method == "POST" and scope["path"].rsplit("/", 1)[-1] in limits
                    and await over_limit(req)):
                return await error(req, 429, "Rate limit exceeded")(scope, receive, respond)
            await self.app(scope, receive, respond)
        except Exception as exc:
            if started:
                raise
            logging.exception("Request failed %s", req.state.id)
            response = (error(req, 503, "Cache unavailable") if isinstance(exc, RedisError)
                        else error(req, 500, "Internal error"))
            await response(scope, receive, respond)


app.add_middleware(Gateway)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/health/ready")
def ready():
    try:
        with transaction() as db:
            db.run("select id from orders limit 1")
        cache.ping()
        if not flag("RENDER_OUTBOX_WORKER"):
            with queue.connection_for_read(connect_timeout=2) as conn:
                conn.ensure_connection(max_retries=0)
    except Exception:
        require(False, 503, "Dependencies unavailable")
    return health()


def summary(storefront=True):
    with transaction() as db:
        values = dict(
            db.one(
                """select count(*) orders,count(*) filter(where status='DELIVERED') delivered,
    count(*) filter(where status='READY' and rider_id is null) waiting,
    coalesce(avg(extract(epoch from assigned_at-ready_at)),0) dispatch_seconds,
    count(*) filter(where payment_status='PAID') paid from orders where storefront=%s""",
                storefront,
            )
        )
        values.update(
            db.one(
                """select count(*) offers,count(*) filter(where status='EXPIRED') expired,
    count(*) filter(where status='ACCEPTED') active,count(*) filter(where status='COMPLETED' or status='ACCEPTED') accepted from offers where order_id in (select id from orders where storefront=%s)""",
                storefront,
            )
        )
        values["slots"] = db.one(
            "select count(*) n from slots s join users u on u.id=s.rider_id where u.storefront=%s",
            storefront,
        ).n
        values["dead"] = db.one(
            "select count(*) n from outbox b join orders o on o.id=b.order_id where dead and o.storefront=%s",
            storefront,
        ).n
        values["pending_events"] = db.one(
            "select count(*) n from outbox b join orders o on o.id=b.order_id where done is null and not dead and o.storefront=%s",
            storefront,
        ).n
        for row in db.all(
            "select status,count(*) n from orders where storefront=%s group by status",
            storefront,
        ):
            values["orders_" + row.status.lower()] = row.n
    live = [key[4:] for key in cache.scan_iter("gps:*")]

    with transaction() as db:
        values.update(
            db.one(
                """
            select count(*) online_slots, count(f.id) online_occupied,count(distinct s.rider_id) riders
            from slots s left join offers f on (f.rider_id,f.slot)=(s.rider_id,s.slot)
            and f.status in ('PENDING','ACCEPTED') join users u on u.id=s.rider_id where u.storefront=%s and s.rider_id=any(%s::text[])
        """,
                storefront,
                live,
            )
        )
        values.update(
            db.one(
                """
            select count(*) filter(where created_at>now()-interval '5 minutes') recent_orders,
            count(*) filter(where status='DELIVERED' and updated_at>now()-interval '5 minutes') recent_delivered,
            count(*) filter(where payment_status='FAILED') payment_failed,
            count(*) filter(where payment_status='PENDING') payment_pending,
            percentile_cont(0.95) within group(order by extract(epoch from assigned_at-ready_at)) dispatch_p95
            from orders where storefront=%s
        """,
                storefront,
            )
        )
        if values["dispatch_p95"] is None:
            del values["dispatch_p95"]
    values["radius"] = float(
        cache.get(f"surge_radius:{storefront}") or env("DISPATCH_RADIUS_KM", "5")
    )
    return values


@app.get("/metrics")
def metrics():
    values = summary()
    sandbox = summary(False)
    # Redis removes a list when its last task is consumed. An empty queue
    # therefore fails a passive AMQP declaration, but LLEN correctly returns 0.
    if flag("RENDER_OUTBOX_WORKER"):
        depth = values["pending_events"] + sandbox["pending_events"]
    elif env("CELERY_BROKER_URL", "").startswith(("redis://", "rediss://")):
        depth = cache.llen("celery")
    else:
        with queue.connection_for_read() as conn:
            depth = conn.default_channel.queue_declare(
                queue="celery", passive=True
            ).message_count
    return Response(
        generate_latest()
        + f"tomato_queue {depth}\n".encode()
        + "".join(
            f'tomato_{k}{{channel="{name}"}} {v}\n'
            for name, group in [("storefront", values), ("sandbox", sandbox)]
            for k, v in group.items()
        ).encode(),
        media_type=CONTENT_TYPE_LATEST,
    )


@app.get("/api/admin/dashboard")
def dashboard(user: auth.User, storefront: bool = True):
    auth.role(user, "ADMIN")
    return summary(storefront)


@app.get("/api/admin/delays")
def delays(user: auth.User, storefront: bool = True):
    auth.role(user, "ADMIN")
    with transaction() as db:
        return [
            dict(r)
            for r in db.all(
                "select s.* from support s join orders o on o.id=s.order_id where o.storefront=%s order by s.stamp desc limit 100",
                storefront,
            )
        ]


def read_snapshot(id, user):
    with transaction() as db:
        return snapshot(db, db.order(id, user))


async def stream(id, user, initial, channel):
    with streams.labels(channel).track_inprogress():
        data = initial
        while True:
            yield "event: snapshot\ndata: " + json.dumps(data, default=str) + "\n\n"
            if data["status"] in ("CANCELLED", "DELIVERED"):
                return
            try:
                async with (
                    Redis.from_url(env("REDIS_URL"), socket_connect_timeout=2) as live,
                    live.pubsub(ignore_subscribe_messages=True) as bus,
                ):
                    topics = ["order:" + id]
                    if data["rider_id"]:
                        topics.append("gps:" + data["rider_id"])
                    await bus.subscribe(*topics)
                    last = time.monotonic()
                    while True:
                        new = await run_in_threadpool(read_snapshot, id, user)
                        if new != data:
                            data = new
                            break
                        if time.monotonic() - last >= 12:
                            yield ": heartbeat\n\n"
                            last = time.monotonic()
                        await bus.get_message(timeout=2)
                        yield ": tick\n\n"
            except RedisError:
                await asyncio.sleep(1)
                data = await run_in_threadpool(read_snapshot, id, user)


@app.get(
    "/api/orders/{id}/track", responses={200: {"content": {"text/event-stream": {}}}}
)
def track(id: str, user: auth.User, request: Request):
    auth.role(user, "CUSTOMER")
    return StreamingResponse(
        stream(
            id,
            user,
            read_snapshot(id, user),
            "storefront" if request.state.storefront else "sandbox",
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/admin/orders")
def admin_orders(
    user: auth.User,
    offset: int = 0,
    limit: int = 500,
    status: str | None = None,
    storefront: bool = True,
):
    auth.role(user, "ADMIN")
    require(offset >= 0 and 1 <= limit <= 500, 422, "Invalid page")
    with transaction() as db:
        return [
            dict(r)
            for r in db.all(
                """select id,status,total,rider_id,restaurant_id,payment_status,ready_at,assigned_at,created_at
                   from orders where storefront=%s and (%s::text is null or status=%s)
                   order by created_at desc,id desc limit %s offset %s""",
                storefront,
                status,
                status,
                limit,
                offset,
            )
        ]


@app.get("/api/admin/riders")
def admin_riders(user: auth.User, online_only: bool = False, storefront: bool = True):
    auth.role(user, "ADMIN")
    live = [key[4:] for key in cache.scan_iter("gps:*")]
    with transaction() as db:
        riders = db.all(
            """select s.rider_id,count(*) capacity,count(f.id) occupied from slots s left join offers f on f.rider_id=s.rider_id and f.slot=s.slot and f.status in ('PENDING','ACCEPTED')
            join users u on u.id=s.rider_id where u.storefront=%s and (not %s or s.rider_id=any(%s::text[]))
            group by s.rider_id order by (s.rider_id=any(%s::text[])) desc, s.rider_id limit %s""",
            storefront,
            online_only,
            live,
            live,
            None if online_only else 500,
        )
    points = cache.mget(["gps:" + r.rider_id for r in riders]) if riders else []
    return [
        dict(r, location=json.loads(point or "null"))
        for r, point in zip(riders, points)
    ]


@app.get("/api/admin/live")
def live_deliveries(user: auth.User, storefront: bool = True):
    auth.role(user, "ADMIN")
    from simulator.route import ROAD

    with transaction() as db:
        orders = db.all(
            """select o.id,o.status,o.total,o.rider_id,o.delivery,u.lat,u.lng
            from orders o join users u on u.id=o.restaurant_id
            where o.storefront=%s and o.status in ('PLACED','ACCEPTED','READY','PICKED_UP')
            order by o.created_at desc""",
            storefront,
        )
    return {
        "orders": [dict(row) for row in orders],
        "riders": admin_riders(user, True, storefront),
        "road": ROAD,
    }
