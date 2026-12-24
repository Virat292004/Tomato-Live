import pytest
from fastapi import HTTPException
from app.auth import role, Registration
from app.location import distance, Point
from app.support import select
from app.payments import verify
from simulator.payment import signed
from app.dispatch import compatible
from types import SimpleNamespace


def test_coordinates():
    assert distance(dict(lat=0, lng=0), dict(lat=0, lng=1)) == pytest.approx(
        111.195, abs=0.001
    )
    with pytest.raises(ValueError):
        Point(lat=100, lng=0)


def test_roles():
    with pytest.raises(HTTPException):
        role(dict(id="a", role="RIDER"), "RIDER", "b")
    with pytest.raises(ValueError):
        Registration(email="a@b", password="12345678", role="ADMIN")


def test_payment():
    payload = signed("a", 500)
    assert (
        verify(payload["content"], payload["headers"]["X-Signature"]).data.amount == 500
    )


def test_fallback(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert select("what is the weather?") == ([], "fallback")
    assert "get_payment_status" in select("payment?")[0]


def test_batch():
    class Stop(SimpleNamespace):
        def __getitem__(self, key):
            return getattr(self, key)

    a = Stop(lat=0, lng=0, delivery=dict(lat=1, lng=1), status="READY")
    assert compatible(a, a)
    assert not compatible(a, Stop(**(vars(a) | dict(lat=1))))


def test_model_cannot_write_facts(monkeypatch):
    from app import support
    import httpx

    monkeypatch.setenv("GROQ_API_KEY", "mock")

    def fake(*args, **kwargs):
        assert kwargs["json"]["tool_choice"] == "required"
        return httpx.Response(
            200,
            request=httpx.Request("POST", "https://example.org"),
            json={
                "choices": [
                    {
                        "message": {
                            "content": "DELIVERED",
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "get_order_status",
                                        "arguments": "other id",
                                    }
                                },
                                {"function": {"name": "execute_sql"}},
                            ],
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(support.httpx, "post", fake)
    assert select("status") == (["get_order_status"], "groq")
    assert select("Why is it late?")[1] == "groq"

    def fail(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(support.httpx, "post", fail)
    assert select("payment") == (["get_payment_status"], "fallback")


def test_street_route():
    from simulator.route import itinerary, remaining

    route = itinerary()
    end = route["road"][-1]
    distances = [remaining(p, end) for p in route["fixes"]]
    assert len(distances) == 41
    assert 1.4 < distances[0] < 1.5
    assert distances == sorted(distances, reverse=True)
    assert distances[-1] == 0
    assert distances[0] > distance(route["road"][0], end)
    assert remaining(end, {"lat": 0, "lng": 0}) is None
