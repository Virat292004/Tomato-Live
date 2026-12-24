import logging
import time
import re
from datetime import datetime, timezone
import httpx
from pydantic import BaseModel, Field
from fastapi import APIRouter
from prometheus_client import Counter, Histogram

from psycopg.types.json import Jsonb
from .auth import User, role
from .core import transaction, env
from .location import snapshot

responses = Counter(
    "support_answers", "Support responses by source", ["mode", "channel"]
)
router = APIRouter()
provider = Histogram("groq_seconds", "Tool selection latency")


class Question(BaseModel):
    order_id: str
    question: str = Field(min_length=1, max_length=500)


class Answer(BaseModel):
    answer: str
    facts: dict
    mode: str
    delay: str


def classify(row, snap, expired):
    age = (datetime.now(timezone.utc) - row.updated_at).total_seconds()
    if row.status in ("CANCELLED", "DELIVERED"):
        return "NO_DELAY"
    if row.payment_status != "PAID":
        return "PAYMENT_PENDING"
    if row.status == "READY" and not row.rider_id:
        if expired:
            return "OFFER_TIMEOUT"
        if age > 30:
            return "RIDER_UNAVAILABLE"
    if row.rider_id and not snap["location"]:
        return "RIDER_OFFLINE"
    if row.status == "PICKED_UP" and age > 2700:
        return "DELIVERY_DELAY"
    if row.status in ("PLACED", "ACCEPTED") and age > 1200:
        return "RESTAURANT_DELAY"
    return "NO_DELAY"


def owned(db, user, oid):
    role(user, "CUSTOMER")
    return db.order(oid, user)


def get_order_status(db, user, oid):
    return owned(db, user, oid).status


def get_payment_status(db, user, oid):
    return owned(db, user, oid).payment_status


def get_order_timeline(db, user, oid):
    owned(db, user, oid)
    return [
        r.status
        for r in db.all(
            "select status from history where order_id=%s order by stamp", oid
        )
    ]


def get_rider_location(db, user, oid):
    return snapshot(db, owned(db, user, oid))["location"]


def get_delivery_eta(db, user, oid):
    return snapshot(db, owned(db, user, oid))["eta_minutes"]


def get_dispatch_status(db, user, oid):
    order = owned(db, user, oid)
    if order.status in ("DELIVERED", "CANCELLED"):
        return order.status
    if order.rider_id:
        return "ASSIGNED"
    return "WAITING" if order.status == "READY" else "NOT_READY"


def classify_delay_reason(db, user, oid):
    row = owned(db, user, oid)
    return classify(
        row,
        snapshot(db, row),
        db.one(
            "select 1 from offers where order_id=%s and status='EXPIRED' and expires>now()-interval '2 minutes'",
            oid,
        ),
    )


tools = {
    fn.__name__: fn
    for fn in (
        get_order_status,
        get_payment_status,
        get_order_timeline,
        get_rider_location,
        get_delivery_eta,
        get_dispatch_status,
        classify_delay_reason,
    )
}
patterns = {
    "get_payment_status": "paid|pay|payment",
    "get_delivery_eta": "long|eta|time|arrive|when",
    "get_rider_location": "where|location|mov|rider",
    "get_order_timeline": "history|accepted|restaurant",
    "get_dispatch_status": "assigned|dispatch|rider",
    "classify_delay_reason": "why|late|delay",
    "get_order_status": "status|order|track",
}


def select(question):
    fallback = [
        name for name, pattern in patterns.items() if re.search(pattern, question, re.I)
    ]
    if env("GROQ_API_KEY"):
        try:
            with provider.time():
                response = httpx.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    timeout=5,
                    headers={"Authorization": "Bearer " + env("GROQ_API_KEY")},
                    json=dict(
                        model=env("GROQ_MODEL", "openai/gpt-oss-20b"),
                        messages=[
                            dict(
                                role="system",
                                content=(
                                    "Select tools for the current delivery only. "
                                    "For 'where is my order' use get_rider_location. "
                                    "For 'why is it late' use classify_delay_reason. "
                                    "Use get_delivery_eta for arrival estimates. "
                                    "No tools for unrelated requests."
                                ),
                            ),
                            dict(role="user", content=question),
                        ],
                        tools=[
                            dict(
                                type="function",
                                function=dict(
                                    name=name,
                                    parameters=dict(type="object", properties={}),
                                ),
                            )
                            for name in tools
                        ],
                        # For recognized order questions require a factual lookup.
                        # Leave unrelated prompts free to decline tool use.
                        tool_choice="required" if fallback else "auto",
                        temperature=0,
                    ),
                )
                calls = (
                    response.raise_for_status()
                    .json()["choices"][0]["message"]
                    .get("tool_calls")
                    or []
                )
                names = [
                    c["function"]["name"]
                    for c in calls
                    if c["function"]["name"] in tools
                ]
                if names:
                    return names, "groq"
                logging.warning("Groq returned no supported tool call")
        except httpx.HTTPStatusError as exc:
            logging.warning("Groq tool selection HTTP %s", exc.response.status_code)
        except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError, AttributeError) as exc:
            logging.warning("Groq tool selection failed (%s)", type(exc).__name__)
    return fallback, "fallback"


@router.post("/api/support/ask")
def ask(body: Question, user: User) -> Answer:
    oid = body.order_id
    with transaction() as db:
        order = owned(db, user, oid)
    names, mode = select(body.question)
    responses.labels(mode, "storefront" if order.storefront else "sandbox").inc()
    if not names:
        return Answer(
            answer="I can only check payment, delivery and order progress.",
            facts={},
            delay="UNKNOWN",
            mode=mode,
        )
    facts = {}
    with transaction() as db:
        db.run("set transaction isolation level repeatable read")
        for name in dict.fromkeys(
            ["get_order_status", *names, "classify_delay_reason"]
        ):
            start = time.monotonic()
            facts[name] = tools[name](db, user, oid)
            logging.info(
                "tool=%s outcome=ok ms=%.2f", name, 1000 * (time.monotonic() - start)
            )
        delay = facts["classify_delay_reason"]
        db.run(
            "insert into support(order_id,delay,tools) values(%s,%s,%s)",
            oid,
            delay,
            Jsonb(list(facts)),
        )
    phrases = []
    for name, value in facts.items():
        if name == "get_rider_location":
            phrases.append(
                f"Last GPS fix at {value['lat']}, {value['lng']}. Movement cannot be confirmed from one fix."
                if value
                else "Live location is unavailable."
            )
        elif name == "get_delivery_eta":
            phrases.append(
                f"Estimated arrival in {value} minutes."
                if value is not None
                else "ETA is unavailable."
            )
        elif name == "get_order_timeline":
            phrases.append("Order history is " + " → ".join(value) + ".")
        elif name == "classify_delay_reason":
            phrases.append(
                "Delay assessment is " + value.lower().replace("_", " ") + "."
            )
        else:
            phrases.append(
                name[4:].replace("_", " ").capitalize()
                + " is "
                + value.lower().replace("_", " ")
                + "."
            )
    return Answer(answer=" ".join(phrases), facts=facts, mode=mode, delay=delay)
