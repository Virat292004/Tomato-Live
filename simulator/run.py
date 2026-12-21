import argparse
import asyncio
import time
import json
import os
import random
import statistics
from pathlib import Path
from collections import Counter, defaultdict
import httpx
from payment import signed


async def simulate(args):
    start = time.monotonic()
    stats = Counter(
        dict.fromkeys(
            "created paid assigned delivered location_updates sse_updates duplicate_assignments capacity_violations payment_failures failures ignored".split(),
            0,
        )
    )
    latencies = []
    dispatch = []
    ready = {}
    assignments = {}
    active = defaultdict(set)
    seen = set()
    ignored = set()
    reassigned = set()
    near = dict(lat=22.5726, lng=88.3639)
    limit = asyncio.Semaphore(32)
    async with httpx.AsyncClient(
        base_url=os.getenv("API_URL", "http://localhost:8000") + "/api/", timeout=20
    ) as client:

        def auth(actor):
            return {"Authorization": "Bearer " + actor["token"]} if actor else {}

        async def request(path, actor=None, body=None, **kwargs):
            async with limit:
                before = time.monotonic()
                try:
                    response = await client.request(
                        "POST" if body is not None or kwargs else "GET",
                        path,
                        json=body,
                        headers=kwargs.pop("headers", auth(actor)),
                        **kwargs,
                    )
                    response.raise_for_status()
                    return response.json()
                except httpx.HTTPError as exc:
                    stats["failures"] += 1
                    if stats["failures"] < 5:
                        print(str(exc), flush=True)
                    if path == "payments/webhook":
                        stats["payment_failures"] += 1
                    return {}
                finally:
                    latencies.append((time.monotonic() - before) * 1000)

        actors = await request(
            "eval/actors",
            body=dict(
                near=near,
                riders=args.riders,
                customers=args.orders,
                restaurants=10,
                rider_capacity=2,
            ),
        )
        jobs = []

        async def watch(c, oid):
            try:
                async with client.stream(
                    "GET", f"orders/{oid}/track", headers=auth(c)
                ) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if line.startswith("data:"):
                            stats["sse_updates"] += 1
            except httpx.HTTPError:
                stats["failures"] += 1

        def status(actor, oid, state):
            return request(f"orders/{oid}/status", actor, dict(status=state))

        async def place(i, c):
            shop = actors["restaurants"][i % 10]
            order = await request(
                "orders",
                c,
                dict(
                    restaurant_id=shop["id"],
                    total=500,
                    delivery=dict(
                        lat=near["lat"] + random.uniform(-0.008, 0.008),
                        lng=near["lng"] + 0.005,
                    ),
                ),
            )
            if not order:
                return
            stats["created"] += 1
            oid = order["id"]
            if i < 5:
                jobs.append(asyncio.create_task(watch(c, oid)))
            if not await request("payments/webhook", **signed(oid, 500)):
                return
            stats["paid"] += 1
            if await status(shop, oid, "ACCEPTED"):
                ready[oid] = time.monotonic()
                await status(shop, oid, "READY")

        async def ride(r):
            uid = r["id"]
            prefix = "riders/" + uid
            point = near | {"lng": near["lng"] + random.uniform(-0.004, 0.004)}
            targets = {}
            last = 0
            while True:
                if time.monotonic() - last >= 5:
                    last = time.monotonic()
                    if await request(prefix + "/location", r, point):
                        stats["location_updates"] += 1
                for offer in (await request(prefix + "/offers", r)).get("offers", []):
                    key = offer["offer_id"]
                    oid = offer["order_id"]
                    if key in seen or oid not in ready:
                        continue
                    seen.add(key)
                    if random.random() < args.ignore:
                        stats["ignored"] += 1
                        ignored.add(oid)
                        continue
                    order = await request(prefix + "/offers/" + key + "/accept", r, {})
                    if not order:
                        continue
                    if oid in assignments:
                        stats["duplicate_assignments"] += 1
                    assignments[oid] = uid
                    reassigned.update({oid} & ignored)
                    active[uid].add(oid)
                    if len(active[uid]) > 2:
                        stats["capacity_violations"] += 1
                    stats["assigned"] += 1
                    dispatch.append(time.monotonic() - ready[oid])
                    targets[oid] = [near, order["delivery"]]
                if targets:
                    oid = next(iter(targets))
                    route = targets[oid]
                    destination = route[0]
                    point = {
                        k: v + max(-0.002, min(0.002, destination[k] - v))
                        for k, v in point.items()
                    }
                    if point == destination:
                        if await status(
                            r, oid, "PICKED_UP" if len(route) == 2 else "DELIVERED"
                        ):
                            route.pop(0)
                            if not route:
                                active[uid].remove(oid)
                                del targets[oid]
                                stats["delivered"] += 1
                await asyncio.sleep(1)

        jobs.extend(asyncio.create_task(ride(r)) for r in actors["riders"])
        jobs.extend(
            asyncio.create_task(place(i, c)) for i, c in enumerate(actors["customers"])
        )
        while (
            time.monotonic() - start < args.duration
            and stats["delivered"] < args.orders
        ):
            await asyncio.sleep(0.5)
        for job in jobs:
            job.cancel()
        for result in await asyncio.gather(*jobs, return_exceptions=True):
            if isinstance(result, Exception):
                raise result
    latencies.sort()
    report = dict(
        vars(args),
        **stats,
        confirmed_timeouts_and_reassignments=len(reassigned),
        pending=stats["created"] - stats["delivered"],
        seconds=round(time.monotonic() - start, 2),
        average_dispatch_seconds=statistics.mean(dispatch) if dispatch else None,
        latency_ms={
            str(p): round(latencies[int((len(latencies) - 1) * p / 100)], 2)
            for p in (50, 95, 99)
        },
    )
    print(json.dumps(report))
    base = Path(args.output)
    base.with_suffix(".json").write_text(json.dumps(report, indent=2))
    base.with_suffix(".md").write_text(
        "# HTTP simulation\n\n" + "\n".join(f"- {k} = {v}" for k, v in report.items())
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--orders", type=int, default=200)
    parser.add_argument("--riders", type=int, default=100)
    parser.add_argument("--duration", type=int, default=120)
    parser.add_argument("--ignore", type=float, default=0.01)
    parser.add_argument("--output", default="simulation")
    asyncio.run(simulate(parser.parse_args()))
