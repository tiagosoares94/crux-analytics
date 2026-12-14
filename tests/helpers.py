from __future__ import annotations

from datetime import date, timedelta

from crux_analytics.models import Period

END = date(2026, 9, 26)


def make_series(
    metric: str,
    values: list[float | None],
    form_factor: str = "PHONE",
    origin: str = "https://x.test",
    good: float | None = 0.8,
) -> list[Period]:
    """Série semanal terminando em END, um valor por período."""
    n = len(values)
    out = []
    for i, v in enumerate(values):
        last = END - timedelta(weeks=n - 1 - i)
        out.append(
            Period(origin, form_factor, metric, last - timedelta(days=27), last, v, good, 0.15, 0.05)
        )
    return out
