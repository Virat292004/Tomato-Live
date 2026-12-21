import re
import time
import hmac
from typing import Literal
from fastapi import APIRouter, Request, Header
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError
from .core import require, transaction, env, public

router = APIRouter()


class Data(BaseModel):
    order_id: str
    amount: int = Field(gt=0, strict=True)


class Payment(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    type: Literal["payment.succeeded", "payment.failed"]
    data: Data


def verify(raw, signature):
    match = re.fullmatch(r"t=([0-9]{1,12}),v1=([a-f0-9]{64})", signature)
    require(match, 400, "Malformed signature")
    stamp, sig = match.groups()
    secret = env("PAYMENT_WEBHOOK_SECRET")
    require(secret, 503, "Payments unavailable")
    expected = hmac.digest(secret.encode(), stamp.encode() + b"." + raw, "sha256").hex()
    require(
        hmac.compare_digest(sig, expected)
        and abs(time.time() - int(stamp))
        <= int(env("WEBHOOK_TOLERANCE_SECONDS", "300")),
        401,
        "Invalid or expired signature",
    )
    try:
        return Payment.model_validate_json(raw)
    except ValidationError:
        require(False, 422, "Malformed payment")


def process(event):
    with transaction() as db:
        row = db.one("select * from orders where id=%s for update", event.data.order_id)
        require(row, 404, "Unknown order")
        require(
            row.total == event.data.amount and row.status != "CANCELLED",
            409,
            "Payment mismatch or cancelled",
        )
        require(
            db.one(
                "insert into payments(id,order_id,amount,event) values(%s,%s,%s,%s) on conflict do nothing returning id",
                event.id,
                row.id,
                row.total,
                event.type,
            ),
            409,
            "Duplicate payment",
        )
        if row.payment_status != "PAID":
            row = db.one(
                "update orders set payment_status=%s,updated_at=clock_timestamp() where id=%s returning *",
                "PAID" if event.type == "payment.succeeded" else "FAILED",
                row.id,
            )
            db.event(row.id, event.type)
        return public(row)


@router.post(
    "/api/payments/webhook",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "example": {
                        "id": "evt_123",
                        "type": "payment.succeeded",
                        "data": {"order_id": "order_1001", "amount": 500},
                    }
                }
            },
        }
    },
)
async def webhook(request: Request, signature: str = Header(alias="X-Signature")):
    return await run_in_threadpool(process, verify(await request.body(), signature))
