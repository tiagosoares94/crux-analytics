"""Persistência em SQLite dos períodos coletados e das baselines."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date, datetime, timezone
from pathlib import Path
from types import TracebackType

from crux_analytics.models import Baseline, Period

SCHEMA = """
CREATE TABLE IF NOT EXISTS periods (
    origin TEXT NOT NULL,
    form_factor TEXT NOT NULL,
    metric TEXT NOT NULL,
    first_date TEXT NOT NULL,
    last_date TEXT NOT NULL,
    p75 REAL,
    good REAL,
    ni REAL,
    poor REAL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (origin, form_factor, metric, last_date)
);
CREATE TABLE IF NOT EXISTS baselines (
    origin TEXT NOT NULL,
    form_factor TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    period_count INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (origin, form_factor)
);
"""


class Store:
    """Acesso ao banco SQLite. Use como context manager."""

    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path))
        self._conn.executescript(SCHEMA)

    def __enter__(self) -> Store:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if exc_type is None:
            self._conn.commit()
        self._conn.close()

    def upsert_periods(self, periods: Iterable[Period]) -> int:
        """Insere ou atualiza períodos. Retorna quantos eram novos."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        new = 0
        for p in periods:
            exists = self._conn.execute(
                "SELECT 1 FROM periods WHERE origin=? AND form_factor=? AND metric=? AND last_date=?",
                (p.origin, p.form_factor, p.metric, p.last_date.isoformat()),
            ).fetchone()
            new += exists is None
            self._conn.execute(
                "INSERT OR REPLACE INTO periods VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    p.origin,
                    p.form_factor,
                    p.metric,
                    p.first_date.isoformat(),
                    p.last_date.isoformat(),
                    p.p75,
                    p.good,
                    p.ni,
                    p.poor,
                    now,
                ),
            )
        self._conn.commit()
        return new

    def get_periods(self, origin: str, form_factor: str) -> list[Period]:
        """Retorna todos os períodos de uma série, ordenados por métrica e data."""
        rows = self._conn.execute(
            "SELECT origin, form_factor, metric, first_date, last_date, p75, good, ni, poor "
            "FROM periods WHERE origin=? AND form_factor=? ORDER BY metric, last_date",
            (origin, form_factor),
        ).fetchall()
        return [
            Period(
                origin=r[0],
                form_factor=r[1],
                metric=r[2],
                first_date=date.fromisoformat(r[3]),
                last_date=date.fromisoformat(r[4]),
                p75=r[5],
                good=r[6],
                ni=r[7],
                poor=r[8],
            )
            for r in rows
        ]

    def list_series(self) -> list[tuple[str, str]]:
        """Lista os pares (origin, form factor) que têm dados."""
        return [
            (r[0], r[1])
            for r in self._conn.execute(
                "SELECT DISTINCT origin, form_factor FROM periods ORDER BY origin, form_factor"
            )
        ]

    def get_baseline(self, origin: str, form_factor: str) -> Baseline | None:
        """Retorna a baseline congelada da série, se existir."""
        row = self._conn.execute(
            "SELECT start_date, end_date, period_count FROM baselines "
            "WHERE origin=? AND form_factor=?",
            (origin, form_factor),
        ).fetchone()
        if row is None:
            return None
        return Baseline(
            origin, form_factor, date.fromisoformat(row[0]), date.fromisoformat(row[1]), row[2]
        )

    def freeze_baseline(self, origin: str, form_factor: str) -> Baseline | None:
        """Congela como baseline todos os períodos já coletados da série.

        Substitui uma baseline anterior. Retorna ``None`` se a série não tiver dados.
        """
        row = self._conn.execute(
            "SELECT MIN(last_date), MAX(last_date), COUNT(DISTINCT last_date) FROM periods "
            "WHERE origin=? AND form_factor=?",
            (origin, form_factor),
        ).fetchone()
        if row is None or row[0] is None:
            return None
        self._conn.execute(
            "INSERT OR REPLACE INTO baselines VALUES (?,?,?,?,?,?)",
            (
                origin,
                form_factor,
                row[0],
                row[1],
                row[2],
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )
        self._conn.commit()
        return Baseline(
            origin, form_factor, date.fromisoformat(row[0]), date.fromisoformat(row[1]), row[2]
        )
