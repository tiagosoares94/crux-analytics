"""Estruturas de dados compartilhadas."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Period:
    """Um período de coleta (janela móvel de 28 dias) de uma métrica.

    Attributes:
        origin: Origin consultada (ex.: ``https://www.example.com``).
        form_factor: ``PHONE``, ``DESKTOP``, ``TABLET`` ou ``ALL``.
        metric: Chave curta da métrica (ver :mod:`crux_analytics.metrics`).
        first_date: Primeiro dia da janela.
        last_date: Último dia da janela; identifica o período.
        p75: Percentil 75, ou ``None`` quando o CrUX não tem dados suficientes.
        good: Fração de experiências boas (0–1).
        ni: Fração de experiências que precisam melhorar (0–1).
        poor: Fração de experiências ruins (0–1).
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
    """Mudança conhecida no site (deploy, regra de cache etc.) para anotar e medir.

    Attributes:
        date: Dia em que a mudança entrou em vigor.
        label: Descrição curta.
        targets: Origins/URLs afetadas; vazio significa todas.
    """

    date: date
    label: str
    targets: tuple[str, ...] = ()

    def applies_to(self, target: str) -> bool:
        """Indica se o evento vale para a origin/URL informada."""
        return not self.targets or target in self.targets


@dataclass(frozen=True)
class Baseline:
    """Janela congelada usada como referência para os períodos seguintes."""

    origin: str
    form_factor: str
    start_date: date
    end_date: date
    period_count: int
