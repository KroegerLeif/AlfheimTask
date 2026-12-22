"""Home Assistant outbound HTTP client boundary with SSRF guardrails and OTel telemetry."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

import httpx
from opentelemetry import metrics, trace
from opentelemetry.metrics import MeterProvider
from opentelemetry.trace import Status, StatusCode, TracerProvider

logger = logging.getLogger(__name__)

_WEBHOOK_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_SERVICE_SEGMENT_PATTERN = re.compile(r"^[a-z0-9_]{1,64}$")
_LOCAL_DNS_SUFFIXES = (
    ".local",
    ".lan",
    ".home",
    ".home.arpa",
    ".internal",
    ".localdomain",
    ".ts.net",
)
_BLOCKED_METADATA_HOSTS = frozenset(
    {
        "169.254.169.254",
        "169.254.170.2",
        "fd00:ec2::254",
        "metadata.google.internal",
        "metadata",
    }
)
_TAILSCALE_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")

type AsyncSleeper = Callable[[float], Awaitable[None]]
CallbackDeliveryOutcome = Literal["succeeded", "failed", "skipped_disabled", "skipped_unconfigured"]


def parse_allowed_hosts(raw: str) -> tuple[str, ...]:
    """Parse a comma-separated HA_ALLOWED_HOSTS string into normalized host entries."""
    hosts: list[str] = []
    for entry in raw.split(","):
        normalized = entry.strip().lower().rstrip(".")
        if normalized:
            hosts.append(normalized)
    return tuple(dict.fromkeys(hosts))


def _is_host_allowed_by_list(hostname: str, allowed_hosts: Sequence[str]) -> bool:
    for entry in allowed_hosts:
        normalized = entry.strip().lower().rstrip(".")
        if not normalized:
            continue
        if normalized.startswith("*."):
            suffix = normalized[1:]
            if hostname.endswith(suffix) and len(hostname) > len(suffix):
                return True
        elif hostname == normalized:
            return True
    return False


def _is_local_proxmox_or_lan_host(hostname: str) -> bool:
    if hostname == "localhost":
        return True

    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        # Single-label Docker/LAN service names and standard local DNS suffixes are allowed.
        if "." not in hostname:
            return True
        return any(hostname.endswith(suffix) for suffix in _LOCAL_DNS_SUFFIXES)

    if isinstance(ip, ipaddress.IPv4Address) and ip in _TAILSCALE_CGNAT_NET:
        return True
    return ip.is_private or ip.is_loopback or ip.is_link_local


def validate_ha_base_url(
    raw_url: str,
    *,
    allowed_hosts: Sequence[str] = (),
) -> str:
    """Validate and normalize HA_BASE_URL against SSRF and non-local target guardrails."""
    trimmed = raw_url.strip()
    if not trimmed:
        raise ValueError("HA_BASE_URL must not be blank")

    parsed = urlsplit(trimmed)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("HA_BASE_URL must use http or https scheme")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("HA_BASE_URL must not embed credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("HA_BASE_URL must not include query parameters or fragments")
    if not parsed.hostname:
        raise ValueError("HA_BASE_URL must include a hostname")

    hostname = parsed.hostname.lower().rstrip(".")
    if hostname in _BLOCKED_METADATA_HOSTS:
        raise ValueError(f"HA_BASE_URL host {hostname!r} is blocked by SSRF guardrails")

    if allowed_hosts:
        if not _is_host_allowed_by_list(hostname, allowed_hosts):
            raise ValueError(f"HA_BASE_URL host {hostname!r} is not present in HA_ALLOWED_HOSTS")
    elif not _is_local_proxmox_or_lan_host(hostname):
        raise ValueError(
            f"HA_BASE_URL host {hostname!r} is not a local/private network address; "
            "configure HA_ALLOWED_HOSTS explicitly to permit it"
        )

    # Validate explicit port ranges early before requests are attempted.
    _ = parsed.port
    return trimmed.rstrip("/")


def validate_webhook_id(webhook_id: str) -> str:
    """Validate a Home Assistant webhook ID segment to prevent URL path injection."""
    normalized = webhook_id.strip()
    if not _WEBHOOK_ID_PATTERN.match(normalized):
        raise ValueError(
            "callback_webhook_id must be 1-128 characters containing only "
            "letters, digits, hyphens, or underscores"
        )
    return normalized


def validate_service_target(domain: str, service: str) -> tuple[str, str]:
    """Validate Home Assistant service domain and name segments."""
    norm_domain = domain.strip().lower()
    norm_service = service.strip().lower()
    if not _SERVICE_SEGMENT_PATTERN.match(norm_domain):
        raise ValueError(
            "callback_service_domain must contain only lowercase letters, digits, or underscores"
        )
    if not _SERVICE_SEGMENT_PATTERN.match(norm_service):
        raise ValueError(
            "callback_service_name must contain only lowercase letters, digits, or underscores"
        )
    return norm_domain, norm_service


@dataclass(frozen=True, slots=True)
class HomeAssistantDeliveryResult:
    """Sanitized outcome of an outbound Home Assistant webhook or service call."""

    delivered: bool
    outcome: CallbackDeliveryOutcome
    attempts: int
    status_code: int | None = None
    error: str | None = None


class HomeAssistantClient(Protocol):
    """Outbound Home Assistant integration client contract."""

    async def trigger_webhook(
        self,
        webhook_id: str,
        payload: Mapping[str, Any],
        *,
        base_url: str | None = None,
    ) -> HomeAssistantDeliveryResult:
        """Invoke a Home Assistant webhook endpoint (/api/webhook/<id>)."""

    async def call_service(
        self,
        domain: str,
        service: str,
        payload: Mapping[str, Any],
        *,
        base_url: str | None = None,
        api_token: str | None = None,
    ) -> HomeAssistantDeliveryResult:
        """Invoke a Home Assistant service (/api/services/<domain>/<service>)."""

    async def aclose(self) -> None:
        """Release underlying HTTP connection pool resources."""


class HttpxHomeAssistantClient:
    """Async httpx Home Assistant client with SSRF checks, retries, and OTel telemetry."""

    def __init__(
        self,
        *,
        base_url: str,
        api_token: str = "",
        allowed_hosts: Sequence[str] = (),
        timeout_seconds: float = 3.0,
        max_retries: int = 2,
        backoff_base_seconds: float = 0.25,
        tracer_provider: TracerProvider | None = None,
        meter_provider: MeterProvider | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: AsyncSleeper | None = None,
    ) -> None:
        self._base_url = validate_ha_base_url(base_url, allowed_hosts=allowed_hosts)
        self._api_token = api_token.strip()
        self._allowed_hosts = tuple(allowed_hosts)
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._backoff_base_seconds = backoff_base_seconds
        self._sleep = sleep or asyncio.sleep
        # Disallow redirects so a 3xx response cannot pivot outbound requests off HA_BASE_URL.
        self._client = httpx.AsyncClient(
            timeout=timeout_seconds,
            follow_redirects=False,
            transport=transport,
        )

        self._tracer = (
            tracer_provider.get_tracer("alfheim_task.home_assistant")
            if tracer_provider is not None
            else trace.get_tracer("alfheim_task.home_assistant")
        )
        meter = (
            meter_provider.get_meter("alfheim_task.home_assistant")
            if meter_provider is not None
            else metrics.get_meter("alfheim_task.home_assistant")
        )
        self._callback_counter = meter.create_counter(
            "alfheim_ha_callbacks_total",
            description="Total outbound Home Assistant callback attempts by type and outcome.",
        )
        self._callback_duration = meter.create_histogram(
            "alfheim_ha_callback_duration_seconds",
            unit="s",
            description="Duration of outbound Home Assistant callback deliveries.",
        )

    @property
    def base_url(self) -> str:
        return self._base_url

    async def trigger_webhook(
        self,
        webhook_id: str,
        payload: Mapping[str, Any],
        *,
        base_url: str | None = None,
    ) -> HomeAssistantDeliveryResult:
        """POST JSON payload to {HA_BASE_URL}/api/webhook/{webhook_id}."""
        safe_id = validate_webhook_id(webhook_id)
        effective_base_url = (
            validate_ha_base_url(base_url, allowed_hosts=self._allowed_hosts)
            if base_url is not None
            else self._base_url
        )
        url = f"{effective_base_url}/api/webhook/{safe_id}"
        return await self._post_with_retries(
            callback_type="webhook",
            url=url,
            headers={"Content-Type": "application/json"},
            payload=dict(payload),
        )

    async def call_service(
        self,
        domain: str,
        service: str,
        payload: Mapping[str, Any],
        *,
        base_url: str | None = None,
        api_token: str | None = None,
    ) -> HomeAssistantDeliveryResult:
        """POST JSON payload to {HA_BASE_URL}/api/services/{domain}/{service}."""
        safe_domain, safe_service = validate_service_target(domain, service)
        effective_token = api_token.strip() if api_token is not None else self._api_token
        if not effective_token:
            self._record_metrics(
                callback_type="service",
                outcome="skipped_unconfigured",
                elapsed=0.0,
            )
            logger.warning(
                "Skipping Home Assistant service callback %s.%s because HA_API_TOKEN is empty",
                safe_domain,
                safe_service,
            )
            return HomeAssistantDeliveryResult(
                delivered=False,
                outcome="skipped_unconfigured",
                attempts=0,
                error="HA_API_TOKEN is not configured",
            )

        effective_base_url = (
            validate_ha_base_url(base_url, allowed_hosts=self._allowed_hosts)
            if base_url is not None
            else self._base_url
        )
        url = f"{effective_base_url}/api/services/{safe_domain}/{safe_service}"
        headers = {
            "Authorization": f"Bearer {effective_token}",
            "Content-Type": "application/json",
        }
        return await self._post_with_retries(
            callback_type="service",
            url=url,
            headers=headers,
            payload=dict(payload),
        )

    async def _post_with_retries(
        self,
        *,
        callback_type: str,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
    ) -> HomeAssistantDeliveryResult:
        started = time.monotonic()
        total_attempts = self._max_retries + 1
        last_status: int | None = None
        last_error: str | None = None

        with self._tracer.start_as_current_span("ha.callback.http") as span:
            span.set_attribute("ha.callback.type", callback_type)
            span.set_attribute("ha.callback.max_attempts", total_attempts)

            for attempt in range(1, total_attempts + 1):
                span.set_attribute("ha.callback.attempt", attempt)
                try:
                    response = await self._client.post(url, json=payload, headers=headers)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_status = None
                    last_error = f"{type(exc).__name__}: {exc}"
                    logger.warning(
                        "Home Assistant %s callback transport failure (attempt %d/%d): %s",
                        callback_type,
                        attempt,
                        total_attempts,
                        type(exc).__name__,
                    )
                else:
                    last_status = response.status_code
                    span.set_attribute("http.response.status_code", response.status_code)
                    if 200 <= response.status_code < 300:
                        elapsed = time.monotonic() - started
                        self._record_metrics(
                            callback_type=callback_type,
                            outcome="succeeded",
                            elapsed=elapsed,
                        )
                        return HomeAssistantDeliveryResult(
                            delivered=True,
                            outcome="succeeded",
                            attempts=attempt,
                            status_code=response.status_code,
                        )

                    last_error = f"HTTP {response.status_code}"
                    is_retryable = response.status_code == 429 or response.status_code >= 500
                    if not is_retryable:
                        logger.warning(
                            "Home Assistant %s callback rejected with non-retryable HTTP %d",
                            callback_type,
                            response.status_code,
                        )
                        break

                    logger.warning(
                        "Home Assistant %s callback returned retryable HTTP %d (attempt %d/%d)",
                        callback_type,
                        response.status_code,
                        attempt,
                        total_attempts,
                    )

                if attempt < total_attempts:
                    await self._sleep(self._backoff_base_seconds * (2 ** (attempt - 1)))

            elapsed = time.monotonic() - started
            span.set_status(Status(StatusCode.ERROR, last_error or "callback delivery failed"))
            self._record_metrics(callback_type=callback_type, outcome="failed", elapsed=elapsed)
            return HomeAssistantDeliveryResult(
                delivered=False,
                outcome="failed",
                attempts=attempt,
                status_code=last_status,
                error=last_error or "callback delivery failed",
            )

    def _record_metrics(self, *, callback_type: str, outcome: str, elapsed: float) -> None:
        attrs = {"callback_type": callback_type, "outcome": outcome}
        self._callback_counter.add(1, attributes=attrs)
        self._callback_duration.record(elapsed, attributes=attrs)

    async def aclose(self) -> None:
        """Close the underlying httpx AsyncClient cleanly."""
        await self._client.aclose()
