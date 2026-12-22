"""Typed environment-driven application settings."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from alfheim_task.core.crypto import MIN_ENCRYPTION_KEY_LENGTH
from alfheim_task.core.home_assistant import parse_allowed_hosts, validate_ha_base_url

AppEnv = Literal["development", "test", "production"]
OtelExporterMode = Literal["otlp", "console", "none"]

_SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_ALLOWED_LOG_LEVELS = frozenset({"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"})


def _normalize_mount_path(raw: str, *, field_name: str) -> str:
    value = raw.strip()
    if not value:
        raise ValueError(f"{field_name} must not be empty")
    if not value.startswith("/"):
        value = f"/{value}"
    if len(value) > 1:
        value = value.rstrip("/")
    return value


class Settings(BaseSettings):
    """Backend runtime configuration sourced from environment variables and `.env`."""

    # Ignore non-backend keys (Compose, frontend, Home Assistant) present in the shared root .env.
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: AppEnv = "development"
    app_version: str = "0.1.0-dev"
    tz: str = "Europe/Berlin"

    household_slug: str = "dobby"
    auth_user_header: str = "X-Forwarded-User"
    auth_fallback_user_header: str = "X-Auth-Request-User"
    dev_auth_bypass: bool = False
    dev_auth_user: str = "dev-user"
    app_encryption_key: str = ""

    database_url: str = "postgresql+psycopg://alfheim_task:change-me@postgres:5432/alfheim_task"
    database_pool_pre_ping: bool = True
    database_readiness_timeout_seconds: float = Field(default=2.0, gt=0.0, le=30.0)

    backend_host: str = "0.0.0.0"
    backend_port: int = Field(default=8000, ge=1, le=65535)
    api_base_path: str = "/api"
    mcp_mount_path: str = "/mcp"

    otel_enabled: bool = True
    otel_service_name: str = "alfheim-task-backend"
    otel_exporter_otlp_protocol: str = "http/protobuf"
    otel_exporter_otlp_endpoint: str = "http://otel-collector:4318"
    otel_logs_exporter: OtelExporterMode = "otlp"
    otel_traces_exporter: OtelExporterMode = "otlp"
    otel_metrics_exporter: OtelExporterMode = "otlp"
    otel_log_level: str = "INFO"

    ha_base_url: str = "http://homeassistant.local:8123"
    ha_webhook_header: str = "X-HA-Webhook-Secret"
    ha_webhook_secret: str = ""
    ha_allow_auto_create_rules: bool = False
    ha_api_token: str = ""
    ha_callback_enabled: bool = False
    ha_callback_timeout_seconds: float = Field(default=3.0, ge=0.5, le=15.0)
    ha_callback_max_retries: int = Field(default=2, ge=0, le=5)
    ha_allowed_hosts: str = ""

    @property
    def parsed_ha_allowed_hosts(self) -> tuple[str, ...]:
        """Return normalized host entries from HA_ALLOWED_HOSTS."""
        return parse_allowed_hosts(self.ha_allowed_hosts)

    @field_validator("tz")
    @classmethod
    def _validate_tz(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("TZ must not be blank")
        try:
            ZoneInfo(normalized)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid IANA timezone for TZ: {value!r}") from exc
        return normalized

    @field_validator("household_slug")
    @classmethod
    def _validate_household_slug(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not _SLUG_PATTERN.match(normalized):
            raise ValueError(
                "HOUSEHOLD_SLUG must start with an alphanumeric character and contain only "
                "lowercase letters, digits, hyphens, or underscores"
            )
        return normalized

    @field_validator(
        "auth_user_header",
        "auth_fallback_user_header",
        "dev_auth_user",
        "ha_webhook_header",
    )
    @classmethod
    def _validate_non_empty_string(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Configuration value must not be blank")
        return normalized

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized.startswith("postgresql+psycopg://"):
            raise ValueError(
                "DATABASE_URL must use the async psycopg v3 dialect ('postgresql+psycopg://...')"
            )
        return normalized

    @field_validator("api_base_path")
    @classmethod
    def _validate_api_base_path(cls, value: str) -> str:
        return _normalize_mount_path(value, field_name="API_BASE_PATH")

    @field_validator("mcp_mount_path")
    @classmethod
    def _validate_mcp_mount_path(cls, value: str) -> str:
        return _normalize_mount_path(value, field_name="MCP_MOUNT_PATH")

    @field_validator("otel_exporter_otlp_protocol")
    @classmethod
    def _validate_otlp_protocol(cls, value: str) -> str:
        normalized = value.strip().lower()
        # Only the HTTP/protobuf exporter is bundled to keep runtime dependencies minimal.
        if normalized != "http/protobuf":
            raise ValueError(
                "Unsupported OTEL_EXPORTER_OTLP_PROTOCOL "
                f"{value!r}; only 'http/protobuf' is supported"
            )
        return normalized

    @field_validator("otel_log_level")
    @classmethod
    def _validate_otel_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in _ALLOWED_LOG_LEVELS:
            allowed = ", ".join(sorted(_ALLOWED_LOG_LEVELS))
            raise ValueError(f"OTEL_LOG_LEVEL must be one of: {allowed}")
        return normalized

    @model_validator(mode="after")
    def _validate_cross_field_invariants(self) -> Settings:
        if self.app_env == "production" and self.dev_auth_bypass:
            raise ValueError("DEV_AUTH_BYPASS=true is forbidden when APP_ENV=production")
        if self.api_base_path == self.mcp_mount_path:
            raise ValueError("API_BASE_PATH and MCP_MOUNT_PATH must not be identical")

        self.ha_base_url = validate_ha_base_url(
            self.ha_base_url,
            allowed_hosts=self.parsed_ha_allowed_hosts,
        )

        encryption_key = self.app_encryption_key.strip()
        self.app_encryption_key = encryption_key
        if encryption_key:
            if encryption_key.lower() == "change-me":
                raise ValueError("APP_ENCRYPTION_KEY must not be set to 'change-me'")
            if len(encryption_key) < MIN_ENCRYPTION_KEY_LENGTH:
                raise ValueError(
                    f"APP_ENCRYPTION_KEY must be at least {MIN_ENCRYPTION_KEY_LENGTH} characters "
                    "when set"
                )

        if self.app_env == "production":
            webhook_secret = self.ha_webhook_secret.strip()
            # Allow blank HA_WEBHOOK_SECRET for zero-HA installs; reject literal placeholders.
            if webhook_secret.lower() == "change-me":
                raise ValueError(
                    "HA_WEBHOOK_SECRET must not be set to the placeholder 'change-me' "
                    "when APP_ENV=production"
                )
            api_token = self.ha_api_token.strip()
            if api_token.lower() == "change-me":
                raise ValueError(
                    "HA_API_TOKEN must not be set to the placeholder 'change-me' "
                    "when APP_ENV=production"
                )
            if self.ha_callback_enabled and not api_token:
                raise ValueError(
                    "HA_API_TOKEN must be set to a non-placeholder token when "
                    "HA_CALLBACK_ENABLED=true and APP_ENV=production"
                )
        return self


def load_settings(*, env_file: str | Path | None = ".env") -> Settings:
    """Load and validate application settings from environment variables and an optional file."""
    return Settings(_env_file=env_file)  # type: ignore[call-arg]
