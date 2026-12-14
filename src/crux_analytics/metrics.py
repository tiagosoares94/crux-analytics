"""Definições das métricas do CrUX e dos limites oficiais de Core Web Vitals."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Status = Literal["good", "ni", "poor"]

STATUS_LABELS: dict[str, str] = {
    "good": "Bom",
    "ni": "Precisa melhorar",
    "poor": "Ruim",
}


@dataclass(frozen=True)
class MetricDef:
    """Uma métrica do CrUX.

    Attributes:
        key: Identificador curto usado no projeto (ex.: ``lcp``).
        api_names: Nomes aceitos na resposta da API.
        label: Nome exibido.
        unit: ``"ms"`` para tempos ou ``""`` para métricas sem unidade (CLS).
        good: Limite superior de "bom" (inclusive) no p75.
        poor: Limite a partir do qual o p75 é "ruim" (exclusivo).
        core: Se faz parte da avaliação de Core Web Vitals.
    """

    key: str
    api_names: tuple[str, ...]
    label: str
    unit: str
    good: float
    poor: float
    core: bool

    def status(self, p75: float | None) -> Status | None:
        """Classifica um p75 como bom, precisa melhorar ou ruim."""
        if p75 is None:
            return None
        if p75 <= self.good:
            return "good"
        if p75 <= self.poor:
            return "ni"
        return "poor"

    def format(self, value: float | None) -> str:
        """Formata um valor da métrica para leitura humana."""
        if value is None:
            return "—"
        if self.unit == "ms":
            if abs(value) >= 1000:
                return f"{value / 1000:.2f} s".replace(".", ",")
            return f"{value:.0f} ms"
        return f"{value:.2f}".replace(".", ",")

    def format_delta(self, delta: float) -> str:
        """Formata uma diferença absoluta com sinal."""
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
