import os
from contextlib import contextmanager
import redis
from sqlalchemy import create_engine
from fastapi import HTTPException
from pydantic import BaseModel, Field

env = os.getenv


def flag(name):
    return env(name, "false").lower() == "true"


engine = create_engine(
    env("DATABASE_URL"), pool_pre_ping=True,
    pool_size=int(env("DB_POOL_SIZE", "15")), max_overflow=int(env("DB_OVERFLOW", "25"))
)
cache = redis.Redis.from_url(
    env("REDIS_URL"), decode_responses=True, socket_timeout=5, socket_connect_timeout=2
)


def require(condition, code=409, message="Conflict"):
    if not condition:
        raise HTTPException(code, message)


class Point(BaseModel):
    lat: float = Field(ge=-85, le=85, examples=[22.5726])
    lng: float = Field(ge=-180, le=180, examples=[88.3639])


class Store:
    def __init__(self, conn):
        self.conn = conn

    def run(self, sql, *args):
        return self.conn.exec_driver_sql(sql, args)

    def one(self, sql, *args):
        return self.run(sql, *args).mappings().first()

    def all(self, sql, *args):
        return self.run(sql, *args).mappings().all()

    def event(self, oid, event, delay=0, attempt=0):
        self.run(
            "insert into outbox(order_id,event,due,attempt) values(%s,%s,clock_timestamp()+%s*interval '1 second',%s)",
            oid,
            event,
            delay,
            attempt,
        )

    def order(self, oid, user, lock=False):
        row = self.one(
            "select * from orders where id=%s" + (" for update" if lock else ""), oid
        )
        require(row, 404, "Unknown order")
        require(
            user["role"] == "ADMIN"
            or user["id"] in (row.customer_id, row.restaurant_id, row.rider_id),
            403,
            "Forbidden",
        )
        return row


@contextmanager
def transaction():
    with engine.begin() as conn:
        yield Store(conn)


def public(row):
    return {
        k: v
        for k, v in row.items()
        if k not in ("client_key", "fingerprint", "password")
    }
