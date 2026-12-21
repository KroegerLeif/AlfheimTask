# How-To: Configure Push-Based OpenTelemetry (OTLP)

AlfheimTask instruments **logs, traces, and metrics** with OpenTelemetry in the backend service using outbound **push-based OTLP over HTTP/protobuf** (`http/protobuf`). No inbound telemetry or Prometheus scrape ports are opened on any AlfheimTask container.

## Architecture

```mermaid
flowchart LR
    Backend["backend (FastAPI + FastMCP)"] -->|"OTLP HTTP/protobuf\nPOST /v1/{logs,traces,metrics}"| Collector["OTel Collector / Fluent Bit\n(:4318)"]
    Collector --> Store["Observability Backend\n(Loki / Tempo / Prometheus / Grafana)"]
```

## Step 1: Configure `.env`

Configure the telemetry settings in `.env`:

```dotenv
OTEL_ENABLED=true
OTEL_SERVICE_NAME=alfheim-task-backend
OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318
OTEL_LOGS_EXPORTER=otlp
OTEL_TRACES_EXPORTER=otlp
OTEL_METRICS_EXPORTER=otlp
OTEL_LOG_LEVEL=INFO
```

> **Protocol Constraint:** Only `http/protobuf` is bundled in the backend image to keep runtime dependencies minimal. Setting `OTEL_EXPORTER_OTLP_PROTOCOL` to `grpc` fails validation at startup.

The OpenTelemetry Python HTTP exporters automatically append `/v1/traces`, `/v1/metrics`, and `/v1/logs` to `OTEL_EXPORTER_OTLP_ENDPOINT`.

## Step 2: Connect to Your Collector

### Scenario A: Collector Runs on Another Proxmox VM or Host IP

Point `OTEL_EXPORTER_OTLP_ENDPOINT` directly at the LAN address (for example `http://192.168.10.20:4318`). Because `alfheim_task_net` is a standard bridge network with no published host ports, outbound LAN connections succeed immediately.

### Scenario B: Collector Runs in Docker on the Same Host

Attach `backend` to your collector's external Docker network using a Compose override file (see [Reverse-Proxy & Compose Snippets](../reference/reverse-proxy-configs.md#optional-compose-override-external-proxy-and-otel-networks)) and keep `OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318`.

## Minimal OpenTelemetry Collector Receiver Example

```yaml
receivers:
  otlp:
    protocols:
      http:
        endpoint: 0.0.0.0:4318

processors:
  batch: {}

exporters:
  debug:
    verbosity: normal

service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [batch]
      exporters: [debug]
    metrics:
      receivers: [otlp]
      processors: [batch]
      exporters: [debug]
    logs:
      receivers: [otlp]
      processors: [batch]
      exporters: [debug]
```

## Troubleshooting & Local Fallback

Each signal (`OTEL_LOGS_EXPORTER`, `OTEL_TRACES_EXPORTER`, `OTEL_METRICS_EXPORTER`) accepts `otlp`, `console`, or `none`.

- To debug telemetry without a collector, set `OTEL_LOGS_EXPORTER=console`, `OTEL_TRACES_EXPORTER=console`, `OTEL_METRICS_EXPORTER=none`.
- To disable OpenTelemetry exporters completely, set `OTEL_ENABLED=false`.
- On graceful shutdown (`SIGTERM`), Uvicorn's lifespan hook flushes pending OTLP batches before exiting.
