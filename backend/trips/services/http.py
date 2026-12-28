"""Shared HTTP plumbing for third-party APIs: timeouts and one retry with backoff."""

from __future__ import annotations

import logging
import time

import httpx

from trips.errors import UpstreamUnavailable

logger = logging.getLogger(__name__)

USER_AGENT = "weather-aware-truck-routing/1.0"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def make_client(timeout_s: float = 10.0) -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(timeout_s, connect=5.0),
        headers={"User-Agent": USER_AGENT},
    )


def request(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    service: str,
    retries: int = 1,
    backoff_s: float = 0.5,
    **kwargs,
) -> httpx.Response:
    """Send a request, retrying transport errors and 429/5xx responses.

    Non-retryable responses (e.g. 400, 404) are returned for the caller to interpret.
    Raises ``UpstreamUnavailable`` once retries are exhausted.
    """
    for attempt in range(retries + 1):
        try:
            response = client.request(method, url, **kwargs)
        except httpx.TransportError as exc:
            logger.warning("%s request failed (attempt %d): %s", service, attempt + 1, exc)
            if attempt < retries:
                time.sleep(backoff_s * (2**attempt))
                continue
            raise UpstreamUnavailable(f"{service} is unreachable. Please try again.") from exc

        if response.status_code in RETRYABLE_STATUS and attempt < retries:
            logger.warning("%s returned %d; retrying", service, response.status_code)
            time.sleep(backoff_s * (2**attempt))
            continue
        if response.status_code == 429:
            raise UpstreamUnavailable(f"{service} rate limit reached. Please wait a minute.")
        if response.status_code >= 500:
            raise UpstreamUnavailable(f"{service} is temporarily unavailable.")
        return response

    raise AssertionError("unreachable")
