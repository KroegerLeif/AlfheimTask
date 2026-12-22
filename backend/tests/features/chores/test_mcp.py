import unittest
from datetime import UTC, datetime
from typing import Any

import httpx2
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError
from fastmcp.utilities.asgi_transport import StreamingASGITransport, run_asgi_lifespan

from alfheim_task.core.settings import Settings
from alfheim_task.entrypoints.app import create_app
from tests.features.chores.fakes import (
    FixedClock,
    InMemoryChoreRepository,
    StubDatabaseManager,
    make_chore_service_scope,
)


def _test_settings() -> Settings:
    return Settings.model_validate(
        {
            "app_env": "test",
            "app_version": "0.1.0-test",
            "household_slug": "dobby",
            "tz": "Europe/Berlin",
            "api_base_path": "/api",
            "mcp_mount_path": "/mcp",
            "otel_enabled": False,
            "otel_service_name": "alfheim-task-test",
        }
    )


class TestChoresMcpTools(unittest.IsolatedAsyncioTestCase):
    async def test_chore_mcp_tools_require_auth_and_share_application_service(self) -> None:
        repo = InMemoryChoreRepository()
        clock = FixedClock(datetime(2026, 6, 1, 8, 0, tzinfo=UTC))
        app = create_app(
            settings=_test_settings(),
            database=StubDatabaseManager(),
            register_otel_globals=False,
            chore_service_scope=make_chore_service_scope(repo, clock=clock),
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
            anon_transport = StreamableHttpTransport(
                url="http://testserver/mcp",
                httpx_client_factory=http_client_factory,
            )
            async with Client(anon_transport) as anon_client:
                tools = await anon_client.list_tools()
                tool_names = {tool.name for tool in tools}
                self.assertTrue(
                    {
                        "system_health",
                        "chores_list",
                        "chores_get",
                        "chores_create",
                        "chores_update",
                        "chores_complete",
                        "chores_reopen",
                        "chores_archive",
                        "chores_list_completions",
                    }.issubset(tool_names)
                )

                with self.assertRaises(ToolError):
                    await anon_client.call_tool("chores_list", {})

            authed_transport = StreamableHttpTransport(
                url="http://testserver/mcp",
                headers={"X-Forwarded-User": "alice"},
                httpx_client_factory=http_client_factory,
            )
            async with Client(authed_transport) as client:
                created_res = await client.call_tool(
                    "chores_create",
                    {
                        "title": "Clean coffee machine",
                        "priority": "high",
                        "assignee": "alice",
                        "due_at": "2026-06-01T09:00:00Z",
                        "recurrence": {"type": "interval_days", "interval": 7},
                    },
                )
                chore_id = created_res.data["id"]
                self.assertEqual(created_res.data["household_slug"], "dobby")
                self.assertEqual(created_res.data["recurrence"]["anchor"], "completed_at")

                updated_res = await client.call_tool(
                    "chores_update",
                    {"chore_id": chore_id, "clear_assignee": True, "priority": "medium"},
                )
                self.assertIsNone(updated_res.data["assignee"])
                self.assertEqual(updated_res.data["priority"], "medium")

                clock.set(datetime(2026, 6, 3, 12, 0, tzinfo=UTC))
                completed_res = await client.call_tool(
                    "chores_complete",
                    {"chore_id": chore_id, "notes": "Descaled"},
                )
                self.assertEqual(completed_res.data["chore"]["status"], "open")
                self.assertEqual(completed_res.data["chore"]["due_at"], "2026-06-10T12:00:00Z")
                self.assertEqual(completed_res.data["completion"]["notes"], "Descaled")

                completions_res = await client.call_tool(
                    "chores_list_completions",
                    {"chore_id": chore_id},
                )
                self.assertEqual(len(completions_res.data["items"]), 1)

                # Verify REST API sees the exact same chore created/updated via MCP.
                async with httpx2.AsyncClient(transport=StreamingASGITransport(app)) as rest_client:
                    rest_resp = await rest_client.get(
                        f"http://testserver/api/chores/{chore_id}",
                        headers={"X-Forwarded-User": "alice"},
                    )
                    self.assertEqual(rest_resp.status_code, 200)
                    self.assertEqual(rest_resp.json()["completion_count"], 1)

                archived_res = await client.call_tool("chores_archive", {"chore_id": chore_id})
                self.assertEqual(archived_res.data["status"], "archived")

                reopened_res = await client.call_tool("chores_reopen", {"chore_id": chore_id})
                self.assertEqual(reopened_res.data["status"], "open")


if __name__ == "__main__":
    unittest.main()
