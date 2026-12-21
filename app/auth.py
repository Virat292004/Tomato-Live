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


def current(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer(auto_error=False))):
    require(auth, 401, "Bearer token required")
    try:
        uid = jwt.decode(
            auth.credentials,
            secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )["sub"]
    except jwt.InvalidTokenError:
        require(False, 401, "Invalid token")
    with transaction() as db:
        user = db.one("select id,role from users where id=%s and enabled", uid)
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
        result = {
            k: [
                create(
                    db,
                    k[:-1].upper(),
                    None if k == "customers" else body.near,
                    body.rider_capacity,
                )
                for _ in range(getattr(body, k))
            ]
            for k in ("riders", "restaurants", "customers")
        }
        if request.state.storefront:
            ids = [a["id"] for group in result.values() for a in group]
            db.run("update users set storefront=true where id=any(%s::text[])", ids)
        return result
