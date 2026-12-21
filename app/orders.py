import hashlib
import json
from typing import Literal
from fastapi import APIRouter, Header
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb
from .core import transaction, require, Point, public
from .auth import User, role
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


def record(db, row, user, previous=None, reason=None):
    db.run(
        "insert into history(order_id,previous,status,actor,role,reason) values(%s,%s,%s,%s,%s,%s)",
        row.id,
        previous,
        row.status,
        user["id"],
        user["role"],
        reason,
    )
    db.event(row.id, "order." + row.status.lower())


@router.post("")
def place(
    body: NewOrder,
    user: User,
    key: str | None = Header(
        None, alias="Idempotency-Key", min_length=1, max_length=200
    ),
):
    role(user, "CUSTOMER")
    digest = hashlib.sha256(
        json.dumps(body.model_dump(), sort_keys=True).encode()
    ).hexdigest()
    with transaction() as db:
        require(
            db.one(
                "select id from users where id=%s and role='RESTAURANT' and enabled",
                body.restaurant_id,
            ),
            404,
            "Unknown restaurant",
        )
        row = db.one(
            """insert into orders(customer_id,restaurant_id,total,delivery,items,client_key,fingerprint,storefront)
    select id,%s,%s,%s,%s,%s,%s,storefront from users where id=%s
    on conflict(customer_id,client_key) do nothing returning *""",
            body.restaurant_id,
            body.total,
            body.delivery and Jsonb(body.delivery.model_dump()),
            Jsonb(body.items),
            key,
            digest,
            user["id"],
        )
        if row:
            record(db, row, user)
        else:
            row = db.one(
                "select * from orders where customer_id=%s and client_key=%s",
                user["id"],
                key,
            )
            require(row.fingerprint == digest, 409, "Idempotency key reused")
        return public(row)


rules = {
    "ACCEPTED": ("RESTAURANT", ("PLACED",)),
    "READY": ("RESTAURANT", ("ACCEPTED",)),
    "PICKED_UP": ("RIDER", ("READY",)),
    "DELIVERED": ("RIDER", ("PICKED_UP",)),
    "CANCELLED": ("CUSTOMER", ("PLACED", "ACCEPTED", "READY")),
}


def transition(db, row, body, user):
    target = body.status
    actor, allowed = rules[target]
    role(user, actor)
    require(row.status in allowed, 409, "Invalid order transition")
    require(
        target == "CANCELLED" or row.payment_status == "PAID", 409, "Payment required"
    )
    if target in ("CANCELLED", "DELIVERED"):
        db.run(
            "update offers set status=%s where order_id=%s and status in ('ACCEPTED','PENDING')",
            "COMPLETED" if target == "DELIVERED" else target,
            row.id,
        )
    updated = db.one(
        """update orders set status=%s,updated_at=clock_timestamp(),
 ready_at=case when %s::text='READY' then clock_timestamp() else ready_at end,
 rider_id=case when %s::text='CANCELLED' then null else rider_id end where id=%s returning *""",
        target,
        target,
        target,
        row.id,
    )
    record(db, updated, user, row.status, body.reason)
    return public(updated)


@router.post("/{id}/status")
def change(id: str, body: Change, user: User):
    with transaction() as db:
        return transition(db, db.order(id, user, True), body, user)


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
