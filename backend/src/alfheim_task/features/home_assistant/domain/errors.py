"""Framework-agnostic domain exceptions for Home Assistant integration."""

from __future__ import annotations


class HomeAssistantDomainError(Exception):
    """Base exception for Home Assistant automation rule and webhook errors."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AutomationRuleNotFoundError(HomeAssistantDomainError):
    """Raised when an automation rule does not exist within the caller's household."""


class AutomationRuleConflictError(HomeAssistantDomainError):
    """Raised when creating or updating a rule conflicts with an existing external_key."""


class AutomationValidationError(HomeAssistantDomainError):
    """Raised when automation rule fields, triggers, or callback targets are invalid."""


class WebhookAuthenticationError(HomeAssistantDomainError):
    """Raised when an inbound Home Assistant webhook secret is missing or invalid."""


class WebhookUnconfiguredError(HomeAssistantDomainError):
    """Raised when inbound Home Assistant webhooks are called without a configured secret."""


class WebhookIdempotencyConflictError(HomeAssistantDomainError):
    """Raised when an idempotency key is replayed with a conflicting payload or in flight."""


class WebhookHouseholdMismatchError(HomeAssistantDomainError):
    """Raised when an inbound webhook specifies a household_slug outside this deployment."""


class IntegrationEncryptionUnavailableError(HomeAssistantDomainError):
    """Raised when saving or decrypting HA secrets without APP_ENCRYPTION_KEY configured."""


class IntegrationDecryptionError(HomeAssistantDomainError):
    """Raised when a stored encrypted Home Assistant secret cannot be authenticated."""
