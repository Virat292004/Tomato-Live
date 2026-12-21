"""Loopback-only demo client. All persistent changes go through the gateway."""

import os
import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import Response, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from simulator.payment import signed
from simulator.route import itinerary
from pathlib import Path
import json

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
base = "http://api:8000/api/"
created = set()


@app.get("/")
def home():
    page = Path("simulator/demo.html").read_text(encoding="utf-8")
    return Response(
        page.replace("__ITINERARY__", json.dumps(itinerary())),
        media_type="text/html",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/demo-route")
def demo_route():
    return itinerary()


@app.api_route("/api/{path:path}", methods=["GET", "POST"])
async def gateway(path: str, request: Request):
    if os.getenv("ENABLE_EVAL_ACTORS", "").lower() != "true":
        raise HTTPException(
            403, "Enable evaluation actors in .env and recreate the stack"
        )
    if request.headers.get("x-demo") != "1" or ".." in path:
        raise HTTPException(403, "Use the local demo page")
    headers = {
        k: v
        for k, v in request.headers.items()
        if k in ("authorization", "content-type", "idempotency-key")
    }
    url = base + path
    if request.headers.get("x-tomato-channel") == "storefront":
        headers["x-tomato-channel"] = "storefront"
    if path.endswith("/track") and request.method == "GET":

        async def events():
            async with httpx.AsyncClient(timeout=20) as client:
                async with client.stream("GET", url, headers=headers) as stream:
                    stream.raise_for_status()
                    async for data in stream.aiter_bytes():
                        yield data

        return StreamingResponse(events(), media_type="text/event-stream")
    async with httpx.AsyncClient(timeout=20) as client:
        if path == "pay" and request.method == "POST":
            oid = (await request.json())["id"]
            if oid not in created:
                raise HTTPException(403, "Only demo orders can be paid")
            order = await client.get(base + "orders/" + oid, headers=headers)
            if not order.is_success:
                raise HTTPException(403, "Order access denied")
            result = await client.post(
                base + "payments/webhook", **signed(oid, order.json()["total"])
            )
            if result.is_success:
                created.discard(oid)
        else:
            result = await client.request(
                request.method,
                url,
                params=request.query_params,
                content=await request.body(),
                headers=headers,
            )
            if path == "orders" and request.method == "POST" and result.is_success:
                created.add(result.json()["id"])
        return Response(
            result.content, result.status_code, media_type="application/json"
        )
