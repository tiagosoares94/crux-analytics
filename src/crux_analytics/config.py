"""Configuration loading (config.toml + environment variables)."""

from __future__ import annotations

import os
import tomllib
from datetime import date
from urllib.parse import urlsplit

from dataclasses import dataclass, field
from pathlib import Path

from crux_analytics.text import t
from crux_analytics.models import Event

VALID_FORM_FACTORS = ("PHONE", "DESKTOP", "TABLET", "ALL")


class ConfigError(Exception):
    """Invalid or missing configuration."""


@dataclass(frozen=True)
class AnalysisConfig:
    """Insight detector parameters."""

    regression_pct: float = 10.0
    z_threshold: float = 2.0
    trend_window: int = 8
    good_share_drop_pp: float = 5.0
    projection_weeks: int = 12


@dataclass(frozen=True)
class CompareConfig:
    """Period of changes measured together by the Before × After page."""

    label: str
    start: date
    end: date


@dataclass(frozen=True)
class Config:
    """Full project configuration."""

    origins: tuple[str, ...]
    urls: tuple[str, ...] = ()
    form_factors: tuple[str, ...] = ("PHONE", "DESKTOP")
    api_key_env: str = "CRUX_API_KEY"
    period_count: int = 40
    database: Path = Path("data/crux.sqlite")
    output_dir: Path = Path("reports")
    analysis: AnalysisConfig = field(default_factory=AnalysisConfig)
    events: tuple[Event, ...] = ()
    compare: CompareConfig | None = None

    def targets(self) -> list[tuple[str, str]]:
        """(target, kind) pairs to query, where kind is ``origin`` or ``url``."""
        return [(o, "origin") for o in self.origins] + [(u, "url") for u in self.urls]

    def api_key(self) -> str:
        """Reads the API key from the environment.

        Raises:
            ConfigError: If the variable is not set.
        """
        key = os.environ.get(self.api_key_env, "").strip()
        if not key:
            raise ConfigError(t("cfg.no_key", name=self.api_key_env))
        return key


def load_dotenv(path: Path) -> None:
    """Loads ``KEY=value`` pairs from a .env file without overwriting the environment."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigError(t("cfg.dotenv", path=path))
        name, value = line.split("=", 1)
        os.environ.setdefault(name.strip(), value.strip().strip("'\""))


def load_config(path: Path) -> Config:
    """Reads and validates the configuration file.

    Relative paths are resolved from the file's directory.

    Raises:
        ConfigError: If the file does not exist or has invalid values.
    """
    if not path.is_file():
        raise ConfigError(t("cfg.missing", path=path))
    with path.open("rb") as fh:
        raw = tomllib.load(fh)

    base = path.resolve().parent
    load_dotenv(base / ".env")
    crux = raw.get("crux", {})
    origins = tuple(o.rstrip("/") for o in crux.get("origins", []))
    urls = tuple(crux.get("urls", []))
    if not origins and not urls:
        raise ConfigError(t("cfg.no_targets"))
    for target in (*origins, *urls):
        if not target.startswith(("http://", "https://")):
            raise ConfigError(t("cfg.bad_target", target=target))
    for origin in origins:
        if urlsplit(origin).path not in ("", "/"):
            raise ConfigError(t("cfg.origin_path", origin=origin))

    form_factors = tuple(ff.upper() for ff in crux.get("form_factors", ["PHONE", "DESKTOP"]))
    invalid = [ff for ff in form_factors if ff not in VALID_FORM_FACTORS]
    if invalid:
        raise ConfigError(t("cfg.form_factors", invalid=invalid, valid=VALID_FORM_FACTORS))

    period_count = int(crux.get("period_count", 40))
    if not 1 <= period_count <= 40:
        raise ConfigError(t("cfg.period_count"))

    analysis_raw = raw.get("analysis", {})
    analysis = AnalysisConfig(
        **{k: v for k, v in analysis_raw.items() if k in AnalysisConfig.__dataclass_fields__}
    )

    events: list[Event] = []
    for raw_event in raw.get("events", []):
        when = raw_event.get("date")
        try:
            when = when if isinstance(when, date) else date.fromisoformat(str(when))
        except ValueError as exc:
            raise ConfigError(t("cfg.event_date", value=when)) from exc
        label = str(raw_event.get("label", "")).strip()
        if not label:
            raise ConfigError(t("cfg.event_label", date=when))
        events.append(Event(when, label, tuple(raw_event.get("targets", []))))
    events.sort(key=lambda e: e.date)

    compare: CompareConfig | None = None
    if "compare" in raw:
        c = raw["compare"]
        try:
            start, end = (
                v if isinstance(v, date) else date.fromisoformat(str(v))
                for v in (c.get("start"), c.get("end"))
            )
        except (TypeError, ValueError) as exc:
            raise ConfigError(t("cfg.compare_dates")) from exc
        if end < start:
            raise ConfigError(t("cfg.compare_order"))
        label = str(c.get("label", t("cmp.label.span_default"))).strip()
        compare = CompareConfig(label, start, end)

    return Config(
        compare=compare,
        events=tuple(events),
        origins=origins,
        urls=urls,
        form_factors=form_factors,
        api_key_env=crux.get("api_key_env", "CRUX_API_KEY"),
        period_count=period_count,
        database=base / raw.get("storage", {}).get("database", "data/crux.sqlite"),
        output_dir=base / raw.get("report", {}).get("output_dir", "reports"),
        analysis=analysis,
    )
