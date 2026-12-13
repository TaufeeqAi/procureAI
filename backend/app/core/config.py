from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _rename_query_params(url: str, renames: dict[str, str], drop: frozenset[str] = frozenset()) -> str:
    parts = urlsplit(url)
    query = [
        (renames.get(key, key), value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key not in drop
    ]
    return urlunsplit(parts._replace(query=urlencode(query)))


_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0"})


class Settings(BaseSettings):
    """
    Central configuration, read once and cached (see `get_settings` below).

    Every field here has a sensible local-dev default so `uvicorn app.main:app`
    works out of the box against the docker-compose Postgres — production
    deployments override via real environment variables or a `.env` file,
    never by editing this file.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ProcurenixAI"
    api_v1_prefix: str = "/api/v1"
    environment: str = "development"
    # Offer "Try the demo": visitors get a session in the Demo Company
    # without an account (POST /auth/demo).
    demo_mode: bool = True
    debug: bool = True

    # asyncpg is the only async PostgreSQL driver used at runtime (see
    # docs/architecture — asyncpg is ~5x faster than psycopg3 for this
    # workload per current benchmarks). Alembic's migration runner needs
    # its own sync-capable URL on the same database — see
    # alembic/env.py for why that's derived from this one, not duplicated.
    database_url: str = "postgresql+asyncpg://procurement:procurement@localhost:5432/procurement_ai"

    # Comma-separated in the environment, parsed to a list here so FastAPI's
    # CORS middleware gets a real list without callers needing to know the
    # env-var encoding.
    cors_origins_raw: str = "http://localhost:3000"

    log_level: str = "INFO"
    # "json" writes one JSON object per line (with the request ID), which
    # hosted log viewers can search; "text" is easier to read in a terminal.
    log_format: Literal["text", "json"] = "text"

    # Error reporting. Leave SENTRY_DSN empty to turn Sentry off.
    sentry_dsn: str | None = None
    sentry_traces_sample_rate: float = 0.0

    # Limits on the endpoints that call a language model, so strangers on
    # the public demo can't use up the free model quota. See
    # app/core/rate_limit.py.
    ai_rate_limit_enabled: bool = True
    ai_rate_limit_per_ip: str = "5/minute;40/day"
    ai_rate_limit_global: str = "300/day"

    # ----------------------------------------------------------------------
    # Sign-in. See app/core/auth.py.
    # ----------------------------------------------------------------------
    # The login provider (Neon Auth) signs short-lived tokens; the API checks
    # them against the provider's public keys at AUTH_JWKS_URL. AUTH_ISSUER is
    # the token's `iss` claim; AUTH_AUDIENCE its `aud` claim, which defaults
    # to the issuer. Leave AUTH_JWKS_URL empty to accept only demo sessions.
    auth_jwks_url: str | None = None
    auth_issuer: str | None = None
    auth_audience: str | None = None
    # Accepting an invitation needs the invited email, signed in. With this
    # on, the provider must also say the address is verified.
    auth_require_verified_email: bool = True
    # Signs the API's own "Try the demo" sessions. In production set a long
    # random value (e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
    # Elsewhere a random one is made at startup when this is empty, so demo
    # sessions end when the API restarts.
    demo_session_secret: str | None = None
    demo_session_hours: int = 8
    # Limit on starting demo sessions, per client IP.
    demo_session_rate_limit: str = "10/hour;30/day"

    # ----------------------------------------------------------------------
    # Sourcing: supplier links, email, files. See app/services/rfq_send_service.py.
    # ----------------------------------------------------------------------
    # The web app's address, used in the links sent to suppliers. Defaults to
    # the first CORS origin that isn't this machine.
    frontend_url: str | None = None
    # Limits per client IP: on suppliers' quote pages (no sign-in), and on
    # demo visitors' changes to the shared Demo Company.
    supplier_link_rate_limit: str = "60/minute;1000/day"
    demo_write_rate_limit: str = "30/hour;100/day"

    # "resend" sends through Resend (RESEND_API_KEY, and EMAIL_FROM on a domain
    # verified there); "console" writes emails to the log; "none" sends
    # nothing. Default: "console" locally, "none" in production. Without
    # email, buyers copy each supplier's link or share it on WhatsApp.
    email_provider: Literal["resend", "console", "none"] | None = None
    resend_api_key: str | None = None
    email_from: str | None = None
    # Emails one company may send per day (RFQs and reminders), so a new
    # account can't use the service to send spam.
    email_daily_limit_per_company: int = 50

    # Calls to /internal/* (the scheduled reminder job) must carry this in
    # the X-Cron-Secret header. Empty turns those endpoints off.
    cron_secret: str | None = None

    # Where uploaded files go. "s3" is any S3-compatible store, such as
    # Cloudflare R2 (S3_ENDPOINT_URL, S3_BUCKET, S3_ACCESS_KEY_ID,
    # S3_SECRET_ACCESS_KEY); "local" is a folder, for development only;
    # "none" turns uploads off. Default: "local" locally, "none" in production.
    storage_backend: Literal["s3", "local", "none"] | None = None
    storage_local_dir: str = "var/uploads"
    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_region: str = "auto"
    max_upload_mb: int = 10

    # ----------------------------------------------------------------------
    # AI and LangGraph configuration
    # ----------------------------------------------------------------------
    langsmith_api_key: str | None = None
    langsmith_tracing: bool = False
    langgraph_checkpoint_enabled: bool = True
    langgraph_checkpoint_setup_required: bool = True
    
    # Primary LLM (Gemini)
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-flash-latest"
    
    # Fallback LLM (Groq)
    groq_api_key: str | None = None
    groq_model: str = "qwen/qwen3-32b"
    groq_temperature: float = 0.0
    groq_max_tokens: int = 4096
    groq_timeout_seconds: float = 60.0
    groq_max_retries: int = 2
    
    ai_graph_version: str = "procurement-graph.v1"
    ai_prompt_version: str = "procurement-prompts.v3"
    
    # AI streaming configuration
    ai_ux_stream_heartbeat_seconds: float = 15.0

    @field_validator(
        "ai_rate_limit_per_ip",
        "ai_rate_limit_global",
        "demo_session_rate_limit",
        "supplier_link_rate_limit",
        "demo_write_rate_limit",
    )
    @classmethod
    def _check_rate_limit(cls, value: str) -> str:
        from app.core.rate_limit import parse_rules

        parse_rules(value)
        return value

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        """Accept a hosted provider's URL exactly as pasted. Neon, Render and
        Supabase hand out `postgresql://...?sslmode=require&channel_binding=require`,
        but asyncpg needs the `+asyncpg` driver prefix, spells the SSL option
        `ssl`, and rejects `sslmode`/`channel_binding` as unknown arguments."""
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                value = "postgresql+asyncpg://" + value.removeprefix(prefix)
                break
        return _rename_query_params(value, {"sslmode": "ssl"}, drop=frozenset({"channel_binding"}))

    @model_validator(mode="after")
    def _refuse_unsafe_production_config(self) -> "Settings":
        """With ENVIRONMENT=production, stop at startup rather than run with a
        setting that only shows up later: SQL echo flooding the logs, AI runs
        failing for want of a key, or the browser's calls blocked by CORS."""
        if not self.is_production:
            return self

        problems: list[str] = []
        if self.debug:
            problems.append("DEBUG must be false")
        if not (self.gemini_api_key or self.groq_api_key):
            problems.append("set GEMINI_API_KEY or GROQ_API_KEY")
        host = urlsplit(self.database_url).hostname or ""
        if host in _LOCAL_HOSTS:
            problems.append("DATABASE_URL points at this machine; use the hosted database's URL")
        if not any(urlsplit(origin).hostname not in _LOCAL_HOSTS for origin in self.cors_origins):
            problems.append("CORS_ORIGINS_RAW must include the deployed frontend's URL")
        if not (self.auth_jwks_url and self.auth_issuer):
            problems.append("set AUTH_JWKS_URL and AUTH_ISSUER so people can sign in")
        if self.demo_mode and len(self.demo_session_secret or "") < 32:
            problems.append("DEMO_SESSION_SECRET must be at least 32 characters (or set DEMO_MODE=false)")
        if self.storage_backend == "local":
            problems.append("STORAGE_BACKEND=local loses files on every deploy; use s3 or none")
        if self.cron_secret and len(self.cron_secret) < 32:
            problems.append("CRON_SECRET must be at least 32 characters")
        if self.email_provider == "console":
            problems.append("EMAIL_PROVIDER=console writes suppliers' private links to the log; use resend or none")
        if self.public_frontend_url is None:
            problems.append("set FRONTEND_URL (or a non-local CORS origin) so supplier links work")

        if problems:
            raise ValueError("Refusing to start with ENVIRONMENT=production: " + "; ".join(problems) + ".")
        return self

    @model_validator(mode="after")
    def _check_services(self) -> "Settings":
        """Settings for a chosen email or storage provider must come together."""
        problems: list[str] = []
        if self.email_provider == "resend" and not (self.resend_api_key and self.email_from):
            problems.append("EMAIL_PROVIDER=resend needs RESEND_API_KEY and EMAIL_FROM")
        if self.storage_backend == "s3" and not (
            self.s3_endpoint_url and self.s3_bucket and self.s3_access_key_id and self.s3_secret_access_key
        ):
            problems.append(
                "STORAGE_BACKEND=s3 needs S3_ENDPOINT_URL, S3_BUCKET, S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY"
            )
        if problems:
            raise ValueError("; ".join(problems) + ".")
        return self

    @property
    def email_mode(self) -> str:
        if self.email_provider is not None:
            return self.email_provider
        return "none" if self.is_production else "console"

    @property
    def storage_mode(self) -> str:
        if self.storage_backend is not None:
            return self.storage_backend
        return "none" if self.is_production else "local"

    @property
    def public_frontend_url(self) -> str | None:
        """The web app's address with no trailing slash, or None if only a
        local one is known in production."""
        if self.frontend_url:
            return self.frontend_url.rstrip("/")
        for origin in self.cors_origins:
            if urlsplit(origin).hostname not in _LOCAL_HOSTS:
                return origin.rstrip("/")
        if self.is_production or not self.cors_origins:
            return None
        return self.cors_origins[0].rstrip("/")

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins_raw.split(",") if origin.strip()]

    @property
    def sync_database_url(self) -> str:
        """Alembic's migration runner uses a sync driver (psycopg) on the
        same database — see alembic/env.py. Derived here, once, so the two
        URLs can never silently point at different databases. psycopg
        (libpq) spells the SSL option `sslmode` and rejects asyncpg's `ssl`."""
        url = self.database_url.replace("postgresql+asyncpg://", "postgresql+psycopg://")
        return _rename_query_params(url, {"ssl": "sslmode"})


@lru_cache
def get_settings() -> Settings:
    """Cached so `Settings()` — which reads the environment and parses
    `.env` — only runs once per process, not once per request."""
    return Settings()