"""CrUX metric definitions and the official Core Web Vitals thresholds."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from crux_analytics.text import num, t

Status = Literal["good", "ni", "poor"]


def status_label(status: str | None) -> str:
    """Rating name (good / needs improvement / poor / no data)."""
    return t(f"status.{status or 'none'}")


@dataclass(frozen=True)
class MetricDef:
    """A CrUX metric.

    Attributes:
        key: Short identifier used in the project (e.g. ``lcp``).
        api_names: Names accepted in the API response.
        label: Display name.
        unit: ``"ms"`` for timings or ``""`` for unitless metrics (CLS).
        good: Upper bound of "good" (inclusive) at p75.
        poor: Threshold above which p75 is "poor" (exclusive).
        core: Whether it is part of the Core Web Vitals assessment.
    """

    key: str
    api_names: tuple[str, ...]
    label: str
    unit: str
    good: float
    poor: float
    core: bool

    def status(self, p75: float | None) -> Status | None:
        """Rate a p75 as good, needs improvement or poor."""
        if p75 is None:
            return None
        if p75 <= self.good:
            return "good"
        if p75 <= self.poor:
            return "ni"
        return "poor"

    def format(self, value: float | None) -> str:
        """Format a metric value for human reading."""
        if value is None:
            return "—"
        if self.unit == "ms":
            if abs(value) >= 1000:
                return f"{num(value / 1000, 2)} s"
            return f"{num(value)} ms"
        return num(value, 2)

    def format_delta(self, delta: float) -> str:
        """Format an absolute difference with its sign."""
        sign = "+" if delta > 0 else "−" if delta < 0 else "±"
        return f"{sign}{self.format(abs(delta))}"


METRICS: tuple[MetricDef, ...] = (
    MetricDef("lcp", ("largest_contentful_paint",), "LCP", "ms", 2500, 4000, True),
    MetricDef("inp", ("interaction_to_next_paint",), "INP", "ms", 200, 500, True),
    MetricDef("cls", ("cumulative_layout_shift",), "CLS", "", 0.1, 0.25, True),
    MetricDef("fcp", ("first_contentful_paint",), "FCP", "ms", 1800, 3000, False),
    MetricDef(
        "ttfb",
        ("experimental_time_to_first_byte", "time_to_first_byte"),
        "TTFB",
        "ms",
        800,
        1800,
        False,
    ),
)

METRICS_BY_KEY: dict[str, MetricDef] = {m.key: m for m in METRICS}
METRICS_BY_API_NAME: dict[str, MetricDef] = {n: m for m in METRICS for n in m.api_names}
CORE_METRICS: tuple[MetricDef, ...] = tuple(m for m in METRICS if m.core)
