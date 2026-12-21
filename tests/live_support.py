"""Run explicitly inside the isolated assessment API container."""

from tests.test_flow import change, client, headers, seed


def check():
    (customer, _), shop, _, _ = seed(50)
    order = client.post(
        "orders",
        headers={**headers(customer), "Idempotency-Key": shop["id"]},
        json={"restaurant_id": shop["id"], "total": 500},
    ).raise_for_status().json()
    oid = order["id"]
    modes = []
    try:
        for question in ("Where is my order?", "Why is it late?"):
            data = client.post(
                "support/ask",
                headers=headers(customer),
                json={"order_id": oid, "question": question},
            ).raise_for_status().json()
            print(question, data["mode"], data["answer"])
            assert data["facts"]["get_order_status"] == order["status"] == "PLACED"
            assert data["delay"] == data["facts"]["classify_delay_reason"] == "PAYMENT_PENDING"
            assert "placed" in data["answer"].lower()
            assert "payment pending" in data["answer"].lower()
            modes.append(data["mode"])
        assert modes == ["groq", "groq"], "Live Groq tool selection required for both answers"
    finally:
        change(customer, oid, "CANCELLED").raise_for_status()


if __name__ == "__main__":
    check()
