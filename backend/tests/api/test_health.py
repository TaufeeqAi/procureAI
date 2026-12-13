import json
import logging

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine

import app.main as main_module
from app.core.exceptions import register_exception_handlers
from app.core.logging import JsonFormatter, RequestIdFilter, RequestIdMiddleware, request_id_var


async def test_liveness_does_not_need_the_database(client: AsyncClient):
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_checks_the_database(client: AsyncClient):
    response = await client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_readiness_fails_when_the_database_is_unreachable(client: AsyncClient, monkeypatch):
    unreachable = create_async_engine("postgresql+asyncpg://nobody:pw@127.0.0.1:1/none")
    monkeypatch.setattr(main_module, "engine", unreachable)

    response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unreachable"}
    await unreachable.dispose()


async def test_every_response_carries_a_request_id(client: AsyncClient):
    response = await client.get("/health")

    assert len(response.headers["X-Request-ID"]) == 32


async def test_a_safe_incoming_request_id_is_kept(client: AsyncClient):
    kept = await client.get("/health", headers={"X-Request-ID": "trace-123.abc"})
    replaced = await client.get("/health", headers={"X-Request-ID": "bad id\nwith newline"})

    assert kept.headers["X-Request-ID"] == "trace-123.abc"
    assert replaced.headers["X-Request-ID"] != "bad id\nwith newline"


def test_json_log_lines_include_the_request_id_and_extras():
    token = request_id_var.set("req-42")
    try:
        record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "Saved %s", ("PO-1",), None)
        record.duration_ms = 12.5
        RequestIdFilter().filter(record)
        line = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)

    assert line["message"] == "Saved PO-1"
    assert line["level"] == "INFO"
    assert line["request_id"] == "req-42"
    assert line["duration_ms"] == 12.5


async def test_unhandled_errors_return_the_request_id_but_no_internals():
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    register_exception_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("password=hunter2")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/boom", headers={"X-Request-ID": "trace-500"})

    assert response.status_code == 500
    assert response.json() == {
        "code": "internal_error",
        "message": "An unexpected error occurred.",
        "requestId": "trace-500",
    }
    assert response.headers["X-Request-ID"] == "trace-500"
