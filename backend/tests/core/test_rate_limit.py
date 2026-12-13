import time

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient

import app.core.rate_limit as rate_limit
from app.core.exceptions import register_exception_handlers
from app.core.rate_limit import AIRateLimiter, RateLimitedError, Rule, parse_rules
from tests.conftest import OWNER


def test_parse_rules():
    assert parse_rules("5/minute; 40/day") == [Rule(5, 60), Rule(40, 86400)]
    assert parse_rules("1/seconds") == [Rule(1, 1)]
    assert parse_rules("") == []
    with pytest.raises(ValueError, match="Invalid rate limit"):
        parse_rules("5 per minute")


def test_per_client_limit_blocks_then_recovers():
    limiter = AIRateLimiter("2/minute", "")
    limiter.check("1.1.1.1", now=0)
    limiter.check("1.1.1.1", now=1)

    with pytest.raises(RateLimitedError) as blocked:
        limiter.check("1.1.1.1", now=2)
    assert blocked.value.headers == {"Retry-After": "58"}

    limiter.check("2.2.2.2", now=2)  # another client is unaffected
    limiter.check("1.1.1.1", now=60.5)  # the first hit has aged out


def test_global_limit_holds_across_clients():
    limiter = AIRateLimiter("10/minute", "3/day")
    for n, ip in enumerate(["1.1.1.1", "2.2.2.2", "3.3.3.3"]):
        limiter.check(ip, now=n)

    with pytest.raises(RateLimitedError, match="allowance is used up"):
        limiter.check("4.4.4.4", now=10)


def test_a_zero_limit_blocks_every_request():
    with pytest.raises(RateLimitedError) as blocked:
        AIRateLimiter("0/day", "").check("1.1.1.1", now=0)
    assert blocked.value.headers == {"Retry-After": "86400"}


def test_rejected_requests_do_not_count():
    limiter = AIRateLimiter("1/minute", "")
    limiter.check("1.1.1.1", now=0)
    for second in range(1, 50):
        with pytest.raises(RateLimitedError):
            limiter.check("1.1.1.1", now=second)

    limiter.check("1.1.1.1", now=61)


async def test_dependency_answers_429_with_retry_after(monkeypatch):
    monkeypatch.setattr(rate_limit, "_limiter", AIRateLimiter("1/minute", ""))
    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/llm", dependencies=[Depends(rate_limit.limit_ai_requests)])
    async def llm() -> dict[str, str]:
        return {"answer": "ok"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post("/llm", headers={"X-Forwarded-For": "9.9.9.9, 10.0.0.1"})
        second = await client.post("/llm", headers={"X-Forwarded-For": "9.9.9.9"})
        other = await client.post("/llm", headers={"X-Forwarded-For": "8.8.8.8"})

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["code"] == "rate_limited"
    assert second.headers["Retry-After"] == "60"
    assert other.status_code == 200


async def test_every_route_that_calls_a_model_is_limited(client: AsyncClient, monkeypatch):
    limiter = AIRateLimiter("1/minute", "")
    limiter.check(f"user:{OWNER.user_id}", now=time.monotonic())  # this person's allowance is spent
    monkeypatch.setattr(rate_limit, "_limiter", limiter)
    headers = {"X-Forwarded-For": "7.7.7.7"}

    for path in [
        "/api/v1/ai/procurement/PR-1",
        "/api/v1/ai/procurement/PR-1/stream",
        "/api/v1/ai/procurement/PR-1/ask",
        "/api/v1/ai/chat",
    ]:
        response = await client.post(path, headers=headers, json={"question": "q", "message": "m"})
        assert response.status_code == 429, path

    # Reading past activity doesn't call a model.
    assert (await client.get("/api/v1/ai/activity", headers=headers)).status_code == 200


async def test_signed_in_people_are_counted_on_their_own(client: AsyncClient, monkeypatch):
    limiter = AIRateLimiter("1/minute", "")
    limiter.check("ip:7.7.7.7", now=time.monotonic())  # someone else on the same network
    monkeypatch.setattr(rate_limit, "_limiter", limiter)

    response = await client.post("/api/v1/ai/chat", headers={"X-Forwarded-For": "7.7.7.7"}, json={"message": "m"})

    assert response.status_code != 429


async def test_demo_visitors_are_counted_per_network(client: AsyncClient, monkeypatch):
    limiter = AIRateLimiter("1/minute", "")
    limiter.check("ip:7.7.7.7", now=time.monotonic())
    monkeypatch.setattr(rate_limit, "_limiter", limiter)
    # A fresh demo session doesn't bring a fresh allowance.
    token = (await client.post("/api/v1/auth/demo")).json()["token"]

    response = await client.post(
        "/api/v1/ai/chat",
        headers={"X-Forwarded-For": "7.7.7.7", "Authorization": f"Bearer {token}"},
        json={"message": "m"},
    )

    assert response.status_code == 429


async def test_starting_demo_sessions_is_limited_per_network(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(rate_limit, "_demo_limiter", AIRateLimiter("2/hour", ""))
    headers = {"X-Forwarded-For": "6.6.6.6"}

    statuses = [(await client.post("/api/v1/auth/demo", headers=headers)).status_code for _ in range(3)]

    assert statuses == [200, 200, 429]
