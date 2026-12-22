import unittest
from typing import Any

import httpx2
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.utilities.asgi_transport import StreamingASGITransport, run_asgi_lifespan

from alfheim_task.core.database import DatabaseReadiness
from alfheim_task.core.settings import Settings
from alfheim_task.entrypoints.app import create_app


class _StubDatabaseManager:
    async def check_readiness(self, *, timeout_seconds: float | None = None) -> DatabaseReadiness:
        del timeout_seconds
        return DatabaseReadiness(ready=True, detail="ok")

    async def dispose(self) -> None:
        return None


def _test_settings() -> Settings:
    return Settings.model_validate(
        {
            "app_env": "test",
            "app_version": "0.1.0-test",
            "household_slug": "dobby",
            "mcp_mount_path": "/mcp",
            "otel_enabled": False,
            "otel_service_name": "alfheim-task-test",
        }
    )


class TestMountedFastMcp(unittest.IsolatedAsyncioTestCase):
    async def test_mounted_mcp_tool_serves_health_and_shares_core_context(self) -> None:
        app = create_app(
            settings=_test_settings(),
            database=_StubDatabaseManager(),
            register_otel_globals=False,
        )

        def http_client_factory(
            headers: dict[str, str] | None = None,
            timeout: httpx2.Timeout | None = None,
            auth: httpx2.Auth | None = None,
            **kwargs: Any,
        ) -> httpx2.AsyncClient:
            return httpx2.AsyncClient(
                transport=StreamingASGITransport(app),
                headers=headers,
                timeout=timeout,
                auth=auth,
                **kwargs,
            )

        async with run_asgi_lifespan(app):
            anonymous_transport = StreamableHttpTransport(
                url="http://testserver/mcp",
                httpx_client_factory=http_client_factory,
            )
            async with Client(anonymous_transport) as client:
                tools = await client.list_tools()
                tool_names = [tool.name for tool in tools]
                self.assertIn("system_health", tool_names)

                result = await client.call_tool("system_health", {})
                self.assertEqual(
                    result.data,
                    {
                        "status": "ok",
                        "service": "alfheim-task-test",
                        "version": "0.1.0-test",
                        "environment": "test",
                        "household_slug": "dobby",
                        "authenticated_user": None,
                        "auth_source": None,
                    },
                )

            authed_transport = StreamableHttpTransport(
                url="http://testserver/mcp",
                headers={"X-Forwarded-User": "alice"},
                httpx_client_factory=http_client_factory,
            )
            async with Client(authed_transport) as client:
                result = await client.call_tool("system_health", {})
                self.assertEqual(result.data["authenticated_user"], "alice")
                self.assertEqual(result.data["auth_source"], "proxy_header")
                self.assertEqual(result.data["household_slug"], "dobby")


if __name__ == "__main__":
    unittest.main()
