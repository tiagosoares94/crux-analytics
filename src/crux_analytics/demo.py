"""Synthetic data to demo the report without an API key."""

from __future__ import annotations

import math
import random
from datetime import date, timedelta
from statistics import NormalDist

from crux_analytics.metrics import METRICS, MetricDef
from crux_analytics.models import Period

DEMO_ORIGIN = "https://demo.example"
BASELINE_PERIODS = 40
NEW_PERIODS = 3
_Z75 = NormalDist().inv_cdf(0.75)


def _shares(metric: MetricDef, p75: float, sigma: float = 0.6) -> tuple[float, float, float]:
    """Good/needs-improvement/poor shares of a lognormal distribution with the given p75."""
    mu = math.log(p75) - _Z75 * sigma
    cdf = NormalDist(mu, sigma).cdf
    good = cdf(math.log(metric.good))
    poor = 1 - cdf(math.log(metric.poor))
    return good, 1 - good - poor, poor


# Base p75, relative noise, shift in the new periods (multiplier), recent trend per week.
_PROFILES: dict[str, dict[str, tuple[float, float, float, float]]] = {
    "PHONE": {
        "lcp": (2250, 0.03, 1.22, 0),
        "inp": (140, 0.02, 1.0, 3.5),
        "cls": (0.06, 0.05, 1.0, 0),
        "fcp": (2100, 0.03, 0.82, 0),
        "ttfb": (720, 0.04, 1.0, 0),
    },
    "DESKTOP": {
        "lcp": (1450, 0.03, 1.04, 0),
        "inp": (70, 0.04, 1.0, 0),
        "cls": (0.04, 0.05, 1.0, 0),
        "fcp": (1150, 0.03, 0.95, 0),
        "ttfb": (520, 0.04, 1.0, 0),
    },
}


def demo_periods(today: date | None = None, seed: int = 7) -> tuple[list[Period], date]:
    """Generate 40 baseline periods + 3 new ones for two series.

    Returns:
        The periods and the end date of the last baseline period.
    """
    rng = random.Random(seed)
    today = today or date.today()
    last_end = today - timedelta(days=(today.weekday() + 2) % 7 + 1)
    total = BASELINE_PERIODS + NEW_PERIODS
    ends = [last_end - timedelta(weeks=total - 1 - i) for i in range(total)]
    out: list[Period] = []
    for ff, profile in _PROFILES.items():
        for metric in METRICS:
            base, noise, shift, trend = profile[metric.key]
            level = base
            for i, end in enumerate(ends):
                is_new = i >= BASELINE_PERIODS
                weeks_from_end = total - 1 - i
                target = base * (shift if is_new else 1.0)
                if trend and weeks_from_end < 10:
                    target += trend * (10 - weeks_from_end)
                # 28-day windows overlap: smooth toward the target.
                level = level + (target - level) * 0.6
                p75 = level * (1 + rng.gauss(0, noise))
                if metric.unit == "ms":
                    p75 = round(p75)
                else:
                    p75 = round(p75, 3)
                good, ni, poor = _shares(metric, p75)
                out.append(
                    Period(
                        DEMO_ORIGIN, ff, metric.key, end - timedelta(days=27), end,
                        p75, round(good, 4), round(ni, 4), round(poor, 4),
                    )
                )
    return out, ends[BASELINE_PERIODS - 1]
