import logging
import unittest
from typing import Any

from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor

from alfheim_task.core.settings import Settings
from alfheim_task.core.telemetry import OtelLoggingHandler, configure_telemetry


def _make_settings(**overrides: Any) -> Settings:
    payload: dict[str, Any] = {
        "app_env": "test",
        "otel_service_name": "alfheim-test-service",
    }
    payload.update(overrides)
    return Settings.model_validate(payload)


class TestTelemetry(unittest.TestCase):
    def test_disabled_otel_uses_clean_local_fallback_and_cleans_up(self) -> None:
        root_logger = logging.getLogger()
        baseline_handlers = list(root_logger.handlers)

        runtime = configure_telemetry(
            _make_settings(otel_enabled=False, otel_log_level="WARNING"),
            register_globals=False,
        )
        try:
            self.assertFalse(runtime.enabled)
            self.assertEqual(runtime.traces_mode, "none")
            self.assertEqual(runtime.metrics_mode, "none")
            self.assertEqual(runtime.logs_mode, "none")
            self.assertEqual(runtime.log_level, logging.WARNING)
            self.assertFalse(any(isinstance(h, OtelLoggingHandler) for h in root_logger.handlers))
        finally:
            runtime.shutdown()
            runtime.shutdown()

        self.assertEqual(root_logger.handlers, baseline_handlers)

    def test_empty_otlp_endpoint_falls_back_to_none_for_otlp_signals(self) -> None:
        runtime = configure_telemetry(
            _make_settings(
                otel_enabled=True,
                otel_exporter_otlp_endpoint="",
                otel_logs_exporter="otlp",
                otel_traces_exporter="otlp",
                otel_metrics_exporter="otlp",
            ),
            register_globals=False,
        )
        try:
            self.assertEqual(runtime.traces_mode, "none")
            self.assertEqual(runtime.metrics_mode, "none")
            self.assertEqual(runtime.logs_mode, "none")
        finally:
            runtime.shutdown()

    def test_logging_bridge_forwards_app_logs_and_ignores_internal_otel_logs(self) -> None:
        runtime = configure_telemetry(
            _make_settings(
                otel_enabled=True,
                otel_logs_exporter="console",
                otel_traces_exporter="none",
                otel_metrics_exporter="none",
                otel_log_level="INFO",
            ),
            register_globals=False,
        )
        memory_exporter = InMemoryLogRecordExporter()
        runtime.logger_provider.add_log_record_processor(SimpleLogRecordProcessor(memory_exporter))
        try:
            app_logger = logging.getLogger("alfheim_task.tests.telemetry")
            internal_logger = logging.getLogger("opentelemetry.exporter.test")
            app_logger.info("hello telemetry %s", "world")
            internal_logger.error("internal transport warning should be skipped")

            finished = memory_exporter.get_finished_logs()
            bodies = [entry.log_record.body for entry in finished]
            self.assertIn("hello telemetry world", bodies)
            self.assertNotIn("internal transport warning should be skipped", bodies)
        finally:
            runtime.shutdown()

    def test_otlp_http_configuration_initializes_and_shuts_down_cleanly(self) -> None:
        runtime = configure_telemetry(
            _make_settings(
                otel_enabled=True,
                otel_exporter_otlp_endpoint="http://127.0.0.1:4318",
                otel_logs_exporter="otlp",
                otel_traces_exporter="otlp",
                otel_metrics_exporter="otlp",
            ),
            register_globals=False,
        )
        try:
            self.assertEqual(runtime.traces_mode, "otlp")
            self.assertEqual(runtime.metrics_mode, "otlp")
            self.assertEqual(runtime.logs_mode, "otlp")
            self.assertEqual(
                runtime.resource.attributes["service.name"],
                "alfheim-test-service",
            )
            self.assertEqual(runtime.resource.attributes["alfheim.household.slug"], "dobby")
        finally:
            runtime.shutdown()


if __name__ == "__main__":
    unittest.main()
