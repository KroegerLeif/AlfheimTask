"""Cross-cutting backend infrastructure modules."""

from alfheim_task.core.auth import AuthContext, AuthResolver, get_auth_context, get_auth_resolver
from alfheim_task.core.database import (
    NAMING_CONVENTION,
    Base,
    DatabaseLifecycle,
    DatabaseManager,
    DatabaseReadiness,
    get_db_session,
)
from alfheim_task.core.errors import (
    AlfheimError,
    AuthenticationError,
    ConfigurationError,
    DatabaseUnavailableError,
    register_exception_handlers,
)
from alfheim_task.core.settings import Settings, load_settings
from alfheim_task.core.telemetry import TelemetryRuntime, configure_telemetry

__all__ = [
    "AlfheimError",
    "AuthContext",
    "AuthResolver",
    "AuthenticationError",
    "Base",
    "ConfigurationError",
    "DatabaseLifecycle",
    "DatabaseManager",
    "DatabaseReadiness",
    "DatabaseUnavailableError",
    "NAMING_CONVENTION",
    "Settings",
    "TelemetryRuntime",
    "configure_telemetry",
    "get_auth_context",
    "get_auth_resolver",
    "get_db_session",
    "load_settings",
    "register_exception_handlers",
]
