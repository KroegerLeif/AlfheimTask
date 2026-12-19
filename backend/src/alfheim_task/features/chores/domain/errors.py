"""Framework-agnostic domain exceptions for the chores feature."""

from __future__ import annotations


class ChoreDomainError(Exception):
    """Base exception for chore domain rule and lifecycle violations."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ChoreNotFoundError(ChoreDomainError):
    """Raised when a chore does not exist within the caller's household."""


class ChoreValidationError(ChoreDomainError):
    """Raised when chore fields or recurrence rules violate domain invariants."""


class ChoreStateError(ChoreDomainError):
    """Raised when an operation is invalid for the chore's current lifecycle state."""
