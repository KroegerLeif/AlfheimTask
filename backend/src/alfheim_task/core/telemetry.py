"""OpenTelemetry pipeline for logs, traces, and metrics via push-based OTLP."""

from __future__ import annotations

import logging
import sys
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from opentelemetry import context as otel_context
from opentelemetry import logs, metrics, trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import (
    BatchLogRecordProcessor,
    ConsoleLogRecordExporter,
    SimpleLogRecordProcessor,
)
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    ConsoleMetricExporter,
    MetricReader,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)

from alfheim_task.core.settings import OtelExporterMode, Settings

if TYPE_CHECKING:
    from fastapi import FastAPI

_IGNORED_LOG_PREFIXES = ("opentelemetry", "urllib3", "requests")


def _map_severity(levelno: int) -> SeverityNumber:
    if levelno >= logging.CRITICAL:
        return SeverityNumber.FATAL
    if levelno >= logging.ERROR:
        return SeverityNumber.ERROR
    if levelno >= logging.WARNING:
        return SeverityNumber.WARN
    if levelno >= logging.INFO:
        return SeverityNumber.INFO
    return SeverityNumber.DEBUG


class OtelLoggingHandler(logging.Handler):
    """Forward stdlib logging records to an OpenTelemetry LoggerProvider."""

    def __init__(self, logger_provider: LoggerProvider, *, level: int) -> None:
        super().__init__(level=level)
        self._logger_provider = logger_provider

    def emit(self, record: logging.LogRecord) -> None:
        # Prevent recursive export loops when OTLP transport internals log connection errors.
        if record.name.startswith(_IGNORED_LOG_PREFIXES):
            return
        try:
            otel_logger = self._logger_provider.get_logger(record.name)
            attributes: dict[str, str | int] = {
                "code.filepath": record.pathname,
                "code.function": record.funcName,
                "code.lineno": record.lineno,
                "logger.name": record.name,
            }
            otel_logger.emit(
                timestamp=int(record.created * 1_000_000_000),
                observed_timestamp=time.time_ns(),
                context=otel_context.get_current(),
                severity_number=_map_severity(record.levelno),
                severity_text=record.levelname,
                body=record.getMessage(),
                attributes=attributes,
                exception=record.exc_info[1] if record.exc_info else None,
            )
        except Exception:
            self.handleError(record)


@dataclass
class TelemetryRuntime:
    """Owns configured OpenTelemetry providers and cleans them up on ASGI shutdown."""

    enabled: bool
    resource: Resource
    tracer_provider: TracerProvider
    meter_provider: MeterProvider
    logger_provider: LoggerProvider
    traces_mode: OtelExporterMode
    metrics_mode: OtelExporterMode
    logs_mode: OtelExporterMode
    log_level: int
    _attached_handlers: list[logging.Handler] = field(default_factory=list)
    _instrumented_app: FastAPI | None = None
    _shutdown_complete: bool = False

    def instrument_fastapi(self, app: FastAPI) -> None:
        """Attach ASGI trace and metric instrumentation bound to this runtime's providers."""
        FastAPIInstrumentor.instrument_app(
            app,
            tracer_provider=self.tracer_provider,
            meter_provider=self.meter_provider,
        )
        self._instrumented_app = app

    def shutdown(self) -> None:
        """Detach logging handlers and flush/shut down all telemetry providers idempotently."""
        if self._shutdown_complete:
            return
        self._shutdown_complete = True

        if self._instrumented_app is not None:
            FastAPIInstrumentor.uninstrument_app(self._instrumented_app)
            self._instrumented_app = None

        root_logger = logging.getLogger()
        for handler in self._attached_handlers:
            root_logger.removeHandler(handler)
            handler.close()
        self._attached_handlers.clear()

        self.logger_provider.shutdown()
        self.meter_provider.shutdown()
        self.tracer_provider.shutdown()


def _effective_mode(
    *,
    otel_enabled: bool,
    requested_mode: OtelExporterMode,
    otlp_endpoint: str,
) -> OtelExporterMode:
    if not otel_enabled:
        return "none"
    if requested_mode == "otlp" and not otlp_endpoint:
        return "none"
    return requested_mode


def configure_telemetry(
    settings: Settings,
    *,
    register_globals: bool = False,
) -> TelemetryRuntime:
    """Initialize OpenTelemetry logs, traces, and metrics with clean local fallback."""
    otlp_base_endpoint = settings.otel_exporter_otlp_endpoint.strip().rstrip("/")
    log_level = getattr(logging, settings.otel_log_level, logging.INFO)

    resource = Resource.create(
        {
            "service.name": settings.otel_service_name,
            "service.version": settings.app_version,
            "deployment.environment.name": settings.app_env,
            "alfheim.household.slug": settings.household_slug,
        }
    )

    traces_mode = _effective_mode(
        otel_enabled=settings.otel_enabled,
        requested_mode=settings.otel_traces_exporter,
        otlp_endpoint=otlp_base_endpoint,
    )
    metrics_mode = _effective_mode(
        otel_enabled=settings.otel_enabled,
        requested_mode=settings.otel_metrics_exporter,
        otlp_endpoint=otlp_base_endpoint,
    )
    logs_mode = _effective_mode(
        otel_enabled=settings.otel_enabled,
        requested_mode=settings.otel_logs_exporter,
        otlp_endpoint=otlp_base_endpoint,
    )

    # Disable atexit hooks so ASGI lifespan teardown controls provider flush order.
    tracer_provider = TracerProvider(resource=resource, shutdown_on_exit=False)
    if traces_mode == "otlp":
        span_exporter = OTLPSpanExporter(endpoint=f"{otlp_base_endpoint}/v1/traces")
        tracer_provider.add_span_processor(BatchSpanProcessor(span_exporter))
    elif traces_mode == "console":
        tracer_provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))

    metric_readers: list[MetricReader] = []
    if metrics_mode == "otlp":
        metric_exporter = OTLPMetricExporter(endpoint=f"{otlp_base_endpoint}/v1/metrics")
        metric_readers.append(PeriodicExportingMetricReader(metric_exporter))
    elif metrics_mode == "console":
        metric_readers.append(PeriodicExportingMetricReader(ConsoleMetricExporter()))
    meter_provider = MeterProvider(
        resource=resource,
        metric_readers=metric_readers,
        shutdown_on_exit=False,
    )

    logger_provider = LoggerProvider(
        resource=resource,
        shutdown_on_exit=False,
        meter_provider=meter_provider,
    )
    if logs_mode == "otlp":
        log_exporter = OTLPLogExporter(endpoint=f"{otlp_base_endpoint}/v1/logs")
        logger_provider.add_log_record_processor(BatchLogRecordProcessor(log_exporter))
    elif logs_mode == "console":
        logger_provider.add_log_record_processor(
            SimpleLogRecordProcessor(ConsoleLogRecordExporter())
        )

    attached_handlers: list[logging.Handler] = []
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    console_handler = logging.StreamHandler(stream=sys.stderr)
    console_handler.setLevel(log_level)
    console_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    )
    root_logger.addHandler(console_handler)
    attached_handlers.append(console_handler)

    if logs_mode != "none":
        otel_handler = OtelLoggingHandler(logger_provider, level=log_level)
        root_logger.addHandler(otel_handler)
        attached_handlers.append(otel_handler)

    if register_globals:
        trace.set_tracer_provider(tracer_provider)
        metrics.set_meter_provider(meter_provider)
        logs.set_logger_provider(logger_provider)

    return TelemetryRuntime(
        enabled=settings.otel_enabled,
        resource=resource,
        tracer_provider=tracer_provider,
        meter_provider=meter_provider,
        logger_provider=logger_provider,
        traces_mode=traces_mode,
        metrics_mode=metrics_mode,
        logs_mode=logs_mode,
        log_level=log_level,
        _attached_handlers=attached_handlers,
    )
