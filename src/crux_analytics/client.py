"""CrUX History API client."""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date
from typing import Any

from crux_analytics.text import t
from crux_analytics.metrics import METRICS_BY_API_NAME
from crux_analytics.models import Period

HISTORY_ENDPOINT = "https://chromeuxreport.googleapis.com/v1/records:queryHistoryRecord"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class CruxError(Exception):
    """Failed to query the CrUX API."""


class CruxNotFoundError(CruxError):
    """CrUX does not have enough data for the requested origin/form factor."""


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def _to_date(raw: dict[str, int]) -> date:
    return date(raw["year"], raw["month"], raw["day"])


def parse_history(payload: dict[str, Any], origin: str, form_factor: str) -> list[Period]:
    """Converts a History API response into a list of :class:`Period`.

    Args:
        payload: JSON returned by ``records:queryHistoryRecord``.
        origin: Queried origin.
        form_factor: Queried form factor (``ALL`` when omitted from the request).

    Returns:
        One :class:`Period` per known metric and per collection period.
    """
    record = payload.get("record", {})
    periods_raw = record.get("collectionPeriods", [])
    windows = [(_to_date(p["firstDate"]), _to_date(p["lastDate"])) for p in periods_raw]
    result: list[Period] = []

    for api_name, data in record.get("metrics", {}).items():
        metric = METRICS_BY_API_NAME.get(api_name)
        if metric is None:
            continue
        p75s = data.get("percentilesTimeseries", {}).get("p75s", [])
        bins = data.get("histogramTimeseries", [])
        for i, (first, last) in enumerate(windows):
            shares = [
                _to_float(b.get("densities", [])[i]) if i < len(b.get("densities", [])) else None
                for b in bins[:3]
            ]
            shares += [None] * (3 - len(shares))
            result.append(
                Period(
                    origin=origin,
                    form_factor=form_factor,
                    metric=metric.key,
                    first_date=first,
                    last_date=last,
                    p75=_to_float(p75s[i]) if i < len(p75s) else None,
                    good=shares[0],
                    ni=shares[1],
                    poor=shares[2],
                )
            )
    return result


def fetch_history(
    origin: str,
    form_factor: str,
    api_key: str,
    period_count: int = 40,
    *,
    kind: str = "origin",
    timeout: float = 30.0,
    max_retries: int = 3,
    opener: Callable[..., Any] = urllib.request.urlopen,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Period]:
    """Fetches the weekly history of an origin (or URL) from the CrUX History API.

    Args:
        origin: Origin or URL to query.
        form_factor: ``PHONE``, ``DESKTOP``, ``TABLET`` or ``ALL``.
        api_key: Google Cloud API key with the CrUX API enabled.
        period_count: How many weekly periods to request (1–40).
        kind: ``"origin"`` for the whole site or ``"url"`` for a single page.
        timeout: Timeout for each request, in seconds.
        max_retries: Extra attempts for transient errors (429/5xx).
        opener: Dependency injection for tests.
        sleep: Dependency injection for tests.

    Raises:
        CruxNotFoundError: If there is no data for the requested combination.
        CruxError: For any other failure.
    """
    if kind not in ("origin", "url"):
        raise ValueError(f"invalid kind: {kind}")
    body: dict[str, Any] = {kind: origin, "collectionPeriodCount": period_count}
    if form_factor != "ALL":
        body["formFactor"] = form_factor
    request = urllib.request.Request(
        f"{HISTORY_ENDPOINT}?key={api_key}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    for attempt in range(max_retries + 1):
        try:
            with opener(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return parse_history(payload, origin, form_factor)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise CruxNotFoundError(
                    t("api.not_found", target=origin, ff=form_factor)
                ) from exc
            if exc.code in RETRYABLE_STATUS and attempt < max_retries:
                sleep(2**attempt)
                continue
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise CruxError(t("api.http", code=exc.code, target=origin, detail=detail)) from exc
        except urllib.error.URLError as exc:
            if attempt < max_retries:
                sleep(2**attempt)
                continue
            raise CruxError(t("api.network", target=origin, reason=exc.reason)) from exc
    raise CruxError(t("api.retries"))  # pragma: no cover
