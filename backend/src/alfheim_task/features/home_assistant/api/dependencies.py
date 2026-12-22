"""FastAPI dependencies, webhook secret verification, and error translation for HA routes."""

from __future__ import annotations

import hmac
from collections.abc import AsyncIterator, Generator
from contextlib import contextmanager

from fastapi import Request

from alfheim_task.core.auth import AuthContext
from alfheim_task.core.errors import AlfheimError
from alfheim_task.core.settings import Settings
from alfheim_task.features.chores.api.dependencies import map_chore_domain_error
from alfheim_task.features.chores.domain.errors import ChoreDomainError
from alfheim_task.features.home_assistant.application.service import (
    HomeAssistantService,
    HomeAssistantServiceScope,
)
from alfheim_task.features.home_assistant.domain.errors import (
    AutomationRuleConflictError,
    AutomationRuleNotFoundError,
    AutomationValidationError,
    HomeAssistantDomainError,
    IntegrationDecryptionError,
    IntegrationEncryptionUnavailableError,
    WebhookAuthenticationError,
    WebhookHouseholdMismatchError,
    WebhookIdempotencyConflictError,
    WebhookUnconfiguredError,
)


async def get_home_assistant_service(request: Request) -> AsyncIterator[HomeAssistantService]:
    """FastAPI dependency yielding a request-scoped HomeAssistantService."""
    scope: HomeAssistantServiceScope = request.app.state.home_assistant_service_scope
    async with scope() as service:
        yield service


def _extract_webhook_secret(request: Request, *, header_name: str) -> str | None:
    direct = request.headers.get(header_name, "").strip()
    if direct:
        return direct

    authorization = request.headers.get("authorization", "").strip()
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer":
            candidate = token.strip()
            if candidate:
                return candidate
    return None


async def verify_ha_webhook_auth(request: Request) -> AuthContext:
    """Authenticate an inbound Home Assistant webhook using dynamic DB-over-.env secret lookup."""
    settings: Settings = request.app.state.settings
    scope: HomeAssistantServiceScope = request.app.state.home_assistant_service_scope
    with translate_home_assistant_errors():
        async with scope() as service:
            expected_secret = await service.resolve_webhook_secret(
                settings.household_slug,
                fallback_secret=settings.ha_webhook_secret,
            )
    if not expected_secret:
        raise map_home_assistant_domain_error(
            WebhookUnconfiguredError("Inbound Home Assistant webhook secret is not configured")
        )

    provided = _extract_webhook_secret(request, header_name=settings.ha_webhook_header)
    if provided is None or not hmac.compare_digest(
        provided.encode("utf-8"),
        expected_secret.encode("utf-8"),
    ):
        raise map_home_assistant_domain_error(
            WebhookAuthenticationError("Invalid or missing Home Assistant webhook secret")
        )

    return AuthContext(
        household_slug=settings.household_slug,
        user_id="ha:home-assistant",
        auth_source="ha_webhook",
    )


def map_home_assistant_domain_error(exc: HomeAssistantDomainError) -> AlfheimError:
    """Translate Home Assistant domain errors into structured AlfheimError HTTP responses."""
    if isinstance(exc, AutomationRuleNotFoundError):
        return AlfheimError(exc.message, code="automation_rule_not_found", status_code=404)
    if isinstance(exc, AutomationRuleConflictError):
        return AlfheimError(exc.message, code="automation_rule_conflict", status_code=409)
    if isinstance(exc, WebhookIdempotencyConflictError):
        return AlfheimError(exc.message, code="webhook_idempotency_conflict", status_code=409)
    if isinstance(exc, AutomationValidationError):
        return AlfheimError(exc.message, code="automation_validation_error", status_code=422)
    if isinstance(exc, WebhookAuthenticationError):
        return AlfheimError(exc.message, code="ha_webhook_authentication_failed", status_code=401)
    if isinstance(exc, WebhookHouseholdMismatchError):
        return AlfheimError(exc.message, code="webhook_household_mismatch", status_code=403)
    if isinstance(exc, WebhookUnconfiguredError):
        return AlfheimError(exc.message, code="ha_webhook_unconfigured", status_code=503)
    if isinstance(exc, IntegrationEncryptionUnavailableError):
        return AlfheimError(exc.message, code="ha_encryption_unavailable", status_code=503)
    if isinstance(exc, IntegrationDecryptionError):
        return AlfheimError(exc.message, code="ha_secret_decryption_failed", status_code=500)
    return AlfheimError(exc.message, code="home_assistant_error", status_code=400)


@contextmanager
def translate_home_assistant_errors() -> Generator[None]:
    """Translate Home Assistant and delegated chore domain exceptions into AlfheimError."""
    try:
        yield
    except HomeAssistantDomainError as exc:
        raise map_home_assistant_domain_error(exc) from exc
    except ChoreDomainError as exc:
        raise map_chore_domain_error(exc) from exc
