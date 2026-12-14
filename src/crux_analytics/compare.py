"""Before × After scenario: compares two 28-day windows across all targets.

CrUX only publishes rolling 28-day windows. To measure a change without mixing
states, "before" is the last window that ends before the change and "after" is the
most recent window that starts after it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from crux_analytics.analysis import cwv_pass, next_full_window_end
from crux_analytics.text import fmt_date, t
from crux_analytics.metrics import METRICS, MetricDef, Status
from crux_analytics.models import Event, Period

STABLE_PCT = 5.0
STABLE_CLS = 0.02


@dataclass
class MetricChange:
    """One metric of one target in both windows."""

    metric: MetricDef
    before: Period | None
    after: Period | None

    @property
    def delta(self) -> float | None:
        """Absolute p75 difference (after − before)."""
        if not self.before or not self.after or self.before.p75 is None or self.after.p75 is None:
            return None
        return self.after.p75 - self.before.p75

    @property
    def pct(self) -> float | None:
        """Percentage p75 difference."""
        d = self.delta
        if d is None or not self.before or not self.before.p75:
            return None
        return d / self.before.p75 * 100

    @property
    def direction(self) -> str | None:
        """``better``, ``worse``, ``stable``, or ``None`` when there is no data."""
        d = self.delta
        if d is None:
            return None
        if self.metric.unit:
            pct = self.pct
            if pct is None or abs(pct) < STABLE_PCT:
                return "stable"
        elif abs(d) < STABLE_CLS:
            return "stable"
        return "better" if d < 0 else "worse"

    @property
    def status_before(self) -> Status | None:
        return self.metric.status(self.before.p75 if self.before else None)

    @property
    def status_after(self) -> Status | None:
        return self.metric.status(self.after.p75 if self.after else None)


@dataclass
class TargetComparison:
    """Comparison of one origin/URL in one form factor."""

    target: str
    form_factor: str
    changes: dict[str, MetricChange] = field(default_factory=dict)

    def cwv(self, side: str) -> bool | None:
        """Core Web Vitals pass on the ``before`` or ``after`` side."""
        return cwv_pass(
            {
                k: (c.status_before if side == "before" else c.status_after)
                for k, c in self.changes.items()
            }
        )


@dataclass
class Scenario:
    """Full Before × After result."""

    label: str
    before_end: date | None
    after_end: date | None
    expected_after_end: date | None
    comparisons: list[TargetComparison]
    event: Event | None = None

    @property
    def before_window(self) -> tuple[date, date] | None:
        return (self.before_end - timedelta(days=27), self.before_end) if self.before_end else None

    @property
    def after_window(self) -> tuple[date, date] | None:
        return (self.after_end - timedelta(days=27), self.after_end) if self.after_end else None

    @property
    def pending(self) -> bool:
        """True while there is no "after" window yet."""
        return self.after_end is None


def _pick(series: list[Period], end: date | None) -> Period | None:
    """Most recent period ending ≤ ``end`` with a published p75."""
    if end is None:
        return None
    candidates = [p for p in series if p.last_date <= end and p.p75 is not None]
    return candidates[-1] if candidates else None


def build_scenario(
    series: dict[tuple[str, str], list[Period]],
    *,
    event: Event | None = None,
    before: date | None = None,
    after: date | None = None,
    span: tuple[date, date] | None = None,
    label: str | None = None,
) -> Scenario:
    """Builds the scenario from an event, a period of changes, or explicit dates.

    Args:
        series: Periods by (target, form factor).
        event: Change to measure; defines the windows when ``before``/``after`` are omitted.
        before: End (or cutoff date) of the "before" window.
        after: End (or cutoff date) of the "after" window.
        span: First and last change of a set: "before" ends before the first one and
            "after" starts after the last one (combined effect).
        label: Scenario title (default: the event label).

    Raises:
        ValueError: If there is no event and not enough dates.
    """
    all_periods = [p for ps in series.values() for p in ps if p.p75 is not None]
    if not all_periods:
        raise ValueError(t("cmp.err.no_data"))
    ends = sorted({p.last_date for p in all_periods})
    expected: date | None = None

    if span is None and event is not None:
        span = (event.date, event.date)
    if span is not None and span[1] < span[0]:
        raise ValueError(t("cmp.err.span"))

    if before is None:
        if span is None:
            raise ValueError(t("cmp.err.need_before"))
        prior = [d for d in ends if d < span[0]]
        before = prior[-1] if prior else None
    else:
        prior = [d for d in ends if d <= before]
        before = prior[-1] if prior else None

    if after is None and span is not None:
        full = [d for d in ends if d - timedelta(days=27) > span[1]]
        after = full[-1] if full else None
        if after is None:
            expected = next_full_window_end(ends[-1], span[1])
    elif after is not None:
        later = [d for d in ends if d <= after]
        after = later[-1] if later else None
    else:
        after = ends[-1]

    if before is None:
        raise ValueError(t("cmp.err.no_before"))
    if after is not None and after <= before:
        raise ValueError(t("cmp.err.order"))

    comparisons = []
    for (target, ff), periods in series.items():
        tc = TargetComparison(target, ff)
        for metric in METRICS:
            ms = sorted((p for p in periods if p.metric == metric.key), key=lambda p: p.last_date)
            if ms:
                tc.changes[metric.key] = MetricChange(metric, _pick(ms, before), _pick(ms, after))
        comparisons.append(tc)

    title = label or (event.label if event else None)
    if title and span and span[0] != span[1]:
        label = f"{title} ({fmt_date(span[0])} – {fmt_date(span[1])})"
    elif title and span:
        label = f"{title} ({fmt_date(span[0])})"
    else:
        label = title or t("cmp.label.default")
    return Scenario(label, before, after, expected, comparisons, event)
