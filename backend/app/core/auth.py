"""
Checking who is calling.

Every request carries `Authorization: Bearer <token>`. Two kinds of token
are accepted, told apart by their issuer (`iss`), each with its own key and
algorithm so one can never pass for the other:

- **Signed-in people.** The login provider (Neon Auth) signs short-lived
  tokens with an asymmetric key. The API fetches the provider's public keys
  from AUTH_JWKS_URL, caches them, and accepts only tokens from AUTH_ISSUER
  for AUTH_AUDIENCE.
- **"Try the demo" visitors.** POST /auth/demo hands out a token the API
  signs itself (HS256, DEMO_SESSION_SECRET). It always means the shared demo
  user in the Demo Company; nothing else can be reached with it.

Who someone is comes from the provider. What they may do (their companies,
roles and approval limits) lives in our own tables; see app/api/deps.py.
"""

from __future__ import annotations

import asyncio
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

import jwt

from app.core.config import Settings, get_settings
from app.core.exceptions import NotAuthenticatedError, ServiceUnavailableError

DEMO_ISSUER = "procurenix-demo"
DEMO_AUDIENCE = "procurenix-api"
DEMO_SUBJECT_PREFIX = "demo:"
_DEMO_ALGORITHM = "HS256"
# Asymmetric only: a provider token is never checked with a shared secret.
PROVIDER_ALGORITHMS = ["EdDSA", "ES256", "RS256"]
# Allowance for clock differences between the provider and this server.
LEEWAY_SECONDS = 30

KeyResolver = Callable[[str], Any]


@dataclass(frozen=True)
class Identity:
    """Who a valid token says the caller is."""

    subject: str
    email: str | None = None
    email_verified: bool = False
    name: str | None = None

    @property
    def is_demo(self) -> bool:
        return self.subject.startswith(DEMO_SUBJECT_PREFIX)

    @property
    def demo_session_id(self) -> str | None:
        return self.subject.removeprefix(DEMO_SUBJECT_PREFIX) if self.is_demo else None


class TokenVerifier:
    """Checks tokens and issues demo sessions. One per process
    (`get_token_verifier`); tests build their own with a fixed key."""

    def __init__(self, settings: Settings, provider_key: KeyResolver | None = None):
        self._issuer = settings.auth_issuer
        self._audience = settings.auth_audience or settings.auth_issuer
        self._demo_secret = settings.demo_session_secret or secrets.token_urlsafe(48)
        self._demo_lifetime = timedelta(hours=settings.demo_session_hours)
        self._demo_enabled = settings.demo_mode
        self._provider_key = provider_key
        if provider_key is None and settings.auth_jwks_url:
            client = jwt.PyJWKClient(settings.auth_jwks_url, cache_keys=True, lifespan=3600, timeout=10)
            self._provider_key = lambda token: client.get_signing_key_from_jwt(token).key

    @property
    def accepts_provider_tokens(self) -> bool:
        return self._provider_key is not None and bool(self._issuer)

    async def verify(self, token: str) -> Identity:
        try:
            issuer = jwt.decode(token, options={"verify_signature": False}).get("iss")
        except jwt.PyJWTError:
            raise NotAuthenticatedError("Your sign-in token is not valid. Sign in again.") from None

        if issuer == DEMO_ISSUER and self._demo_enabled:
            return self._verify_demo(token)
        if issuer and issuer == self._issuer and self.accepts_provider_tokens:
            return await self._verify_provider(token)
        raise NotAuthenticatedError("Your sign-in token is not valid. Sign in again.")

    def _verify_demo(self, token: str) -> Identity:
        try:
            claims = jwt.decode(
                token,
                self._demo_secret,
                algorithms=[_DEMO_ALGORITHM],
                issuer=DEMO_ISSUER,
                audience=DEMO_AUDIENCE,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.ExpiredSignatureError:
            raise NotAuthenticatedError(
                "Your demo session has ended. Start a new one.", code="session_expired"
            ) from None
        except jwt.PyJWTError:
            raise NotAuthenticatedError("Your demo session is not valid. Start a new one.") from None
        subject = str(claims["sub"])
        if not subject.startswith(DEMO_SUBJECT_PREFIX):
            raise NotAuthenticatedError("Your demo session is not valid. Start a new one.")
        return Identity(subject=subject, name="Demo User")

    async def _verify_provider(self, token: str) -> Identity:
        assert self._provider_key is not None
        try:
            # Fetching the key set is blocking network I/O on a cache miss.
            key = await asyncio.to_thread(self._provider_key, token)
        except jwt.PyJWKClientConnectionError:
            raise ServiceUnavailableError(
                "Can't reach the sign-in service right now. Try again shortly.", code="auth_unavailable"
            ) from None
        except jwt.PyJWTError:
            raise NotAuthenticatedError("Your sign-in token is not valid. Sign in again.") from None

        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=PROVIDER_ALGORITHMS,
                issuer=self._issuer,
                audience=self._audience,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "iss", "sub"]},
            )
        except jwt.ExpiredSignatureError:
            raise NotAuthenticatedError("Your sign-in has expired. Sign in again.", code="session_expired") from None
        except jwt.PyJWTError:
            raise NotAuthenticatedError("Your sign-in token is not valid. Sign in again.") from None

        subject = str(claims["sub"])
        if subject.startswith(DEMO_SUBJECT_PREFIX):
            raise NotAuthenticatedError("Your sign-in token is not valid. Sign in again.")
        email = claims.get("email")
        return Identity(
            subject=subject,
            email=email.strip().lower() if isinstance(email, str) and email.strip() else None,
            email_verified=claims.get("emailVerified", claims.get("email_verified")) is True,
            name=(claims.get("name") or "").strip() or None,
        )

    def issue_demo_token(self) -> tuple[str, datetime]:
        """A new demo session: the token and when it expires."""
        now = datetime.now(UTC)
        expires_at = now + self._demo_lifetime
        token = jwt.encode(
            {
                "iss": DEMO_ISSUER,
                "aud": DEMO_AUDIENCE,
                "sub": f"{DEMO_SUBJECT_PREFIX}{uuid.uuid4()}",
                "iat": now,
                "exp": expires_at,
            },
            self._demo_secret,
            algorithm=_DEMO_ALGORITHM,
        )
        return token, expires_at


@lru_cache
def get_token_verifier() -> TokenVerifier:
    return TokenVerifier(get_settings())
