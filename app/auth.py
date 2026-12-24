import time
from typing import Literal, Annotated
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from .core import transaction, env, require, Point, flag
from .location import ping
from .fastdb import fetch

router = APIRouter(prefix="/api")
secret = env("JWT_SECRET")
if not secret or len(secret) < 32:
    raise ValueError("Set JWT_SECRET (32+ characters)")
hasher = PasswordHasher()


def token(uid):
    return jwt.encode(
        dict(
            sub=uid,
            exp=int(time.time()) + 60 * int(env("ACCESS_TOKEN_EXPIRE_MINUTES", "120")),
        ),
        secret,
        algorithm="HS256",
    )


async def subject(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer(auto_error=False))):
    require(auth, 401, "Bearer token required")
    try:
        return jwt.decode(
            auth.credentials,
            secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )["sub"]
    except jwt.InvalidTokenError:
        require(False, 401, "Invalid token")


async def current(uid: str = Depends(subject)):
    user = await fetch("select id,role from users where id=$1 and enabled", uid)
    require(user, 401, "Inactive account")
    return dict(user)


User = Annotated[dict, Depends(current)]


def role(user, name, uid=None):
    require(
        user["role"] == name and (uid is None or uid == user["id"]), 403, "Forbidden"
    )


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=8, max_length=128)


class Registration(Login):
    role: Literal["CUSTOMER", "RESTAURANT", "RIDER"] = "CUSTOMER"
    location: Point | None = None


def create(db, name, point=None, capacity=1, email=None, password=None):
    row = db.one(
        "insert into users(role,lat,lng,email,password) values(%s,%s,%s,%s,%s) on conflict do nothing returning id",
        name,
        point and point.lat,
        point and point.lng,
        email,
        password,
    )
    require(row, 409, "Email already registered")
    result = dict(id=row.id, token=token(row.id))
    if name == "RIDER":
        db.run("insert into slots select %s,generate_series(1,%s)", row.id, capacity)
        result["capacity"] = capacity
        if point:
            ping(row.id, point)
    return result


@router.post("/auth/register")
def register(body: Registration):
    require(body.role != "RESTAURANT" or body.location, 422, "Pickup location required")
    with transaction() as db:
        return create(
            db,
            body.role,
            body.location,
            1,
            body.email.lower(),
            hasher.hash(body.password),
        )


@router.post("/auth/login")
def login(body: Login):
    with transaction() as db:
        row = db.one(
            "select id,password from users where email=%s and enabled",
            body.email.lower(),
        )
    require(row, 401, "Invalid login")
    try:
        hasher.verify(row.password, body.password)
    except VerifyMismatchError:
        require(False, 401, "Invalid login")
    return dict(id=row.id, token=token(row.id))


@router.get("/auth/me")
def me(user: User):
    return user


class Actors(BaseModel):
    riders: int = Field(ge=0, le=1000)
    restaurants: int = Field(ge=0, le=1000)
    customers: int = Field(ge=0, le=2000)
    near: Point
    rider_capacity: int = Field(default=2, ge=1, le=20)


@router.post("/eval/actors")
def actors(body: Actors, request: Request):
    require(flag("ENABLE_EVAL_ACTORS"), 404, "Disabled")
    with transaction() as db:
        result = {}
        for key in ("riders", "restaurants", "customers"):
            kind = key[:-1].upper()
            point = body.near if key != "customers" else None
            users = db.all("""
                insert into users(role,lat,lng,storefront)
                select %s,%s,%s,%s from generate_series(1,%s)
                returning id
            """, kind, point and point.lat, point and point.lng,
                request.state.storefront, getattr(body, key))
            result[key] = [dict(id=u.id, token=token(u.id)) for u in users]
            if key == "riders" and users:
                db.run("""insert into slots(rider_id,slot)
                    select x, n from unnest(%s::text[]) as x
                    cross join generate_series(1,%s) as n""",
                    [u.id for u in users], body.rider_capacity)
                for actor in result[key]:
                    actor["capacity"] = body.rider_capacity
                    ping(actor["id"], point)
        return result
