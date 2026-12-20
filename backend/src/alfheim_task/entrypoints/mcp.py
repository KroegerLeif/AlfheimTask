"""Mounted FastMCP server sharing AlfheimTask core settings and auth context."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_headers

from alfheim_task.core.auth import AuthContext, AuthResolver
from alfheim_task.core.settings import Settings
from alfheim_task.features.chores.application.service import ChoreServiceScope
from alfheim_task.features.chores.mcp.tools import register_chore_tools
from alfheim_task.features.home_assistant.application.service import HomeAssistantServiceScope
from alfheim_task.features.home_assistant.mcp.tools import register_home_assistant_tools


def _proxy_headers(settings: Settings) -> dict[str, str]:
    # Opt proxy headers back in so FastMCP's default header filter preserves identity headers.
    include = {
        settings.auth_user_header.lower(),
        settings.auth_fallback_user_header.lower(),
    }
    return get_http_headers(include=include)


def resolve_mcp_auth_context(auth_resolver: AuthResolver, settings: Settings) -> AuthContext:
    """Resolve mandatory Variant A auth context for future authenticated MCP feature tools."""
    return auth_resolver.resolve_headers(_proxy_headers(settings))


def create_mcp_server(
    settings: Settings,
    auth_resolver: AuthResolver,
    *,
    chore_service_scope: ChoreServiceScope | None = None,
    home_assistant_service_scope: HomeAssistantServiceScope | None = None,
) -> FastMCP:
    """Create the mounted FastMCP server backed by shared core infrastructure."""
    mcp = FastMCP(name=settings.otel_service_name, version=settings.app_version)

    @mcp.tool(
        name="system_health",
        description="Read-only health probe reporting service metadata and household context.",
    )
    def system_health() -> dict[str, Any]:
        # Keep the foundation probe usable without headers while still surfacing identity when sent.
        auth_context = auth_resolver.resolve_optional_headers(_proxy_headers(settings))
        return {
            "status": "ok",
            "service": settings.otel_service_name,
            "version": settings.app_version,
            "environment": settings.app_env,
            "household_slug": settings.household_slug,
            "authenticated_user": auth_context.user_id if auth_context is not None else None,
            "auth_source": auth_context.auth_source if auth_context is not None else None,
        }

    if chore_service_scope is not None:
        register_chore_tools(
            mcp,
            settings=settings,
            auth_resolver=auth_resolver,
            service_scope=chore_service_scope,
            resolve_auth=resolve_mcp_auth_context,
        )

    if home_assistant_service_scope is not None:
        register_home_assistant_tools(
            mcp,
            settings=settings,
            auth_resolver=auth_resolver,
            service_scope=home_assistant_service_scope,
            resolve_auth=resolve_mcp_auth_context,
        )

    return mcp
