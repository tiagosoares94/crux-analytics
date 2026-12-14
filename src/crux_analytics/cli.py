"""Interface de linha de comando."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

from crux_analytics import __version__
from crux_analytics.analysis import SeriesAnalysis, analyze_series, compare_form_factors
from crux_analytics.client import CruxError, CruxNotFoundError, fetch_history
from crux_analytics.compare import build_scenario
from crux_analytics.compare_report import compare_payload, render_compare
from crux_analytics.config import AnalysisConfig, Config, ConfigError, load_config
from crux_analytics.index_page import write_index
from crux_analytics.demo import DEMO_ORIGIN, demo_periods
from crux_analytics.models import Baseline, Event
from crux_analytics.report import SEVERITY_LABELS, insights_payload, render_report
from crux_analytics.storage import Store


def _log(msg: str) -> None:
    print(msg, file=sys.stderr)


def cmd_fetch(cfg: Config) -> int:
    """Baixa o histórico de todas as séries e congela baselines que ainda não existem."""
    api_key = cfg.api_key()
    failures = 0
    with Store(cfg.database) as store:
        for origin, kind in cfg.targets():
            for ff in cfg.form_factors:
                try:
                    periods = fetch_history(origin, ff, api_key, cfg.period_count, kind=kind)
                except CruxNotFoundError as exc:
                    _log(f"  aviso: {exc}")
                    continue
                except CruxError as exc:
                    _log(f"  erro: {exc}")
                    failures += 1
                    continue
                new = store.upsert_periods(periods)
                dates = {p.last_date for p in periods}
                _log(f"{origin} [{ff}]: {len(dates)} períodos recebidos, {new} registro(s) novo(s)")
                if store.get_baseline(origin, ff) is None:
                    b = store.freeze_baseline(origin, ff)
                    if b:
                        _log(
                            f"  baseline congelada: {b.period_count} períodos "
                            f"({b.start_date} → {b.end_date})"
                        )
    return 1 if failures else 0


def _analyze_all(
    store: Store,
    series: list[tuple[str, str]],
    analysis_cfg: AnalysisConfig,
    events: tuple[Event, ...] = (),
) -> tuple[list[SeriesAnalysis], dict]:
    analyses = [
        analyze_series(
            o, ff, store.get_periods(o, ff), store.get_baseline(o, ff), analysis_cfg, events
        )
        for o, ff in series
    ]
    extra = {}
    for origin in {o for o, _ in series}:
        found = compare_form_factors([a for a in analyses if a.origin == origin])
        if found:
            extra[origin] = found
    return analyses, extra


def _write_report(analyses: list[SeriesAnalysis], extra: dict, out_dir: Path, name: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / f"{name}.html"
    html_path.write_text(render_report(analyses, extra), encoding="utf-8")
    (out_dir / f"{name}.json").write_text(
        json.dumps(insights_payload(analyses, extra), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    write_index(out_dir)
    return html_path


def _print_summary(analyses: list[SeriesAnalysis], extra: dict) -> None:
    for a in analyses:
        cwv = {True: "aprovado", False: "reprovado", None: "sem dados"}[a.cwv_pass_current]
        print(f"\n{a.origin} [{a.form_factor}] — Core Web Vitals {cwv}")
        items = a.insights + (extra.get(a.origin, []) if a.form_factor == "PHONE" else [])
        for i in items:
            print(f"  [{SEVERITY_LABELS[i.severity]:>8}] {i.title}")


def cmd_report(cfg: Config, out: Path | None) -> int:
    """Gera o relatório HTML e o JSON de insights a partir do banco local."""
    with Store(cfg.database) as store:
        available = set(store.list_series())
        series = [
            (o, ff) for o, _ in cfg.targets() for ff in cfg.form_factors if (o, ff) in available
        ]
        if not series:
            _log("Nenhum dado no banco. Rode `crux-analytics fetch` primeiro.")
            return 1
        analyses, extra = _analyze_all(store, series, cfg.analysis, cfg.events)
    name = f"crux-{datetime.now():%Y-%m-%d}"
    path = _write_report(analyses, extra, out or cfg.output_dir, name)
    (path.parent / "latest.html").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    _print_summary(analyses, extra)
    print(f"\nRelatório: {path}")
    print(f"Início:    {path.parent / 'index.html'}")
    return 0


def cmd_compare(
    cfg: Config,
    event_label: str | None,
    before: date | None,
    after: date | None,
    out: Path | None,
) -> int:
    """Gera a página "Antes × Depois" (reports/antes-depois.html)."""
    event: Event | None = None
    span = None
    title = None
    if event_label:
        event = next((e for e in cfg.events if e.label == event_label), None)
        if event is None:
            _log(f"Evento não encontrado no config: {event_label!r}")
            return 1
    elif before is None and cfg.compare is not None:
        span = (cfg.compare.start, cfg.compare.end)
        title = cfg.compare.label
    elif before is None and cfg.events:
        event = cfg.events[-1]
    if event is None and span is None and before is None:
        _log("Cadastre um [[events]] no config.toml ou informe --before (e opcionalmente --after).")
        return 1

    with Store(cfg.database) as store:
        available = set(store.list_series())
        series = {
            (o, ff): store.get_periods(o, ff)
            for o, _ in cfg.targets()
            for ff in cfg.form_factors
            if (o, ff) in available
        }
    if event is not None:
        series = {k: v for k, v in series.items() if event.applies_to(k[0])}
    try:
        scenario = build_scenario(
            series, event=event, before=before, after=after, span=span, label=title
        )
    except ValueError as exc:
        _log(f"Não foi possível montar a comparação: {exc}")
        return 1

    out_dir = out or cfg.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "antes-depois.html"
    path.write_text(render_compare(scenario), encoding="utf-8")
    (out_dir / "antes-depois.json").write_text(
        json.dumps(compare_payload(scenario), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_index(out_dir)
    bw, aw = scenario.before_window, scenario.after_window
    print(f"\nAntes × Depois — {scenario.label}")
    print(f"  antes:  {bw[0]} → {bw[1]}" if bw else "  antes:  —")
    if aw:
        print(f"  depois: {aw[0]} → {aw[1]}")
    else:
        print(f"  depois: aguardando (1º período inteiro termina em {scenario.expected_after_end})")
    print(f"Página: {path}")
    return 0


def cmd_baseline(cfg: Config, action: str, origin: str | None, ff: str | None) -> int:
    """Mostra ou recongela baselines."""
    with Store(cfg.database) as store:
        targets = [
            (o, f)
            for o, f in store.list_series()
            if (origin is None or o == origin.rstrip("/")) and (ff is None or f == ff.upper())
        ]
        if not targets:
            _log("Nenhuma série encontrada.")
            return 1
        for o, f in targets:
            b: Baseline | None
            b = store.freeze_baseline(o, f) if action == "freeze" else store.get_baseline(o, f)
            label = "congelada" if action == "freeze" else "atual"
            if b:
                print(
                    f"{o} [{f}] baseline {label}: {b.period_count} períodos, "
                    f"{b.start_date} → {b.end_date}"
                )
            else:
                print(f"{o} [{f}]: sem baseline")
    return 0


def cmd_demo(out_dir: Path) -> int:
    """Gera um relatório de exemplo com dados sintéticos."""
    periods, baseline_end = demo_periods()
    with Store(":memory:") as store:
        store.upsert_periods(p for p in periods if p.last_date <= baseline_end)
        for ff in ("PHONE", "DESKTOP"):
            store.freeze_baseline(DEMO_ORIGIN, ff)
        store.upsert_periods(p for p in periods if p.last_date > baseline_end)
        analyses, extra = _analyze_all(
            store, [(DEMO_ORIGIN, "PHONE"), (DEMO_ORIGIN, "DESKTOP")], AnalysisConfig()
        )
    path = _write_report(analyses, extra, out_dir, "demo")
    _print_summary(analyses, extra)
    print(f"\nRelatório de demonstração (dados sintéticos): {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Monta o parser de argumentos."""
    parser = argparse.ArgumentParser(
        prog="crux-analytics", description="Análise de Core Web Vitals via CrUX History API."
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "-c", "--config", type=Path, default=Path("config.toml"), help="arquivo de configuração"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("fetch", help="baixa o histórico e congela a baseline na primeira execução")
    rep = sub.add_parser("report", help="gera o relatório HTML + JSON de insights")
    rep.add_argument("-o", "--out", type=Path, help="pasta de saída")
    run = sub.add_parser("run", help="fetch + report + compare (uso em cron)")
    run.add_argument("-o", "--out", type=Path, help="pasta de saída")

    base = sub.add_parser("baseline", help="mostra ou recongela a baseline")
    base.add_argument("action", choices=["show", "freeze"])
    base.add_argument("--origin")
    base.add_argument("--form-factor")
    cmp_ = sub.add_parser("compare", help="página Antes × Depois de uma mudança")
    cmp_.add_argument("--event", help="label do evento (padrão: o mais recente do config)")
    cmp_.add_argument("--before", type=date.fromisoformat, help="fim da janela antes (AAAA-MM-DD)")
    cmp_.add_argument("--after", type=date.fromisoformat, help="fim da janela depois (AAAA-MM-DD)")
    cmp_.add_argument("-o", "--out", type=Path, help="pasta de saída")
    demo = sub.add_parser("demo", help="relatório de exemplo com dados sintéticos")
    demo.add_argument("-o", "--out", type=Path, default=Path("reports"))
    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada da CLI."""
    args = build_parser().parse_args(argv)
    if args.command == "demo":
        return cmd_demo(args.out)
    try:
        cfg = load_config(args.config)
        if args.command == "fetch":
            return cmd_fetch(cfg)
        if args.command == "report":
            return cmd_report(cfg, args.out)
        if args.command == "compare":
            return cmd_compare(cfg, args.event, args.before, args.after, args.out)
        if args.command == "run":
            code = cmd_fetch(cfg)
            code = cmd_report(cfg, args.out) or code
            if cfg.events or cfg.compare:
                code = cmd_compare(cfg, None, None, None, args.out) or code
            return code
        return cmd_baseline(cfg, args.action, args.origin, args.form_factor)
    except ConfigError as exc:
        _log(f"Erro de configuração: {exc}")
        return 2
