"""Evaluation-only entry point. Serve the built storefront and mock provider."""
from fastapi import Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.auth import User, role
from app.core import flag, require
from app.main import app
from app.payments import process, verify
from simulator.payment import signed
from simulator.route import itinerary


app.state.hosted_demo = True


@app.get("/api/demo-route", include_in_schema=False)
def route():
    return itinerary()


class Checkout(BaseModel):
    id: str


@app.post("/api/pay", include_in_schema=False)
async def pay(body: Checkout, user: User, request: Request):
    require(flag("ENABLE_EVAL_ACTORS") and request.headers.get("x-demo") == "1", 403, "Demo only")
    role(user, "CUSTOMER")
    from app.fastdb import fetch
    order = await fetch("select storefront,total from orders where id=$1 and customer_id=$2",
                        body.id, user["id"])
    require(order and (order["storefront"] or request.headers.get("x-automation") == "1"),
            403, "Demo orders only")
    event = signed(body.id, order["total"])
    return await process(verify(event["content"], event["headers"]["X-Signature"]))


app.mount("/", StaticFiles(directory="public", html=True), name="storefront")
