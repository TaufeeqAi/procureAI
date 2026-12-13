"""
Rate limits for the endpoints that call a language model, and for starting
demo sessions.

Anyone can start a demo session, so without a limit strangers could use up
the free Gemini and Groq quota and leave the AI broken for everyone else.
Two limits apply to every AI request:

- per client, e.g. "5/minute;40/day". A signed-in person is counted on
  their own; demo visitors are counted per IP, since a new demo session is
  one click away;
- across all clients, e.g. "300/day". This one also holds when someone
  rotates or fakes their IP, because the quota it protects is shared.

Counts are kept in memory, per process. That is right for one instance (the
free Render plan runs one). A second instance would need a shared store
such as Redis, or each instance would allow the full limit.
"""

from __future__ import annotations

import math
import re
import time
from collections import deque
from dataclasses import dataclass, field
from threading import Lock

from fastapi import Request, status

from app.core.config import get_settings
from app.core.exceptions import AppError

_UNIT_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}
_RULE = re.compile(r"^\s*(\d+)\s*/\s*(second|minute|hour|day)s?\s*$")

# Forget idle clients once this many are tracked, so memory stays bounded.
_MAX_TRACKED_KEYS = 10_000


@dataclass(frozen=True)
class Rule:
    limit: int
    window_seconds: int


def parse_rules(spec: str) -> list[Rule]:
    """`"5/minute;40/day"` -> two rules. An empty string means no limit."""
    rules = []
    for part in filter(None, (piece.strip() for piece in spec.split(";"))):
        match = _RULE.match(part)
        if not match:
            raise ValueError(f"Invalid rate limit '{part}'. Use forms like '5/minute' or '40/day'.")
        rules.append(Rule(limit=int(match.group(1)), window_seconds=_UNIT_SECONDS[match.group(2)]))
    return rules


@dataclass
class SlidingWindowLimiter:
    """Counts requests per key over sliding windows. Not thread-safe on its
    own; `AIRateLimiter` holds the lock."""

    rules: list[Rule]
    _hits: dict[str, deque[float]] = field(default_factory=dict)

    @property
    def _longest_window(self) -> int:
        return max((rule.window_seconds for rule in self.rules), default=0)

    def retry_after(self, key: str, now: float) -> int | None:
        """Seconds until `key` may make another request, or None if it may now."""
        hits = self._hits.get(key, deque())
        while hits and hits[0] <= now - self._longest_window:
            hits.popleft()
        waits = []
        for rule in self.rules:
            in_window = [t for t in hits if t > now - rule.window_seconds]
            if len(in_window) < rule.limit:
                continue
            if rule.limit == 0:
                waits.append(rule.window_seconds)  # "0/day" turns the endpoint off
            else:
                # The oldest hit inside the window has to age out first.
                oldest = in_window[len(in_window) - rule.limit]
                waits.append(oldest + rule.window_seconds - now)
        return max(1, math.ceil(max(waits))) if waits else None

    def record(self, key: str, now: float) -> None:
        if len(self._hits) >= _MAX_TRACKED_KEYS and key not in self._hits:
            self._forget_idle(now)
        self._hits.setdefault(key, deque()).append(now)

    def _forget_idle(self, now: float) -> None:
        cutoff = now - self._longest_window
        for key in [k for k, hits in self._hits.items() if not hits or hits[-1] <= cutoff]:
            del self._hits[key]

    def reset(self) -> None:
        self._hits.clear()


class RateLimitedError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"

    def __init__(self, message: str, *, retry_after: int):
        super().__init__(message)
        self.headers = {"Retry-After": str(retry_after)}


class AIRateLimiter:
    """The per-client and global limits together, built from settings."""

    GLOBAL_KEY = "*"

    def __init__(self, per_client: str, global_limit: str):
        self.per_client = SlidingWindowLimiter(parse_rules(per_client))
        self.overall = SlidingWindowLimiter(parse_rules(global_limit))
        self._lock = Lock()

    def check(self, client: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            wait = self.per_client.retry_after(client, now)
            if wait is not None:
                raise RateLimitedError(
                    f"Too many AI requests. Try again in {_describe(wait)}.",
                    retry_after=wait,
                )
            wait = self.overall.retry_after(self.GLOBAL_KEY, now)
            if wait is not None:
                raise RateLimitedError(
                    f"The demo's AI allowance is used up for now. Try again in {_describe(wait)}.",
                    retry_after=wait,
                )
            self.per_client.record(client, now)
            self.overall.record(self.GLOBAL_KEY, now)

    def reset(self) -> None:
        with self._lock:
            self.per_client.reset()
            self.overall.reset()


def _describe(seconds: int) -> str:
    if seconds < 90:
        return f"{seconds} seconds"
    if seconds < 90 * 60:
        return f"{math.ceil(seconds / 60)} minutes"
    return f"{math.ceil(seconds / 3600)} hours"


def client_ip(request: Request) -> str:
    """The caller's IP. Behind Render's proxy the socket peer is the proxy,
    so the first address in X-Forwarded-For is used. A client can fake that
    header, which is why the global limit exists."""
    forwarded = request.headers.get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    if first:
        return first
    return request.client.host if request.client else "unknown"


def rate_limit_key(request: Request) -> str:
    """Whom an AI request counts against: the signed-in person when the
    request's company context set one (app/api/deps.py), else the IP."""
    key = getattr(request.state, "rate_limit_key", None)
    return key or f"ip:{client_ip(request)}"


_limiter: AIRateLimiter | None = None
_demo_limiter: AIRateLimiter | None = None


def get_ai_rate_limiter() -> AIRateLimiter:
    global _limiter
    if _limiter is None:
        settings = get_settings()
        _limiter = AIRateLimiter(settings.ai_rate_limit_per_ip, settings.ai_rate_limit_global)
    return _limiter


def get_demo_session_limiter() -> AIRateLimiter:
    global _demo_limiter
    if _demo_limiter is None:
        _demo_limiter = AIRateLimiter(get_settings().demo_session_rate_limit, "")
    return _demo_limiter


async def limit_ai_requests(request: Request) -> None:
    """FastAPI dependency for every route that calls a language model. List
    it after the company context so a signed-in person is counted on their
    own."""
    if not get_settings().ai_rate_limit_enabled:
        return
    get_ai_rate_limiter().check(rate_limit_key(request))


async def limit_demo_sessions(request: Request) -> None:
    """FastAPI dependency for POST /auth/demo."""
    if not get_settings().ai_rate_limit_enabled:
        return
    try:
        get_demo_session_limiter().check(f"ip:{client_ip(request)}")
    except RateLimitedError as exc:
        exc.message = "Too many demo sessions started from your network. Try again later."
        raise


# ---------------------------------------------------------------------------
# Other per-client limits: suppliers' quote pages, demo visitors' changes and
# emails per company. Each has its own counters, created on first use.
# ---------------------------------------------------------------------------
_named_limiters: dict[str, SlidingWindowLimiter] = {}
_named_lock = Lock()


def check_named_limit(name: str, spec: str, key: str, message: str, now: float | None = None) -> None:
    """Count one use of `name` by `key` against `spec` (e.g. "30/hour"),
    raising RateLimitedError with `message` once it's used up. Turned off,
    like the AI limits, by AI_RATE_LIMIT_ENABLED=false."""
    if not get_settings().ai_rate_limit_enabled or not spec:
        return
    now = time.monotonic() if now is None else now
    with _named_lock:
        limiter = _named_limiters.get(name)
        if limiter is None:
            limiter = _named_limiters[name] = SlidingWindowLimiter(parse_rules(spec))
        wait = limiter.retry_after(key, now)
        if wait is not None:
            raise RateLimitedError(f"{message} Try again in {_describe(wait)}.", retry_after=wait)
        limiter.record(key, now)


def reset_named_limits() -> None:
    with _named_lock:
        _named_limiters.clear()


async def limit_supplier_links(request: Request) -> None:
    """FastAPI dependency for the supplier quote pages, which need no sign-in."""
    check_named_limit(
        "supplier_link",
        get_settings().supplier_link_rate_limit,
        f"ip:{client_ip(request)}",
        "Too many requests from your network.",
    )
