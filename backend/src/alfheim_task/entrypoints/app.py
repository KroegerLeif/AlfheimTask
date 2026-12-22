"""FastAPI ASGI application factory with mounted FastMCP server."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from alfheim_task.core.auth import AuthResolver
from alfheim_task.core.crypto import SecretCipher
from alfheim_task.core.database import DatabaseLifecycle, DatabaseManager
from alfheim_task.core.errors import register_exception_handlers
from alfheim_task.core.home_assistant import HomeAssistantClient, HttpxHomeAssistantClient
from alfheim_task.core.settings import Settings, load_settings
from alfheim_task.core.telemetry import TelemetryRuntime, configure_telemetry
from alfheim_task.entrypoints.mcp import create_mcp_server
from alfheim_task.features.chores.api.router import router as chores_router
from alfheim_task.features.chores.application.service import (
    ChoreServiceScope,
    build_database_chore_service_scope,
)
from alfheim_task.features.home_assistant.api.router import router as home_assistant_router
from alfheim_task.features.home_assistant.application.service import (
    CompletionCallbackDispatcher,
    HomeAssistantServiceScope,
    build_database_home_assistant_service_scope,
)


class HealthResponse(BaseModel):
    """Liveness response schema."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str


class ReadyResponse(BaseModel):
    """Readiness response schema."""

    status: Literal["ready", "not_ready"]
    database: Literal["ok", "unavailable"]


def create_app(
    settings: Settings | None = None,
    *,
    database: DatabaseLifecycle | None = None,
    telemetry: TelemetryRuntime | None = None,
    register_otel_globals: bool | None = None,
    chore_service_scope: ChoreServiceScope | None = None,
    home_assistant_service_scope: HomeAssistantServiceScope | None = None,
    ha_client: HomeAssistantClient | None = None,
    callback_dispatcher: CompletionCallbackDispatcher | None = None,
) -> FastAPI:
    """Create and configure the single ASGI service (FastAPI + mounted FastMCP)."""
    resolved_settings = settings or load_settings()
    should_register_globals = (
        resolved_settings.app_env != "test"
        if register_otel_globals is None
        else register_otel_globals
    )
    telemetry_runtime = telemetry or configure_telemetry(
        resolved_settings,
        register_globals=should_register_globals,
    )
    database_manager: DatabaseLifecycle = database or DatabaseManager(resolved_settings)
    auth_resolver = AuthResolver(resolved_settings)
    secret_cipher = SecretCipher(resolved_settings.app_encryption_key)
    resolved_ha_client: HomeAssistantClient = ha_client or HttpxHomeAssistantClient(
        base_url=resolved_settings.ha_base_url,
        api_token=resolved_settings.ha_api_token,
        allowed_hosts=resolved_settings.parsed_ha_allowed_hosts,
        timeout_seconds=resolved_settings.ha_callback_timeout_seconds,
        max_retries=resolved_settings.ha_callback_max_retries,
        tracer_provider=telemetry_runtime.tracer_provider,
        meter_provider=telemetry_runtime.meter_provider,
    )
    resolved_ha_service_scope = (
        home_assistant_service_scope
        or build_database_home_assistant_service_scope(
            database_manager,
            tz_name=resolved_settings.tz,
            ha_client=resolved_ha_client,
            callback_enabled=resolved_settings.ha_callback_enabled,
            allow_auto_create_rules=resolved_settings.ha_allow_auto_create_rules,
            env_base_url=resolved_settings.ha_base_url,
            env_api_token=resolved_settings.ha_api_token,
            env_webhook_secret=resolved_settings.ha_webhook_secret,
            allowed_hosts=resolved_settings.parsed_ha_allowed_hosts,
            secret_cipher=secret_cipher,
            tracer_provider=telemetry_runtime.tracer_provider,
            meter_provider=telemetry_runtime.meter_provider,
        )
    )
    resolved_callback_dispatcher = callback_dispatcher or CompletionCallbackDispatcher(
        resolved_ha_service_scope
    )
    resolved_chore_service_scope = chore_service_scope or build_database_chore_service_scope(
        database_manager,
        tz_name=resolved_settings.tz,
        on_chore_completed=resolved_callback_dispatcher.on_chore_completed,
    )

    mcp_server = create_mcp_server(
        resolved_settings,
        auth_resolver,
        chore_service_scope=resolved_chore_service_scope,
        home_assistant_service_scope=resolved_ha_service_scope,
    )
    # Mount with internal path "/" so the final endpoint lives directly under MCP_MOUNT_PATH.
    mcp_app = mcp_server.http_app(path="/")

    @asynccontextmanager
    async def app_lifespan(target_app: FastAPI) -> AsyncGenerator[None]:
        # Nest FastMCP's lifespan explicitly without yielding a state dict so all ASGI runners work.
        async with mcp_app.lifespan(target_app):
            try:
                yield
            finally:
                # Drain in-flight callbacks before closing HTTP/DB/telemetry resources.
                await resolved_callback_dispatcher.drain()
                await resolved_ha_client.aclose()
                await database_manager.dispose()
                telemetry_runtime.shutdown()

    app = FastAPI(
        title="AlfheimTask API",
        version=resolved_settings.app_version,
        lifespan=app_lifespan,
    )

    app.state.settings = resolved_settings
    app.state.database = database_manager
    app.state.auth_resolver = auth_resolver
    app.state.telemetry = telemetry_runtime
    app.state.mcp = mcp_server
    app.state.chore_service_scope = resolved_chore_service_scope
    app.state.home_assistant_service_scope = resolved_ha_service_scope
    app.state.ha_client = resolved_ha_client
    app.state.ha_callback_dispatcher = resolved_callback_dispatcher

    register_exception_handlers(app)
    telemetry_runtime.instrument_fastapi(app)

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            service=resolved_settings.otel_service_name,
            version=resolved_settings.app_version,
            environment=resolved_settings.app_env,
        )

    @app.get(
        "/ready",
        response_model=ReadyResponse,
        responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadyResponse}},
        tags=["system"],
    )
    async def ready(request: Request) -> JSONResponse:
        db_manager: DatabaseManager = request.app.state.database
        readiness = await db_manager.check_readiness()
        if readiness.ready:
            payload = ReadyResponse(status="ready", database="ok")
            return JSONResponse(status_code=status.HTTP_200_OK, content=payload.model_dump())
        payload = ReadyResponse(status="not_ready", database="unavailable")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )

    app.include_router(chores_router, prefix=resolved_settings.api_base_path)
    app.include_router(home_assistant_router, prefix=resolved_settings.api_base_path)
    app.mount(resolved_settings.mcp_mount_path, mcp_app)
    return app
