"""Shared data structures."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Period:
    """One collection period (rolling 28-day window) of a metric.

    Attributes:
        origin: Queried origin (e.g. ``https://www.example.com``).
        form_factor: ``PHONE``, ``DESKTOP``, ``TABLET`` or ``ALL``.
        metric: Short metric key (see :mod:`crux_analytics.metrics`).
        first_date: First day of the window.
        last_date: Last day of the window; identifies the period.
        p75: 75th percentile, or ``None`` when CrUX lacks sufficient data.
        good: Share of good experiences (0–1).
        ni: Share of experiences that need improvement (0–1).
        poor: Share of poor experiences (0–1).
    """

    origin: str
    form_factor: str
    metric: str
    first_date: date
    last_date: date
    p75: float | None
    good: float | None
    ni: float | None
    poor: float | None


@dataclass(frozen=True)
class Event:
    """Known site change (deploy, cache rule, etc.) to annotate and measure.

    Attributes:
        date: Day the change took effect.
        label: Short description.
        targets: Affected origins/URLs; empty means all.
    """

    date: date
    label: str
    targets: tuple[str, ...] = ()

    def applies_to(self, target: str) -> bool:
        """Whether the event applies to the given origin/URL."""
        return not self.targets or target in self.targets


@dataclass(frozen=True)
class Baseline:
    """Frozen window used as the reference for subsequent periods."""

    origin: str
    form_factor: str
    start_date: date
    end_date: date
    period_count: int
