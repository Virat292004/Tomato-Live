import hashlib
import json
from typing import Literal
from fastapi import APIRouter, Header, Depends
from pydantic import BaseModel, Field
from .fastdb import encode, order_result
from .core import transaction, Point, public
from .auth import User, role, subject
from .location import snapshot

router = APIRouter(prefix="/api/orders")


class NewOrder(BaseModel):
    restaurant_id: str
    total: int = Field(gt=0, le=10**12, strict=True, examples=[500])
    delivery: Point | None = None
    items: list[dict] = Field(default_factory=list, max_length=100)


class Change(BaseModel):
    status: Literal["ACCEPTED", "READY", "PICKED_UP", "DELIVERED", "CANCELLED"]
    reason: str | None = Field(None, max_length=500)


@router.post("")
async def place(
    body: NewOrder,
    uid: str = Depends(subject),
    key: str | None = Header(None, alias="Idempotency-Key", min_length=1, max_length=200),
):
    digest = hashlib.sha256(
        json.dumps(body.model_dump(), sort_keys=True).encode()
    ).hexdigest()
    return await order_result(
        """select case when role='CUSTOMER' then place_order($1,$2,$3,$4,$5,$6,$7) end
           from users where id=$1 and enabled""",
        uid, body.restaurant_id, body.total,
        encode(body.delivery and body.delivery.model_dump()), encode(body.items), key, digest,
    )


@router.post("/{id}/status")
async def change(id: str, body: Change, uid: str = Depends(subject)):
    return await order_result(
        # change_order checks the role, ownership and transition under the order lock.
        "select change_order($1,$2,$3,$4) from users where id=$2 and enabled", id, uid, body.status, body.reason
    )


@router.get("")
def orders(user: User):
    with transaction() as db:
        return [
            public(r)
            for r in db.all(
                "select * from orders where %s in (restaurant_id,rider_id,customer_id) order by created_at desc limit 500",
                user["id"],
            )
        ]


@router.get("/{id}")
def get(id: str, user: User):
    with transaction() as db:
        row = db.order(id, user)
        return public(row) | snapshot(db, row)


@router.get("/{id}/timeline")
def timeline(id: str, user: User):
    with transaction() as db:
        db.order(id, user)
        return [
            dict(r)
            for r in db.all(
                "select * from history where order_id=%s order by stamp", id
            )
        ]


@router.get("/{id}/dispatch")
def dispatch_history(id: str, user: User):
    role(user, "RESTAURANT")
    with transaction() as db:
        db.order(id, user)
        return [
            dict(row)
            for row in db.all(
                "select status,created_at,expires from offers where order_id=%s order by created_at",
                id,
            )
        ]
