"""Command-line interface."""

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
from crux_analytics.text import t
from crux_analytics.index_page import write_index
from crux_analytics.demo import DEMO_ORIGIN, demo_periods
from crux_analytics.models import Baseline, Event
from crux_analytics.report import insights_payload, render_report, severity_label
from crux_analytics.storage import Store


def _log(msg: str) -> None:
    print(msg, file=sys.stderr)


def cmd_fetch(cfg: Config) -> int:
    """Downloads history for all series and freezes baselines that do not exist yet."""
    api_key = cfg.api_key()
    failures = 0
    with Store(cfg.database) as store:
        for origin, kind in cfg.targets():
            for ff in cfg.form_factors:
                try:
                    periods = fetch_history(origin, ff, api_key, cfg.period_count, kind=kind)
                except CruxNotFoundError as exc:
                    _log(t("cli.warning", msg=exc))
                    continue
                except CruxError as exc:
                    _log(t("cli.error", msg=exc))
                    failures += 1
                    continue
                new = store.upsert_periods(periods)
                dates = {p.last_date for p in periods}
                _log(t("cli.fetched", target=origin, ff=ff, periods=len(dates), n=new))
                if store.get_baseline(origin, ff) is None:
                    b = store.freeze_baseline(origin, ff)
                    if b:
                        _log(
                            t(
                                "cli.frozen",
                                count=b.period_count,
                                start=b.start_date,
                                end=b.end_date,
                            )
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
        key = {True: "pass", False: "fail", None: "none"}[a.cwv_pass_current]
        cwv = t(f"cli.cwv.{key}")
        print(f"\n{a.origin} [{a.form_factor}] — {t('cli.summary', status=cwv)}")
        items = a.insights + (extra.get(a.origin, []) if a.form_factor == "PHONE" else [])
        for i in items:
            print(f"  [{severity_label(i.severity):>8}] {i.title}")


def cmd_report(cfg: Config, out: Path | None) -> int:
    """Generates the HTML report and the insights JSON from the local database."""
    with Store(cfg.database) as store:
        available = set(store.list_series())
        series = [
            (o, ff) for o, _ in cfg.targets() for ff in cfg.form_factors if (o, ff) in available
        ]
        if not series:
            _log(t("cli.no_data"))
            return 1
        analyses, extra = _analyze_all(store, series, cfg.analysis, cfg.events)
    name = f"crux-{datetime.now():%Y-%m-%d}"
    path = _write_report(analyses, extra, out or cfg.output_dir, name)
    (path.parent / "latest.html").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    _print_summary(analyses, extra)
    print("\n" + t("cli.report", path=path))
    print(t("cli.home", path=path.parent / "index.html"))
    return 0


def cmd_compare(
    cfg: Config,
    event_label: str | None,
    before: date | None,
    after: date | None,
    out: Path | None,
) -> int:
    """Generates the Before × After page (reports/before-after.html)."""
    event: Event | None = None
    span = None
    title = None
    if event_label:
        event = next((e for e in cfg.events if e.label == event_label), None)
        if event is None:
            _log(t("cli.event_missing", label=event_label))
            return 1
    elif before is None and cfg.compare is not None:
        span = (cfg.compare.start, cfg.compare.end)
        title = cfg.compare.label
    elif before is None and cfg.events:
        event = cfg.events[-1]
    if event is None and span is None and before is None:
        _log(t("cli.need_event"))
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
        _log(t("cli.compare_failed", msg=exc))
        return 1

    out_dir = out or cfg.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "before-after.html"
    path.write_text(render_compare(scenario), encoding="utf-8")
    (out_dir / "before-after.json").write_text(
        json.dumps(compare_payload(scenario), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_index(out_dir)
    bw, aw = scenario.before_window, scenario.after_window
    print(f"\n{t('cmp.title')} — {scenario.label}")
    print(t("cli.cmp.before", start=bw[0], end=bw[1]) if bw else t("cli.cmp.before_none"))
    if aw:
        print(t("cli.cmp.after", start=aw[0], end=aw[1]))
    else:
        print(t("cli.cmp.after_waiting", end=scenario.expected_after_end))
    print(t("cli.page", path=path))
    return 0


def cmd_baseline(cfg: Config, action: str, origin: str | None, ff: str | None) -> int:
    """Shows or re-freezes baselines."""
    with Store(cfg.database) as store:
        targets = [
            (o, f)
            for o, f in store.list_series()
            if (origin is None or o == origin.rstrip("/")) and (ff is None or f == ff.upper())
        ]
        if not targets:
            _log(t("cli.no_series"))
            return 1
        for o, f in targets:
            b: Baseline | None
            b = store.freeze_baseline(o, f) if action == "freeze" else store.get_baseline(o, f)
            state = t("cli.baseline.frozen" if action == "freeze" else "cli.baseline.current")
            if b:
                print(
                    t(
                        "cli.baseline.line",
                        target=o,
                        ff=f,
                        state=state,
                        count=b.period_count,
                        start=b.start_date,
                        end=b.end_date,
                    )
                )
            else:
                print(t("cli.baseline.none", target=o, ff=f))
    return 0


def cmd_demo(out_dir: Path) -> int:
    """Generates a sample report with synthetic data."""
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
    print("\n" + t("cli.demo", path=path))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Builds the argument parser."""
    parser = argparse.ArgumentParser(prog="crux-analytics", description=t("cli.description"))
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "-c", "--config", type=Path, default=Path("config.toml"), help=t("cli.help.config")
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("fetch", help=t("cli.help.fetch"))
    rep = sub.add_parser("report", help=t("cli.help.report"))
    rep.add_argument("-o", "--out", type=Path, help=t("cli.help.out"))
    run = sub.add_parser("run", help=t("cli.help.run"))
    run.add_argument("-o", "--out", type=Path, help=t("cli.help.out"))

    base = sub.add_parser("baseline", help=t("cli.help.baseline"))
    base.add_argument("action", choices=["show", "freeze"])
    base.add_argument("--origin")
    base.add_argument("--form-factor")
    cmp_ = sub.add_parser("compare", help=t("cli.help.compare"))
    cmp_.add_argument("--event", help=t("cli.help.event"))
    cmp_.add_argument("--before", type=date.fromisoformat, help=t("cli.help.before"))
    cmp_.add_argument("--after", type=date.fromisoformat, help=t("cli.help.after"))
    cmp_.add_argument("-o", "--out", type=Path, help=t("cli.help.out"))
    demo = sub.add_parser("demo", help=t("cli.help.demo"))
    demo.add_argument("-o", "--out", type=Path, default=Path("reports"))
    return parser



def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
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
        _log(t("cli.config_error", msg=exc))
        return 2
