"""Comparação dos períodos recentes com a baseline e geração de insights.

Dois modos:

* **monitoramento** — existem períodos coletados depois da baseline congelada.
  O período mais recente é comparado com todos os períodos da baseline.
* **inicial** — ainda não há períodos novos. O período mais recente da baseline é
  comparado com os períodos anteriores que *não se sobrepõem* à sua janela de 28 dias
  (as janelas semanais do CrUX se sobrepõem, então comparar com as vizinhas
  esconderia mudanças).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import combinations
from typing import Literal

from crux_analytics.config import AnalysisConfig
from crux_analytics.metrics import CORE_METRICS, METRICS, STATUS_LABELS, MetricDef, Status
from crux_analytics.models import Baseline, Event, Period

Severity = Literal["critical", "serious", "warning", "good", "info"]
SEVERITY_ORDER: dict[str, int] = {"critical": 0, "serious": 1, "warning": 2, "good": 3, "info": 4}
MAD_TO_SIGMA = 1.4826


@dataclass(frozen=True)
class Insight:
    """Uma observação acionável sobre uma série."""

    severity: Severity
    title: str
    detail: str
    metric: str | None = None


@dataclass
class MetricSummary:
    """Estatísticas de uma métrica comparando o período atual com a referência."""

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
    """Resultado da análise de uma origin em um form factor."""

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
    """Inclinação de Theil-Sen (mediana das inclinações entre pares); robusta a outliers."""
    slopes = [(y2 - y1) / (x2 - x1) for (x1, y1), (x2, y2) in combinations(points, 2) if x2 != x1]
    return statistics.median(slopes) if slopes else None


def cwv_pass(statuses: dict[str, Status | None]) -> bool | None:
    """Avaliação de Core Web Vitals: passa se LCP, INP e CLS estiverem bons no p75."""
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
                    f"{m.label}: sem dados no período atual",
                    "O CrUX não publicou p75 para esta janela (tráfego insuficiente).",
                    m.key,
                )
            )
        return out

    cur_fmt = m.format(s.current.p75)
    ref_fmt = m.format(s.ref_median)
    rank = {"good": 0, "ni": 1, "poor": 2}

    # 1. Mudança de faixa (bom / precisa melhorar / ruim).
    if s.status_ref and s.status_current and s.status_ref != s.status_current:
        worse = rank[s.status_current] > rank[s.status_ref]
        out.append(
            Insight(
                ("critical" if s.status_current == "poor" else "serious") if worse else "good",
                f"{m.label} {'caiu' if worse else 'subiu'} para "
                f"“{STATUS_LABELS[s.status_current]}”",
                f"p75 foi de {ref_fmt} (mediana da baseline, "
                f"“{STATUS_LABELS[s.status_ref]}”) para {cur_fmt}.",
                m.key,
            )
        )

    # 2. Variação significativa dentro da mesma faixa.
    elif s.delta_pct is not None and abs(s.delta_pct) >= cfg.regression_pct:
        beyond_noise = s.z_score is None or abs(s.z_score) >= cfg.z_threshold
        if beyond_noise:
            worse = s.delta_pct > 0
            z_txt = f", z = {s.z_score:+.1f}".replace(".", ",") if s.z_score is not None else ""
            severity: Severity = (
                ("warning" if s.status_current == "good" else "serious") if worse else "good"
            )
            # CLS é publicado com 2 casas; percentual sobre valores ~0 engana.
            amount = (
                f"{abs(s.delta_pct):.0f}%" if m.unit else m.format(abs(s.delta_abs or 0))
            )
            out.append(
                Insight(
                    severity,
                    f"{m.label} {'piorou' if worse else 'melhorou'} {amount} contra a baseline",
                    f"p75 {cur_fmt} vs. mediana {ref_fmt} "
                    f"({m.format_delta(s.delta_abs or 0)}{z_txt}).",
                    m.key,
                )
            )

    # 3. Queda na fatia de experiências boas.
    if s.good_share_ref is not None and s.current.good is not None:
        drop_pp = (s.good_share_ref - s.current.good) * 100
        if drop_pp >= cfg.good_share_drop_pp:
            out.append(
                Insight(
                    "warning",
                    f"{m.label}: {f'{drop_pp:.1f}'.replace('.', ',')} p.p. a menos de "
                    "experiências boas",
                    f"{s.current.good * 100:.0f}% boas agora vs. "
                    f"{s.good_share_ref * 100:.0f}% na baseline.",
                    m.key,
                )
            )

    # 4. Tendência que projeta cruzar o próximo limite.
    if (
        s.weeks_to_threshold is not None
        and 0 < s.weeks_to_threshold <= cfg.projection_weeks
        and s.trend_per_week
    ):
        threshold = _worse_threshold(m, s.status_current)
        out.append(
            Insight(
                "warning",
                f"{m.label} em tendência de piora",
                f"Subindo cerca de {m.format(s.trend_per_week)}/semana. Nesse ritmo passa de "
                f"{m.format(threshold)} em ~{s.weeks_to_threshold:.0f} semana(s).",
                m.key,
            )
        )
    return out


def next_full_window_end(latest_end: date, event_day: date) -> date:
    """Fim do primeiro período semanal cuja janela de 28 dias começa depois do evento."""
    end = latest_end
    while end - timedelta(days=27) <= event_day:
        end += timedelta(weeks=1)
    return end


def event_insights(
    event: Event, summaries: dict[str, MetricSummary], cfg: AnalysisConfig
) -> list[Insight]:
    """Mede o efeito de um evento comparando janelas inteiras antes e depois dele.

    "Antes" é o último período cuja janela termina antes do evento; "depois" é o período
    mais recente cuja janela começa após o evento. Janelas que contêm o dia do evento
    misturam os dois estados e são ignoradas.
    """
    when = event.date.strftime("%d/%m/%Y")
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
                f"“{event.label}” ({when}): aguardando dados",
                f"O primeiro período de 28 dias inteiro depois da mudança termina em "
                f"{full_end.strftime('%d/%m/%Y')} e deve aparecer na API alguns dias depois. "
                "Até lá, os períodos misturam os dois estados.",
            )
        ]
    if not changes:
        return [
            Insight(
                "info",
                f"“{event.label}” ({when}): sem efeito significativo",
                f"Nenhuma métrica mudou {cfg.regression_pct:.0f}% ou mais entre a janela "
                "anterior e a posterior ao evento.",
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
            f"Efeito de “{event.label}” ({when})",
            "Janela anterior vs. posterior ao evento: " + "; ".join(parts) + ".",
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
    """Analisa uma série (origin × form factor).

    Args:
        origin: Origin analisada.
        form_factor: Form factor analisado.
        periods: Todos os períodos armazenados da série.
        baseline: Baseline congelada, ou ``None`` para tratar tudo como baseline.
        cfg: Parâmetros dos detectores.
        events: Mudanças conhecidas; as que valem para a origin são anotadas e medidas.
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
                "Core Web Vitals deixou de passar",
                "Na baseline LCP, INP e CLS estavam bons no p75; no período atual não estão mais.",
            )
        )
    elif result.cwv_pass_ref is False and result.cwv_pass_current is True:
        result.insights.append(
            Insight(
                "good",
                "Core Web Vitals passou a ser aprovado",
                "LCP, INP e CLS estão todos bons no p75 do período atual.",
            )
        )
    result.events = [e for e in events if e.applies_to(origin)]
    for event in result.events:
        result.insights.extend(event_insights(event, result.summaries, cfg))
    if not any(i.severity != "info" for i in result.insights):
        result.insights.append(
            Insight(
                "info",
                "Sem mudanças significativas",
                "Nenhuma métrica saiu do padrão da baseline no período atual.",
            )
        )
    result.insights.sort(key=lambda i: SEVERITY_ORDER[i.severity])
    return result


def compare_form_factors(analyses: list[SeriesAnalysis], ratio: float = 1.5) -> list[Insight]:
    """Destaca métricas em que o celular está muito pior que o desktop na mesma origin."""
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
                    f"{metric.label} no celular é {pv / dv:.1f}× o do desktop".replace(".", ","),
                    f"Celular {metric.format(pv)} vs. desktop {metric.format(dv)}. "
                    "A otimização deve priorizar dispositivos móveis.",
                    metric.key,
                )
            )
    return out
