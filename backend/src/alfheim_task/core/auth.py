"""Reverse-proxy authentication and household context boundary (Variant A)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from fastapi import Request

from alfheim_task.core.errors import AuthenticationError, ConfigurationError
from alfheim_task.core.settings import Settings

AuthSource = Literal["proxy_header", "dev_bypass", "ha_webhook"]


@dataclass(frozen=True, slots=True)
class AuthContext:
    """Resolved request identity scoped to a household."""

    household_slug: str
    user_id: str
    auth_source: AuthSource


class AuthResolver:
    """Encapsulates identity resolution so future IAM/multi-household backends can swap cleanly."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._primary_header = settings.auth_user_header.lower()
        self._fallback_header = settings.auth_fallback_user_header.lower()

    def resolve_headers(self, headers: Mapping[str, str]) -> AuthContext:
        """Resolve an authenticated household user from HTTP headers or local dev bypass."""
        normalized = {key.lower(): value for key, value in headers.items()}

        for header_name in (self._primary_header, self._fallback_header):
            candidate = normalized.get(header_name, "").strip()
            if candidate:
                return AuthContext(
                    household_slug=self._settings.household_slug,
                    user_id=candidate,
                    auth_source="proxy_header",
                )

        if self._settings.dev_auth_bypass:
            # Defense-in-depth guard in case a Settings object is mutated after validation.
            if self._settings.app_env == "production":
                raise ConfigurationError(
                    "DEV_AUTH_BYPASS=true is forbidden when APP_ENV=production"
                )
            return AuthContext(
                household_slug=self._settings.household_slug,
                user_id=self._settings.dev_auth_user,
                auth_source="dev_bypass",
            )

        raise AuthenticationError("Missing authenticated reverse-proxy user header")

    def resolve_optional_headers(self, headers: Mapping[str, str]) -> AuthContext | None:
        """Return AuthContext when available without failing unauthenticated diagnostic probes."""
        try:
            return self.resolve_headers(headers)
        except AuthenticationError:
            return None


def get_auth_resolver(request: Request) -> AuthResolver:
    """FastAPI dependency returning the app-scoped AuthResolver."""
    return request.app.state.auth_resolver


def get_auth_context(request: Request) -> AuthContext:
    """FastAPI dependency resolving the caller's AuthContext from request headers."""
    return get_auth_resolver(request).resolve_headers(request.headers)
