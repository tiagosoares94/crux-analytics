"""Compares recent periods against the baseline and generates insights.

Two modes:

* **monitoring** — there are periods collected after the frozen baseline.
  The most recent period is compared against all baseline periods.
* **initial** — there are no new periods yet. The most recent baseline period is
  compared against earlier periods that *do not overlap* its 28-day window
  (CrUX weekly windows overlap, so comparing against neighboring ones
  would hide changes).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import combinations
from typing import Literal

from crux_analytics.config import AnalysisConfig
from crux_analytics.text import fmt_date, num, t
from crux_analytics.metrics import CORE_METRICS, METRICS, MetricDef, Status, status_label
from crux_analytics.models import Baseline, Event, Period

Severity = Literal["critical", "serious", "warning", "good", "info"]
SEVERITY_ORDER: dict[str, int] = {"critical": 0, "serious": 1, "warning": 2, "good": 3, "info": 4}
MAD_TO_SIGMA = 1.4826


@dataclass(frozen=True)
class Insight:
    """An actionable observation about a series."""

    severity: Severity
    title: str
    detail: str
    metric: str | None = None


@dataclass
class MetricSummary:
    """Statistics for one metric, comparing the current period with the reference."""

    metric: MetricDef
    series: list[Period]
    current: Period | None
    reference: list[Period]
    ref_median: float | None = None
    ref_mad: float | None = None
    delta_abs: float | None = None
    delta_pct: float | None = None
    z_score: float | None = None
    status_current: Status | None = None
    status_ref: Status | None = None
    good_share_ref: float | None = None
    trend_per_week: float | None = None
    weeks_to_threshold: float | None = None


@dataclass
class SeriesAnalysis:
    """Analysis result for one origin in one form factor."""

    origin: str
    form_factor: str
    mode: Literal["monitoring", "initial", "empty"]
    baseline: Baseline | None
    current_window: tuple[date, date] | None
    reference_window: tuple[date, date] | None
    new_period_count: int
    summaries: dict[str, MetricSummary] = field(default_factory=dict)
    insights: list[Insight] = field(default_factory=list)
    cwv_pass_current: bool | None = None
    cwv_pass_ref: bool | None = None
    events: list[Event] = field(default_factory=list)


def theil_sen_slope(points: list[tuple[float, float]]) -> float | None:
    """Theil-Sen slope (median of pairwise slopes); robust to outliers."""
    slopes = [(y2 - y1) / (x2 - x1) for (x1, y1), (x2, y2) in combinations(points, 2) if x2 != x1]
    return statistics.median(slopes) if slopes else None


def cwv_pass(statuses: dict[str, Status | None]) -> bool | None:
    """Core Web Vitals assessment: passes if LCP, INP and CLS are all good at p75."""
    values = [statuses.get(m.key) for m in CORE_METRICS]
    if any(v is None for v in values):
        return None
    return all(v == "good" for v in values)


def _worse_threshold(metric: MetricDef, status: Status | None) -> float | None:
    if status == "good":
        return metric.good
    if status == "ni":
        return metric.poor
    return None


def _summarize(
    metric: MetricDef,
    series: list[Period],
    current: Period | None,
    reference: list[Period],
    cfg: AnalysisConfig,
) -> MetricSummary:
    summary = MetricSummary(metric, series, current, reference)
    ref_values = [p.p75 for p in reference if p.p75 is not None]
    if ref_values:
        summary.ref_median = statistics.median(ref_values)
        summary.ref_mad = statistics.median(abs(v - summary.ref_median) for v in ref_values)
        summary.status_ref = metric.status(summary.ref_median)
    ref_good = [p.good for p in reference if p.good is not None]
    if ref_good:
        summary.good_share_ref = statistics.median(ref_good)

    if current is None or current.p75 is None:
        return summary
    summary.status_current = metric.status(current.p75)
    if summary.ref_median is not None:
        summary.delta_abs = current.p75 - summary.ref_median
        if summary.ref_median:
            summary.delta_pct = summary.delta_abs / summary.ref_median * 100
        if summary.ref_mad:
            summary.z_score = summary.delta_abs / (summary.ref_mad * MAD_TO_SIGMA)

    recent = [p for p in series if p.p75 is not None and p.last_date <= current.last_date]
    recent = recent[-cfg.trend_window :]
    if len(recent) >= 4:
        origin_day = recent[0].last_date
        summary.trend_per_week = theil_sen_slope(
            [((p.last_date - origin_day).days / 7, float(p.p75)) for p in recent]  # type: ignore[arg-type]
        )
    threshold = _worse_threshold(metric, summary.status_current)
    if threshold is not None and summary.trend_per_week and summary.trend_per_week > 0:
        summary.weeks_to_threshold = (threshold - current.p75) / summary.trend_per_week
    return summary


def _metric_insights(s: MetricSummary, cfg: AnalysisConfig) -> list[Insight]:
    m = s.metric
    out: list[Insight] = []
    if s.current is None or s.current.p75 is None:
        if s.series:
            out.append(
                Insight(
                    "info",
                    t("ins.no_data.title", metric=m.label),
                    t("ins.no_data.detail"),
                    m.key,
                )
            )
        return out

    cur_fmt = m.format(s.current.p75)
    ref_fmt = m.format(s.ref_median)
    rank = {"good": 0, "ni": 1, "poor": 2}

    # 1. Rating change (good / needs improvement / poor).
    if s.status_ref and s.status_current and s.status_ref != s.status_current:
        worse = rank[s.status_current] > rank[s.status_ref]
        out.append(
            Insight(
                ("critical" if s.status_current == "poor" else "serious") if worse else "good",
                t(
                    "ins.band.worse" if worse else "ins.band.better",
                    metric=m.label,
                    status=status_label(s.status_current),
                ),
                t(
                    "ins.band.detail",
                    ref=ref_fmt,
                    ref_status=status_label(s.status_ref),
                    cur=cur_fmt,
                ),
                m.key,
            )
        )

    # 2. Significant shift within the same rating.
    elif s.delta_pct is not None and abs(s.delta_pct) >= cfg.regression_pct:
        beyond_noise = s.z_score is None or abs(s.z_score) >= cfg.z_threshold
        if beyond_noise:
            worse = s.delta_pct > 0
            z_txt = (
                f", z = {'+' if s.z_score >= 0 else '−'}{num(abs(s.z_score), 1)}"
                if s.z_score is not None
                else ""
            )
            severity: Severity = (
                ("warning" if s.status_current == "good" else "serious") if worse else "good"
            )
            # CLS is published with 2 decimals; a percentage of values near 0 is misleading.
            amount = (
                f"{abs(s.delta_pct):.0f}%" if m.unit else m.format(abs(s.delta_abs or 0))
            )
            out.append(
                Insight(
                    severity,
                    t(
                        "ins.shift.worse" if worse else "ins.shift.better",
                        metric=m.label,
                        amount=amount,
                    ),
                    t(
                        "ins.shift.detail",
                        cur=cur_fmt,
                        ref=ref_fmt,
                        delta=m.format_delta(s.delta_abs or 0),
                        z=z_txt,
                    ),
                    m.key,
                )
            )

    # 3. Drop in the share of good experiences.
    if s.good_share_ref is not None and s.current.good is not None:
        drop_pp = (s.good_share_ref - s.current.good) * 100
        if drop_pp >= cfg.good_share_drop_pp:
            out.append(
                Insight(
                    "warning",
                    t("ins.good_drop.title", metric=m.label, pp=num(drop_pp, 1)),
                    t(
                        "ins.good_drop.detail",
                        now=f"{s.current.good * 100:.0f}",
                        ref=f"{s.good_share_ref * 100:.0f}",
                    ),
                    m.key,
                )
            )

    # 4. Trend projected to cross the next threshold.
    if (
        s.weeks_to_threshold is not None
        and 0 < s.weeks_to_threshold <= cfg.projection_weeks
        and s.trend_per_week
    ):
        threshold = _worse_threshold(m, s.status_current)
        out.append(
            Insight(
                "warning",
                t("ins.trend.title", metric=m.label),
                t(
                    "ins.trend.detail",
                    rate=m.format(s.trend_per_week),
                    threshold=m.format(threshold),
                    n=max(1, round(s.weeks_to_threshold)),
                ),
                m.key,
            )
        )
    return out


def next_full_window_end(latest_end: date, event_day: date) -> date:
    """End of the first weekly period whose 28-day window starts after the event."""
    end = latest_end
    while end - timedelta(days=27) <= event_day:
        end += timedelta(weeks=1)
    return end


def event_insights(
    event: Event, summaries: dict[str, MetricSummary], cfg: AnalysisConfig
) -> list[Insight]:
    """Measures an event's effect by comparing full windows before and after it.

    "Before" is the last period whose window ends before the event; "after" is the most
    recent period whose window starts after the event. Windows that contain the event day
    mix both states and are ignored.
    """
    when = fmt_date(event.date)
    all_series = [p for s in summaries.values() for p in s.series]
    if not all_series:
        return []
    latest_end = max(p.last_date for p in all_series)
    if not any(p.last_date < event.date for p in all_series):
        return []

    changes: list[tuple[MetricDef, Period, Period, float]] = []
    after_window: Period | None = None
    for s in summaries.values():
        before = next(
            (p for p in reversed(s.series) if p.last_date < event.date and p.p75 is not None),
            None,
        )
        after = next(
            (p for p in reversed(s.series) if p.first_date > event.date and p.p75 is not None),
            None,
        )
        if before is None or after is None or not before.p75:
            continue
        after_window = after
        pct = (after.p75 - before.p75) / before.p75 * 100  # type: ignore[operator]
        if abs(pct) >= cfg.regression_pct:
            changes.append((s.metric, before, after, pct))

    if after_window is None:
        full_end = next_full_window_end(latest_end, event.date)
        return [
            Insight(
                "info",
                t("ins.event.waiting.title", label=event.label, date=when),
                t("ins.event.waiting.detail", end=fmt_date(full_end)),
            )
        ]
    if not changes:
        return [
            Insight(
                "info",
                t("ins.event.none.title", label=event.label, date=when),
                t("ins.event.none.detail", pct=f"{cfg.regression_pct:.0f}"),
            )
        ]
    worse = any(pct > 0 for *_, pct in changes)
    parts = [
        f"{m.label} {'+' if pct > 0 else '−'}{abs(pct):.0f}% "
        f"({m.format(b.p75)} → {m.format(a.p75)})"
        for m, b, a, pct in changes
    ]
    return [
        Insight(
            "warning" if worse else "good",
            t("ins.event.effect.title", label=event.label, date=when),
            t("ins.event.effect.detail", parts="; ".join(parts)),
        )
    ]


def analyze_series(
    origin: str,
    form_factor: str,
    periods: list[Period],
    baseline: Baseline | None,
    cfg: AnalysisConfig,
    events: tuple[Event, ...] = (),
) -> SeriesAnalysis:
    """Analyzes one series (origin × form factor).

    Args:
        origin: Origin being analyzed.
        form_factor: Form factor being analyzed.
        periods: All stored periods for the series.
        baseline: Frozen baseline, or ``None`` to treat everything as baseline.
        cfg: Detector parameters.
        events: Known changes; those that apply to the origin are annotated and measured.
    """
    by_metric: dict[str, list[Period]] = {}
    for p in sorted(periods, key=lambda p: p.last_date):
        by_metric.setdefault(p.metric, []).append(p)
    all_dates = sorted({p.last_date for p in periods})
    if not all_dates:
        return SeriesAnalysis(origin, form_factor, "empty", baseline, None, None, 0)

    baseline_end = baseline.end_date if baseline else all_dates[-1]
    baseline_start = baseline.start_date if baseline else all_dates[0]
    new_dates = [d for d in all_dates if d > baseline_end]
    current_date = all_dates[-1]
    mode: Literal["monitoring", "initial"] = "monitoring" if new_dates else "initial"

    result = SeriesAnalysis(
        origin, form_factor, mode, baseline, None, None, new_period_count=len(new_dates)
    )
    statuses_cur: dict[str, Status | None] = {}
    statuses_ref: dict[str, Status | None] = {}

    for metric in METRICS:
        series = by_metric.get(metric.key, [])
        if not series:
            continue
        current = next((p for p in series if p.last_date == current_date), None)
        if mode == "monitoring":
            reference = [p for p in series if baseline_start <= p.last_date <= baseline_end]
        else:
            cutoff = (current.first_date if current else current_date) - timedelta(days=1)
            reference = [p for p in series if p.last_date <= cutoff]
        summary = _summarize(metric, series, current, reference, cfg)
        result.summaries[metric.key] = summary
        result.insights.extend(_metric_insights(summary, cfg))
        statuses_cur[metric.key] = summary.status_current
        statuses_ref[metric.key] = summary.status_ref
        if current and result.current_window is None:
            result.current_window = (current.first_date, current.last_date)
        if reference and result.reference_window is None:
            result.reference_window = (reference[0].first_date, reference[-1].last_date)

    result.cwv_pass_current = cwv_pass(statuses_cur)
    result.cwv_pass_ref = cwv_pass(statuses_ref)
    if result.cwv_pass_ref is True and result.cwv_pass_current is False:
        result.insights.append(
            Insight(
                "critical",
                t("ins.cwv_lost.title"),
                t("ins.cwv_lost.detail"),
            )
        )
    elif result.cwv_pass_ref is False and result.cwv_pass_current is True:
        result.insights.append(
            Insight(
                "good",
                t("ins.cwv_gained.title"),
                t("ins.cwv_gained.detail"),
            )
        )
    result.events = [e for e in events if e.applies_to(origin)]
    for event in result.events:
        result.insights.extend(event_insights(event, result.summaries, cfg))
    if not any(i.severity != "info" for i in result.insights):
        result.insights.append(
            Insight(
                "info",
                t("ins.stable.title"),
                t("ins.stable.detail"),
            )
        )
    result.insights.sort(key=lambda i: SEVERITY_ORDER[i.severity])
    return result


def compare_form_factors(analyses: list[SeriesAnalysis], ratio: float = 1.5) -> list[Insight]:
    """Flags metrics where phone is much worse than desktop on the same origin."""
    phone = next((a for a in analyses if a.form_factor == "PHONE"), None)
    desktop = next((a for a in analyses if a.form_factor == "DESKTOP"), None)
    if phone is None or desktop is None:
        return []
    out: list[Insight] = []
    for metric in CORE_METRICS:
        ps, ds = phone.summaries.get(metric.key), desktop.summaries.get(metric.key)
        if not ps or not ds or not ps.current or not ds.current:
            continue
        pv, dv = ps.current.p75, ds.current.p75
        if pv is None or dv is None or dv <= 0:
            continue
        if pv / dv >= ratio and ps.status_current != "good":
            out.append(
                Insight(
                    "info",
                    t("ins.mobile.title", metric=metric.label, ratio=num(pv / dv, 1)),
                    t("ins.mobile.detail", phone=metric.format(pv), desktop=metric.format(dv)),
                    metric.key,
                )
            )
    return out
