import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from alfheim_task.core.settings import Settings, load_settings


class TestSettings(unittest.TestCase):
    def test_defaults_load_without_env_file(self) -> None:
        settings = load_settings(env_file=None)
        self.assertEqual(settings.app_env, "development")
        self.assertEqual(settings.household_slug, "dobby")
        self.assertFalse(settings.dev_auth_bypass)
        self.assertEqual(settings.api_base_path, "/api")
        self.assertEqual(settings.mcp_mount_path, "/mcp")
        self.assertEqual(settings.otel_exporter_otlp_protocol, "http/protobuf")

    def test_ignores_unrelated_shared_env_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            env_path = Path(tmp_dir) / ".env"
            env_path.write_text(
                "HOUSEHOLD_SLUG=rivendell\n"
                "NEXT_PUBLIC_BASE_URL=https://tasks.local\n"
                "DOCKER_NETWORK=alfheim_task_net\n"
                "HA_CALLBACK_ENABLED=false\n",
                encoding="utf-8",
            )
            settings = load_settings(env_file=env_path)
        self.assertEqual(settings.household_slug, "rivendell")

    def test_rejects_dev_auth_bypass_in_production(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                app_env="production",
                dev_auth_bypass=True,
            )
        self.assertIn("DEV_AUTH_BYPASS=true is forbidden", str(ctx.exception))

    def test_allows_dev_auth_bypass_in_development_and_test(self) -> None:
        for env_name in ("development", "test"):
            settings = Settings(  # type: ignore[call-arg]
                _env_file=None,
                app_env=env_name,
                dev_auth_bypass=True,
            )
            self.assertTrue(settings.dev_auth_bypass)

    def test_rejects_unsupported_otlp_protocol(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                otel_exporter_otlp_protocol="grpc",
            )
        self.assertIn("http/protobuf", str(ctx.exception))

    def test_rejects_non_psycopg_database_url(self) -> None:
        with self.assertRaises(ValidationError):
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                database_url="postgresql://user:pass@localhost:5432/db",
            )

    def test_normalizes_mount_paths_and_rejects_collisions(self) -> None:
        settings = Settings(  # type: ignore[call-arg]
            _env_file=None,
            api_base_path="api/v1/",
            mcp_mount_path="mcp/",
        )
        self.assertEqual(settings.api_base_path, "/api/v1")
        self.assertEqual(settings.mcp_mount_path, "/mcp")

        with self.assertRaises(ValidationError):
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                api_base_path="/shared",
                mcp_mount_path="/shared/",
            )

    def test_validates_household_slug_and_log_level(self) -> None:
        settings = Settings(  # type: ignore[call-arg]
            _env_file=None,
            household_slug="  Dobby_Home-1 ",
            otel_log_level="debug",
        )
        self.assertEqual(settings.household_slug, "dobby_home-1")
        self.assertEqual(settings.otel_log_level, "DEBUG")

        with self.assertRaises(ValidationError):
            Settings(_env_file=None, household_slug="invalid slug!")  # type: ignore[call-arg]

        with self.assertRaises(ValidationError):
            Settings(_env_file=None, otel_log_level="VERBOSE")  # type: ignore[call-arg]

    def test_validates_iana_timezone(self) -> None:
        settings = Settings(_env_file=None, tz="  UTC ")  # type: ignore[call-arg]
        self.assertEqual(settings.tz, "UTC")

        with self.assertRaises(ValidationError):
            Settings(_env_file=None, tz="Mars/Olympus_Mons")  # type: ignore[call-arg]

        with self.assertRaises(ValidationError):
            Settings(_env_file=None, tz="   ")  # type: ignore[call-arg]

    def test_validates_home_assistant_production_secrets_and_url(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                app_env="production",
                dev_auth_bypass=False,
                ha_webhook_secret="change-me",
            )
        self.assertIn("HA_WEBHOOK_SECRET", str(ctx.exception))

        with self.assertRaises(ValidationError) as ctx:
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                app_env="production",
                dev_auth_bypass=False,
                ha_webhook_secret="strong-webhook-secret",
                ha_callback_enabled=True,
                ha_api_token="change-me",
            )
        self.assertIn("HA_API_TOKEN", str(ctx.exception))

        prod_valid = Settings(  # type: ignore[call-arg]
            _env_file=None,
            app_env="production",
            dev_auth_bypass=False,
            ha_webhook_secret="strong-webhook-secret",
            ha_callback_enabled=True,
            ha_api_token="strong-ha-token",
            ha_base_url="http://192.168.10.20:8123/",
        )
        self.assertEqual(prod_valid.ha_base_url, "http://192.168.10.20:8123")

        # Blank HA_WEBHOOK_SECRET and blank APP_ENCRYPTION_KEY are valid in production
        # (zero-HA initial install / .env-only legacy deployment).
        prod_zero_ha = Settings(  # type: ignore[call-arg]
            _env_file=None,
            app_env="production",
            dev_auth_bypass=False,
            ha_webhook_secret="",
            ha_callback_enabled=False,
            ha_api_token="",
            app_encryption_key="",
        )
        self.assertEqual(prod_zero_ha.ha_webhook_secret, "")
        self.assertEqual(prod_zero_ha.app_encryption_key, "")

        with self.assertRaises(ValidationError) as ctx:
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                app_env="production",
                ha_api_token="change-me",
            )
        self.assertIn("HA_API_TOKEN", str(ctx.exception))

        with self.assertRaises(ValidationError) as ctx:
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                app_encryption_key="short-key",
            )
        self.assertIn("APP_ENCRYPTION_KEY", str(ctx.exception))

    def test_validates_home_assistant_ssrf_and_allowlist(self) -> None:
        with self.assertRaises(ValidationError):
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                ha_base_url="https://example.com:8123",
            )

        with self.assertRaises(ValidationError):
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                ha_base_url="http://169.254.169.254/latest",
            )

        allowed = Settings(  # type: ignore[call-arg]
            _env_file=None,
            ha_base_url="https://ha.my-proxmox.example",
            ha_allowed_hosts="ha.my-proxmox.example, homeassistant.local",
        )
        self.assertEqual(
            allowed.parsed_ha_allowed_hosts,
            ("ha.my-proxmox.example", "homeassistant.local"),
        )


if __name__ == "__main__":
    unittest.main()
