"""Cenário "antes × depois": compara duas janelas de 28 dias em todos os alvos.

O CrUX só publica janelas móveis de 28 dias. Para medir uma mudança sem mistura de
estados, o "antes" é a última janela que termina antes da mudança e o "depois" é a
janela mais recente que começa depois dela.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from crux_analytics.analysis import cwv_pass, next_full_window_end
from crux_analytics.metrics import METRICS, MetricDef, Status
from crux_analytics.models import Event, Period

STABLE_PCT = 5.0
STABLE_CLS = 0.02


@dataclass
class MetricChange:
    """Uma métrica de um alvo nas duas janelas."""

    metric: MetricDef
    before: Period | None
    after: Period | None

    @property
    def delta(self) -> float | None:
        """Diferença absoluta do p75 (depois − antes)."""
        if not self.before or not self.after or self.before.p75 is None or self.after.p75 is None:
            return None
        return self.after.p75 - self.before.p75

    @property
    def pct(self) -> float | None:
        """Diferença percentual do p75."""
        d = self.delta
        if d is None or not self.before or not self.before.p75:
            return None
        return d / self.before.p75 * 100

    @property
    def direction(self) -> str | None:
        """``better``, ``worse``, ``stable`` ou ``None`` sem dados."""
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
    """Comparação de uma origin/URL em um form factor."""

    target: str
    form_factor: str
    changes: dict[str, MetricChange] = field(default_factory=dict)

    def cwv(self, side: str) -> bool | None:
        """Aprovação em Core Web Vitals no lado ``before`` ou ``after``."""
        return cwv_pass(
            {
                k: (c.status_before if side == "before" else c.status_after)
                for k, c in self.changes.items()
            }
        )


@dataclass
class Scenario:
    """Resultado completo do antes × depois."""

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
        """Verdadeiro enquanto não existe janela "depois"."""
        return self.after_end is None


def _pick(series: list[Period], end: date | None) -> Period | None:
    """Período mais recente com fim ≤ ``end`` e p75 publicado."""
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
    """Monta o cenário a partir de um evento, de um período de mudanças ou de datas.

    Args:
        series: Períodos por (alvo, form factor).
        event: Mudança a medir; define as janelas quando ``before``/``after`` são omitidos.
        before: Fim (ou data limite) da janela "antes".
        after: Fim (ou data limite) da janela "depois".
        span: Primeira e última mudança de um conjunto: o "antes" termina antes da
            primeira e o "depois" começa após a última (efeito combinado).
        label: Título do cenário (padrão: o label do evento).

    Raises:
        ValueError: Se não houver evento nem datas suficientes.
    """
    all_periods = [p for ps in series.values() for p in ps if p.p75 is not None]
    if not all_periods:
        raise ValueError("Sem dados para comparar.")
    ends = sorted({p.last_date for p in all_periods})
    expected: date | None = None

    if span is None and event is not None:
        span = (event.date, event.date)
    if span is not None and span[1] < span[0]:
        raise ValueError("O fim do período de mudanças precisa ser depois do início.")

    if before is None:
        if span is None:
            raise ValueError("Informe um evento ou a data do 'antes'.")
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
        raise ValueError("Não há período anterior à data pedida.")
    if after is not None and after <= before:
        raise ValueError("A janela 'depois' precisa terminar depois da janela 'antes'.")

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
        label = f"{title} ({span[0].strftime('%d/%m/%Y')} – {span[1].strftime('%d/%m/%Y')})"
    elif title and span:
        label = f"{title} ({span[0].strftime('%d/%m/%Y')})"
    else:
        label = title or "Comparação entre períodos"
    return Scenario(label, before, after, expected, comparisons, event)
