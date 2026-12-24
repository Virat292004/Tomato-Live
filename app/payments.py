import re
import time
import hmac
from typing import Literal
from fastapi import APIRouter, Request, Header
from .fastdb import order_result
from pydantic import BaseModel, Field, ValidationError
from .core import require, env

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


async def process(event):
    return await order_result(
        "select apply_payment($1,$2,$3,$4)",
        event.data.order_id, event.id, event.data.amount, event.type,
    )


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
    return await process(verify(await request.body(), signature))
