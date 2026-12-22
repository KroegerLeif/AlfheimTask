import unittest

import httpx

from alfheim_task.core.home_assistant import (
    HttpxHomeAssistantClient,
    validate_ha_base_url,
    validate_service_target,
    validate_webhook_id,
)


class TestHomeAssistantClientBoundary(unittest.IsolatedAsyncioTestCase):
    def test_validate_ha_base_url_enforces_local_and_ssrf_guardrails(self) -> None:
        self.assertEqual(
            validate_ha_base_url("http://homeassistant.local:8123/"),
            "http://homeassistant.local:8123",
        )
        self.assertEqual(
            validate_ha_base_url("http://192.168.1.50:8123"),
            "http://192.168.1.50:8123",
        )
        self.assertEqual(
            validate_ha_base_url("http://100.64.10.5:8123"),
            "http://100.64.10.5:8123",
        )
        self.assertEqual(
            validate_ha_base_url("http://homeassistant:8123"),
            "http://homeassistant:8123",
        )
        self.assertEqual(
            validate_ha_base_url(
                "https://ha.custom.example",
                allowed_hosts=("*.custom.example",),
            ),
            "https://ha.custom.example",
        )

        for bad_url in (
            "",
            "ftp://homeassistant.local:8123",
            "http://user:pass@homeassistant.local:8123",
            "http://homeassistant.local:8123?foo=bar",
            "http://169.254.169.254",
            "http://metadata.google.internal",
            "https://8.8.8.8:8123",
            "https://public.example.com",
        ):
            with self.assertRaises(ValueError, msg=f"Expected rejection for {bad_url!r}"):
                validate_ha_base_url(bad_url)

        with self.assertRaises(ValueError):
            validate_ha_base_url(
                "http://homeassistant.local:8123",
                allowed_hosts=("192.168.1.50",),
            )

    def test_validates_webhook_and_service_segments_against_path_injection(self) -> None:
        self.assertEqual(validate_webhook_id("alfheim_chore_done-1"), "alfheim_chore_done-1")
        self.assertEqual(validate_service_target("Notify", "Mobile_App"), ("notify", "mobile_app"))

        for bad_id in ("", "../admin", "hook/nested", "has space"):
            with self.assertRaises(ValueError):
                validate_webhook_id(bad_id)

        with self.assertRaises(ValueError):
            validate_service_target("../core", "restart")
        with self.assertRaises(ValueError):
            validate_service_target("notify", "bad-name")

    async def test_trigger_webhook_retries_on_transient_errors_and_succeeds(self) -> None:
        attempts = 0
        sleeps: list[float] = []

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            self.assertEqual(
                str(request.url),
                "http://homeassistant.local:8123/api/webhook/alfheim_done",
            )
            if attempts == 1:
                raise httpx.ConnectTimeout("timeout")
            if attempts == 2:
                return httpx.Response(503, text="restarting")
            return httpx.Response(200, json={"ok": True})

        async def fake_sleep(seconds: float) -> None:
            sleeps.append(seconds)

        client = HttpxHomeAssistantClient(
            base_url="http://homeassistant.local:8123",
            max_retries=2,
            backoff_base_seconds=0.1,
            transport=httpx.MockTransport(handler),
            sleep=fake_sleep,
        )
        try:
            result = await client.trigger_webhook("alfheim_done", {"event": "chore_completed"})
        finally:
            await client.aclose()

        self.assertTrue(result.delivered)
        self.assertEqual(result.outcome, "succeeded")
        self.assertEqual(result.attempts, 3)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(sleeps, [0.1, 0.2])

    async def test_call_service_does_not_retry_non_retryable_4xx(self) -> None:
        attempts = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            self.assertEqual(request.headers.get("authorization"), "Bearer secret-ha-token")
            self.assertEqual(
                str(request.url),
                "http://homeassistant.local:8123/api/services/input_boolean/turn_off",
            )
            return httpx.Response(401, text="unauthorized")

        async def fake_sleep(_seconds: float) -> None:
            self.fail("Should not sleep or retry on HTTP 401")

        client = HttpxHomeAssistantClient(
            base_url="http://homeassistant.local:8123",
            api_token="secret-ha-token",
            max_retries=3,
            transport=httpx.MockTransport(handler),
            sleep=fake_sleep,
        )
        try:
            result = await client.call_service(
                "input_boolean",
                "turn_off",
                {"entity_id": "input_boolean.vacuum_bin_full"},
            )
        finally:
            await client.aclose()

        self.assertFalse(result.delivered)
        self.assertEqual(result.outcome, "failed")
        self.assertEqual(result.attempts, 1)
        self.assertEqual(result.status_code, 401)
        self.assertEqual(attempts, 1)

    async def test_call_service_skips_cleanly_when_api_token_missing(self) -> None:
        client = HttpxHomeAssistantClient(
            base_url="http://homeassistant.local:8123",
            api_token="",
            transport=httpx.MockTransport(lambda _req: httpx.Response(200)),
        )
        try:
            result = await client.call_service(
                "notify",
                "persistent_notification",
                {"message": "x"},
            )
        finally:
            await client.aclose()

        self.assertFalse(result.delivered)
        self.assertEqual(result.outcome, "skipped_unconfigured")
        self.assertEqual(result.attempts, 0)

    async def test_per_call_base_url_and_api_token_overrides_enforce_ssrf(self) -> None:
        captured: list[tuple[str, str | None]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append((str(request.url), request.headers.get("authorization")))
            return httpx.Response(200, json={"ok": True})

        client = HttpxHomeAssistantClient(
            base_url="http://homeassistant.local:8123",
            api_token="env-token",
            transport=httpx.MockTransport(handler),
        )
        try:
            res = await client.call_service(
                "notify",
                "mobile_app",
                {"message": "done"},
                base_url="http://192.168.10.42:8123/",
                api_token="db-override-token",
            )
            self.assertTrue(res.delivered)
            self.assertEqual(
                captured,
                [
                    (
                        "http://192.168.10.42:8123/api/services/notify/mobile_app",
                        "Bearer db-override-token",
                    )
                ],
            )
            with self.assertRaises(ValueError):
                await client.trigger_webhook(
                    "hook_1",
                    {},
                    base_url="https://public.example.com",
                )
        finally:
            await client.aclose()


if __name__ == "__main__":
    unittest.main()
