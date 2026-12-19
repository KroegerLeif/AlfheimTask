import unittest
from typing import Annotated, Any

from fastapi import Depends
from fastapi.testclient import TestClient

from alfheim_task.core.auth import AuthContext, AuthResolver, get_auth_context
from alfheim_task.core.errors import AuthenticationError
from alfheim_task.core.settings import Settings
from alfheim_task.entrypoints.app import create_app


def _make_settings(**overrides: Any) -> Settings:
    payload: dict[str, Any] = {
        "app_env": "test",
        "otel_enabled": False,
        "household_slug": "dobby",
        "dev_auth_bypass": False,
        "dev_auth_user": "dev-user",
    }
    payload.update(overrides)
    return Settings.model_validate(payload)


class TestAuthResolver(unittest.TestCase):
    def test_resolves_primary_proxy_header_case_insensitively(self) -> None:
        resolver = AuthResolver(_make_settings())
        ctx = resolver.resolve_headers({"x-forwarded-user": "  alice  "})
        self.assertEqual(
            ctx,
            AuthContext(household_slug="dobby", user_id="alice", auth_source="proxy_header"),
        )

    def test_falls_back_to_secondary_proxy_header(self) -> None:
        resolver = AuthResolver(_make_settings())
        ctx = resolver.resolve_headers({"X-Forwarded-User": "   ", "X-Auth-Request-User": "bob"})
        self.assertEqual(
            ctx,
            AuthContext(household_slug="dobby", user_id="bob", auth_source="proxy_header"),
        )

    def test_primary_header_takes_precedence_over_fallback(self) -> None:
        resolver = AuthResolver(_make_settings())
        ctx = resolver.resolve_headers({"X-Forwarded-User": "alice", "X-Auth-Request-User": "bob"})
        self.assertEqual(ctx.user_id, "alice")
        self.assertEqual(ctx.auth_source, "proxy_header")

    def test_raises_authentication_error_when_headers_missing_and_bypass_disabled(self) -> None:
        resolver = AuthResolver(_make_settings(dev_auth_bypass=False))
        with self.assertRaises(AuthenticationError):
            resolver.resolve_headers({})

    def test_uses_dev_bypass_when_enabled_outside_production(self) -> None:
        resolver = AuthResolver(_make_settings(dev_auth_bypass=True, dev_auth_user="local-dev"))
        ctx = resolver.resolve_headers({})
        self.assertEqual(
            ctx,
            AuthContext(household_slug="dobby", user_id="local-dev", auth_source="dev_bypass"),
        )

    def test_optional_resolution_returns_none_without_headers(self) -> None:
        resolver = AuthResolver(_make_settings(dev_auth_bypass=False))
        self.assertIsNone(resolver.resolve_optional_headers({}))

    def test_fastapi_dependency_enforces_headers_and_returns_401(self) -> None:
        app = create_app(settings=_make_settings(), register_otel_globals=False)

        @app.get("/api/test-auth")
        async def test_auth(
            auth: Annotated[AuthContext, Depends(get_auth_context)],
        ) -> dict[str, str]:
            return {
                "household_slug": auth.household_slug,
                "user_id": auth.user_id,
                "auth_source": auth.auth_source,
            }

        with TestClient(app) as client:
            unauth = client.get("/api/test-auth")
            self.assertEqual(unauth.status_code, 401)
            self.assertEqual(unauth.json()["error"]["code"], "authentication_required")

            authed = client.get("/api/test-auth", headers={"X-Forwarded-User": "claire"})
            self.assertEqual(authed.status_code, 200)
            self.assertEqual(
                authed.json(),
                {
                    "household_slug": "dobby",
                    "user_id": "claire",
                    "auth_source": "proxy_header",
                },
            )


if __name__ == "__main__":
    unittest.main()
