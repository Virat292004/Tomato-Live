import hmac
import time
import json
import os
import uuid
import sys
import httpx


def signed(oid, amount, kind="payment.succeeded", stamp=None):
    stamp = str(stamp or int(time.time()))
    body = json.dumps(
        dict(id=str(uuid.uuid4()), type=kind, data=dict(order_id=oid, amount=amount))
    ).encode()
    sig = hmac.digest(
        os.environ["PAYMENT_WEBHOOK_SECRET"].encode(),
        stamp.encode() + b"." + body,
        "sha256",
    ).hex()
    return dict(
        content=body,
        headers={
            "X-Signature": f"t={stamp},v1={sig}",
            "Content-Type": "application/json",
        },
    )


if __name__ == "__main__":
    print(
        httpx.post(
            os.getenv("API_URL", "http://localhost:8000") + "/api/payments/webhook",
            **signed(sys.argv[1], int(sys.argv[2])),
        ).text
    )
