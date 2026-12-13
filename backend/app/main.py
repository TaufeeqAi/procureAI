import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.router import api_router
from app.core.config import get_settings
from app.core.database import engine
from app.core.exceptions import register_exception_handlers
from app.core.logging import REQUEST_ID_HEADER, RequestIdMiddleware, configure_logging, configure_sentry

logger = logging.getLogger("app.health")

# A sleeping Neon database takes a few seconds to wake; anything slower
# than this counts as not ready.
READINESS_TIMEOUT_SECONDS = 10


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    yield
    # Ensures the connection pool is closed cleanly on shutdown — without
    # this, a fast dev-server reload cycle leaks connections until
    # Postgres's own idle-connection timeout eventually cleans them up.
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_sentry()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],
    )
    # Added last so it wraps CORS too: every response, including a refused
    # preflight, carries a request ID.
    app.add_middleware(RequestIdMiddleware)

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        """Liveness: the process answers. Doesn't touch the database, so an
        uptime ping keeps the API awake without waking Neon."""
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    async def ready() -> JSONResponse:
        """Readiness: the API can reach its database. For deploy checks, not
        for frequent uptime pings."""
        try:
            async with asyncio.timeout(READINESS_TIMEOUT_SECONDS), engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception:
            logger.exception("Readiness check failed: database unreachable")
            return JSONResponse(status_code=503, content={"status": "unavailable", "database": "unreachable"})
        return JSONResponse(content={"status": "ok", "database": "ok"})

    return app


app = create_app()
