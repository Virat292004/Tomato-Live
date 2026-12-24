"""Evaluation-only entry point. Serve the built storefront and mock provider."""
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.auth import User, role
from app.core import cache, env, flag, require, transaction
from app.main import app
from app.payments import process, verify
from simulator.payment import signed
from simulator.route import itinerary


@app.middleware("http")
async def channel(request: Request, call_next):
    if (request.method == "POST" and not env("TOMATO_DATABASE_URL")
            and await run_in_threadpool(cache.exists, "tomato:cutover")):
        return JSONResponse({"error": {"message": "Database transfer in progress. Retry shortly."}},
                            status_code=503, headers={"Retry-After": "30"})
    if request.headers.get("x-demo") == "1" and request.headers.get("x-automation") != "1":
        request.scope["headers"] = [
            pair for pair in request.scope["headers"] if pair[0] != b"x-tomato-channel"
        ] + [(b"x-tomato-channel", b"storefront")]
    return await call_next(request)


@app.get("/api/demo-route", include_in_schema=False)
def route():
    return itinerary()


class Checkout(BaseModel):
    id: str


@app.post("/api/pay", include_in_schema=False)
def pay(body: Checkout, user: User, request: Request):
    require(flag("ENABLE_EVAL_ACTORS") and request.headers.get("x-demo") == "1", 403, "Demo only")
    role(user, "CUSTOMER")
    with transaction() as db:
        order = db.order(body.id, user)
        require(order.storefront or request.headers.get("x-automation") == "1", 403, "Demo orders only")
    event = signed(order.id, order.total)
    return process(verify(event["content"], event["headers"]["X-Signature"]))


app.mount("/", StaticFiles(directory="public", html=True), name="storefront")
