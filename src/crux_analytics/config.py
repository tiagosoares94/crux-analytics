"""Carregamento de configuração (config.toml + variáveis de ambiente)."""

from __future__ import annotations

import os
import tomllib
from datetime import date
from urllib.parse import urlsplit

from crux_analytics.models import Event
from dataclasses import dataclass, field
from pathlib import Path

VALID_FORM_FACTORS = ("PHONE", "DESKTOP", "TABLET", "ALL")


class ConfigError(Exception):
    """Configuração inválida ou ausente."""


@dataclass(frozen=True)
class AnalysisConfig:
    """Parâmetros dos detectores de insights."""

    regression_pct: float = 10.0
    z_threshold: float = 2.0
    trend_window: int = 8
    good_share_drop_pp: float = 5.0
    projection_weeks: int = 12


@dataclass(frozen=True)
class CompareConfig:
    """Período de mudanças medido em conjunto pela página Antes × Depois."""

    label: str
    start: date
    end: date


@dataclass(frozen=True)
class Config:
    """Configuração completa do projeto."""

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
        """Pares (alvo, tipo) a consultar, com tipo ``origin`` ou ``url``."""
        return [(o, "origin") for o in self.origins] + [(u, "url") for u in self.urls]

    def api_key(self) -> str:
        """Lê a chave da API do ambiente.

        Raises:
            ConfigError: Se a variável não estiver definida.
        """
        key = os.environ.get(self.api_key_env, "").strip()
        if not key:
            raise ConfigError(
                f"Defina a variável de ambiente {self.api_key_env} com sua chave da CrUX API, "
                f"ou crie um arquivo .env ao lado do config.toml com a linha "
                f"{self.api_key_env}=sua-chave"
            )
        return key


def load_dotenv(path: Path) -> None:
    """Carrega pares ``CHAVE=valor`` de um arquivo .env sem sobrescrever o ambiente."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigError(f"Linha inválida em {path}: use o formato NOME=valor.")
        name, value = line.split("=", 1)
        os.environ.setdefault(name.strip(), value.strip().strip("'\""))


def load_config(path: Path) -> Config:
    """Lê e valida o arquivo de configuração.

    Caminhos relativos são resolvidos a partir da pasta do arquivo.

    Raises:
        ConfigError: Se o arquivo não existir ou tiver valores inválidos.
    """
    if not path.is_file():
        raise ConfigError(f"Arquivo de configuração não encontrado: {path}")
    with path.open("rb") as fh:
        raw = tomllib.load(fh)

    base = path.resolve().parent
    load_dotenv(base / ".env")
    crux = raw.get("crux", {})
    origins = tuple(o.rstrip("/") for o in crux.get("origins", []))
    urls = tuple(crux.get("urls", []))
    if not origins and not urls:
        raise ConfigError("Informe ao menos uma origin em [crux].origins ou uma URL em [crux].urls.")
    for target in (*origins, *urls):
        if not target.startswith(("http://", "https://")):
            raise ConfigError(f"Endereço inválido (precisa de http:// ou https://): {target}")
    for origin in origins:
        if urlsplit(origin).path not in ("", "/"):
            raise ConfigError(
                f"Origin não pode ter caminho: {origin}. "
                "Para monitorar uma página específica, coloque-a em [crux].urls."
            )

    form_factors = tuple(ff.upper() for ff in crux.get("form_factors", ["PHONE", "DESKTOP"]))
    invalid = [ff for ff in form_factors if ff not in VALID_FORM_FACTORS]
    if invalid:
        raise ConfigError(f"form_factors inválidos: {invalid}. Use {VALID_FORM_FACTORS}.")

    period_count = int(crux.get("period_count", 40))
    if not 1 <= period_count <= 40:
        raise ConfigError("period_count precisa estar entre 1 e 40.")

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
            raise ConfigError(f"Data inválida em [[events]]: {when!r} (use AAAA-MM-DD).") from exc
        label = str(raw_event.get("label", "")).strip()
        if not label:
            raise ConfigError(f"Evento de {when} sem label.")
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
            raise ConfigError("[compare] precisa de start e end no formato AAAA-MM-DD.") from exc
        if end < start:
            raise ConfigError("[compare] end precisa ser igual ou posterior a start.")
        compare = CompareConfig(str(c.get("label", "Mudanças no site")).strip(), start, end)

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
