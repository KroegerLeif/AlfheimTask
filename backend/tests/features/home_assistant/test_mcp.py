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
from tests.features.home_assistant.fakes import (
    InMemoryAutomationRepository,
    RecordingHomeAssistantClient,
    make_home_assistant_service_scope,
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
            "ha_webhook_secret": "ha-mcp-secret",
            "ha_callback_enabled": True,
        }
    )


class TestHomeAssistantMcpTools(unittest.IsolatedAsyncioTestCase):
    async def test_ha_mcp_tools_require_auth_and_share_application_service(self) -> None:
        chore_repo = InMemoryChoreRepository()
        automation_repo = InMemoryAutomationRepository()
        ha_client = RecordingHomeAssistantClient()
        clock = FixedClock(datetime(2026, 6, 1, 8, 0, tzinfo=UTC))

        app = create_app(
            settings=_test_settings(),
            database=StubDatabaseManager(),
            register_otel_globals=False,
            chore_service_scope=make_chore_service_scope(chore_repo, clock=clock),
            home_assistant_service_scope=make_home_assistant_service_scope(
                automation_repo,
                chore_repo,
                ha_client=ha_client,
                callback_enabled=True,
                clock=clock,
            ),
            ha_client=ha_client,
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
                        "ha_rules_list",
                        "ha_rules_get",
                        "ha_rules_create",
                        "ha_rules_update",
                        "ha_rules_delete",
                        "ha_rules_test",
                        "ha_events_list",
                    }.issubset(tool_names)
                )
                with self.assertRaises(ToolError):
                    await anon_client.call_tool("ha_rules_list", {})

            authed_transport = StreamableHttpTransport(
                url="http://testserver/mcp",
                headers={"X-Forwarded-User": "alice"},
                httpx_client_factory=http_client_factory,
            )
            async with Client(authed_transport) as client:
                created = await client.call_tool(
                    "ha_rules_create",
                    {
                        "external_key": "appliance.washer.finished",
                        "name": "Washer Finished",
                        "default_title": "Hang laundry",
                        "default_priority": "high",
                        "callback": {
                            "type": "webhook",
                            "webhook_id": "washer_done_hook",
                        },
                    },
                )
                rule_id = created.data["id"]
                self.assertEqual(created.data["external_key"], "appliance.washer.finished")

                fetched = await client.call_tool(
                    "ha_rules_get",
                    {"external_key": "appliance.washer.finished"},
                )
                self.assertEqual(fetched.data["id"], rule_id)

                dry_test = await client.call_tool(
                    "ha_rules_test",
                    {"rule_id": rule_id, "dry_run": True},
                )
                self.assertEqual(dry_test.data["predicted_action"], "would_create")

                live_test = await client.call_tool(
                    "ha_rules_test",
                    {"rule_id": rule_id, "dry_run": False, "invoke_callback": True},
                )
                self.assertFalse(live_test.data["dry_run"])
                self.assertEqual(live_test.data["chore"]["title"], "Hang laundry")
                self.assertTrue(live_test.data["callback_result"]["delivered"])

                events = await client.call_tool(
                    "ha_events_list",
                    {"external_key": "appliance.washer.finished"},
                )
                self.assertEqual(events.data["total"], 1)

                updated = await client.call_tool(
                    "ha_rules_update",
                    {"rule_id": rule_id, "enabled": False},
                )
                self.assertFalse(updated.data["enabled"])

                deleted = await client.call_tool("ha_rules_delete", {"rule_id": rule_id})
                self.assertTrue(deleted.data["deleted"])


if __name__ == "__main__":
    unittest.main()
