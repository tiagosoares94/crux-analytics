"""Geração do relatório HTML autocontido (sem dependências externas)."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from datetime import date, datetime
from html import escape
from typing import Any

from crux_analytics.analysis import Insight, MetricSummary, SeriesAnalysis
from crux_analytics.metrics import METRICS, STATUS_LABELS, MetricDef
from crux_analytics.index_page import NAV_CSS, THEME_HEAD, render_nav
from crux_analytics.models import Event

PRINT_BUTTON = '<button type="button" class="print-btn" data-print>Exportar PDF</button>'
PRINT_JS = (
    "document.querySelectorAll('[data-print]').forEach(function(b){"
    "b.addEventListener('click',function(){window.print();});});"
)

MONTHS = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
SEVERITY_LABELS = {
    "critical": "Crítico",
    "serious": "Alto",
    "warning": "Atenção",
    "good": "Positivo",
    "info": "Info",
}
FORM_FACTOR_LABELS = {"PHONE": "Celular", "DESKTOP": "Desktop", "TABLET": "Tablet", "ALL": "Todos"}
MODE_LABELS = {
    "monitoring": "Monitoramento",
    "initial": "Inicial (sem períodos novos ainda)",
    "empty": "Sem dados",
}

W, H = 600, 220
PAD_L, PAD_R, PAD_T, PAD_B = 56, 14, 14, 26


def _d(value: date) -> str:
    return f"{value.day:02d}/{value.month:02d}/{value.year}"


def _month(value: date) -> str:
    return f"{MONTHS[value.month - 1]}/{value.year % 100:02d}"


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.0f}%"


def _nice_step(raw: float) -> float:
    exp = math.floor(math.log10(raw)) if raw > 0 else 0
    base = 10**exp
    for mult in (1, 2, 2.5, 5, 10):
        if raw <= mult * base:
            return mult * base
    return 10 * base  # pragma: no cover


def _tick_label(metric: MetricDef, value: float, top: float) -> str:
    if metric.unit == "ms" and top >= 2000:
        text = f"{value / 1000:.1f}".rstrip("0").rstrip(".")
        return f"{text.replace('.', ',')} s"
    if metric.unit == "ms":
        return f"{value:.0f} ms"
    return f"{value:.2f}".replace(".", ",")


def _chart(
    s: MetricSummary, baseline_end: date | None, chart_id: str, events: Iterable[Event] = ()
) -> str:
    m = s.metric
    series = s.series
    values = [p.p75 for p in series if p.p75 is not None]
    if len(values) < 2:
        return '<p class="empty">Dados insuficientes para o gráfico.</p>'

    d0, d1 = series[0].last_date, series[-1].last_date
    span = max((d1 - d0).days, 1)
    top_raw = max(max(values), m.good) * 1.15
    step = _nice_step(top_raw / 4)
    top = step * math.ceil(top_raw / step)

    def x(d: date) -> float:
        return PAD_L + (d - d0).days / span * (W - PAD_L - PAD_R)

    def y(v: float) -> float:
        return PAD_T + (1 - v / top) * (H - PAD_T - PAD_B)

    parts: list[str] = []
    # Região dos períodos após a baseline.
    if baseline_end and d1 > baseline_end:
        bx = x(baseline_end)
        parts.append(
            f'<rect class="new-region" x="{bx:.1f}" y="{PAD_T}" '
            f'width="{W - PAD_R - bx:.1f}" height="{H - PAD_T - PAD_B}"/>'
            f'<text class="region-label" x="{W - PAD_R - 4}" y="{H - PAD_B - 6}" '
            'text-anchor="end">novos</text>'
        )
    # Grade e rótulos do eixo Y.
    tick = 0.0
    while tick <= top + 1e-9:
        ty = y(tick)
        parts.append(
            f'<line class="{"axis" if tick == 0 else "grid"}" x1="{PAD_L}" x2="{W - PAD_R}" '
            f'y1="{ty:.1f}" y2="{ty:.1f}"/>'
            f'<text class="tick" x="{PAD_L - 8}" y="{ty + 4:.1f}" text-anchor="end">'
            f"{_tick_label(m, tick, top)}</text>"
        )
        tick += step
    # Rótulos do eixo X (até 6 meses).
    labels = [p.last_date for p in series]
    every = max(1, math.ceil(len(labels) / 6))
    for d in labels[::every]:
        parts.append(
            f'<text class="tick" x="{x(d):.1f}" y="{H - 6}" text-anchor="middle">{_month(d)}</text>'
        )
    # Limites de Core Web Vitals.
    for value, cls, text in ((m.good, "thr-good", "bom"), (m.poor, "thr-poor", "ruim")):
        if value <= top:
            ty = y(value)
            op = "≤" if cls == "thr-good" else ">"
            parts.append(
                f'<line class="{cls}" x1="{PAD_L}" x2="{W - PAD_R}" y1="{ty:.1f}" y2="{ty:.1f}"/>'
                f'<text class="thr-label" x="{PAD_L + 4}" y="{ty - 5:.1f}">'
                f"{text} {op} {m.format(value)}</text>"
            )
    # Mediana da referência.
    if s.ref_median is not None and s.reference:
        rx1, rx2 = x(s.reference[0].last_date), x(s.reference[-1].last_date)
        ry = y(s.ref_median)
        parts.append(
            f'<line class="median" x1="{rx1:.1f}" x2="{rx2:.1f}" y1="{ry:.1f}" y2="{ry:.1f}"/>'
            f'<text class="median-label" x="{rx2 - 4:.1f}" y="{ry + 14:.1f}" text-anchor="end">'
            f"mediana base {m.format(s.ref_median)}</text>"
        )
    # Eventos conhecidos (numerados; a legenda fica abaixo dos gráficos).
    for n, ev in enumerate(events, 1):
        if d0 <= ev.date <= d1:
            ex = x(ev.date)
            parts.append(
                f'<line class="event" x1="{ex:.1f}" x2="{ex:.1f}" y1="{PAD_T}" '
                f'y2="{H - PAD_B}"/><text class="event-label" x="{ex + 3:.1f}" '
                f'y="{PAD_T + 10}">{n}</text>'
            )
    # Linha da série (quebra onde falta dado).
    segments: list[list[str]] = [[]]
    for p in series:
        if p.p75 is None:
            segments.append([])
        else:
            segments[-1].append(f"{x(p.last_date):.1f},{y(p.p75):.1f}")
    for seg in segments:
        if len(seg) > 1:
            parts.append(f'<polyline class="line" points="{" ".join(seg)}"/>')
        elif len(seg) == 1:
            cx, cy = seg[0].split(",")
            parts.append(f'<circle class="dot" cx="{cx}" cy="{cy}" r="3"/>')
    last = next((p for p in reversed(series) if p.p75 is not None), None)
    if last is not None:
        parts.append(
            f'<circle class="end-dot" cx="{x(last.last_date):.1f}" '
            f'cy="{y(last.p75):.1f}" r="4"/>'  # type: ignore[arg-type]
        )

    points = [
        {
            "x": round(x(p.last_date), 1),
            "y": None if p.p75 is None else round(y(p.p75), 1),
            "period": f"{_d(p.first_date)} – {_d(p.last_date)}",
            "value": m.format(p.p75),
            "good": _pct(p.good),
            "ni": _pct(p.ni),
            "poor": _pct(p.poor),
            "new": bool(baseline_end and p.last_date > baseline_end),
        }
        for p in series
    ]
    title = f"{m.label}: p75 por período de 28 dias"
    return (
        f'<div class="chart" data-points="{escape(json.dumps(points))}">'
        f'<svg viewBox="0 0 {W} {H}" role="img" aria-labelledby="{chart_id}-t">'
        f'<title id="{chart_id}-t">{escape(title)}</title>'
        + "".join(parts)
        + f'<line class="crosshair" x1="0" x2="0" y1="{PAD_T}" y2="{H - PAD_B}" visibility="hidden"/>'
        '<circle class="hover-dot" r="5" visibility="hidden"/>'
        f'<rect class="hit" x="{PAD_L}" y="0" width="{W - PAD_L - PAD_R}" height="{H}"/>'
        '</svg><div class="tooltip" hidden></div></div>'
    )


def _status_chip(status: str | None) -> str:
    if status is None:
        return '<span class="chip"><i class="dot-none"></i>Sem dados</span>'
    return f'<span class="chip"><i class="dot-{status}"></i>{STATUS_LABELS[status]}</span>'


def _distribution(good: float | None, ni: float | None, poor: float | None) -> str:
    if good is None or ni is None or poor is None:
        return ""
    segs = "".join(
        f'<span class="seg seg-{cls}" style="flex-grow:{max(v, 0.0001):.4f}"></span>'
        for cls, v in (("good", good), ("ni", ni), ("poor", poor))
    )
    label = f"Bom {_pct(good)}, precisa melhorar {_pct(ni)}, ruim {_pct(poor)}"
    return f'<div class="dist" role="img" aria-label="{label}" title="{label}">{segs}</div>'


def _tile(s: MetricSummary) -> str:
    m = s.metric
    cur = s.current
    delta = ""
    if s.delta_pct is not None:
        worse = s.delta_pct > 0
        arrow = "▲" if worse else "▼" if s.delta_pct < 0 else "●"
        cls = "worse" if worse else "better" if s.delta_pct < 0 else ""
        delta = (
            f'<div class="delta {cls}">{arrow} {s.delta_pct:+.0f}%'.replace(".", ",")
            + f' <span>vs. mediana base {m.format(s.ref_median)}</span></div>'
        )
    good_line = ""
    if cur is not None and cur.good is not None:
        good_line = f'<div class="sub">{_pct(cur.good)} boas · base {_pct(s.good_share_ref)}</div>'
    core = '<span class="core">CWV</span>' if m.core else ""
    return (
        f'<div class="tile"><div class="tile-head"><span class="tile-label">{m.label}{core}</span>'
        f"{_status_chip(s.status_current)}</div>"
        f'<div class="tile-value">{m.format(cur.p75 if cur else None)}</div>'
        f"{delta}{_distribution(cur.good, cur.ni, cur.poor) if cur else ''}{good_line}</div>"
    )


def _insights(items: Iterable[Insight]) -> str:
    rows = "".join(
        f'<li class="insight"><span class="sev"><i class="sev-{i.severity}"></i>'
        f"{SEVERITY_LABELS[i.severity]}</span><div><strong>{escape(i.title)}</strong>"
        f"<p>{escape(i.detail)}</p></div></li>"
        for i in items
    )
    return f'<ul class="insights">{rows}</ul>'


def _table(a: SeriesAnalysis) -> str:
    dates = sorted({p.last_date for s in a.summaries.values() for p in s.series}, reverse=True)
    cols = [m for m in METRICS if m.key in a.summaries]
    lookup = {(p.metric, p.last_date): p for s in a.summaries.values() for p in s.series}
    end = a.baseline.end_date if a.baseline else None
    head = "".join(f"<th>{m.label} p75</th><th>{m.label} % bom</th>" for m in cols)
    body = []
    for d in dates:
        cells = []
        for m in cols:
            p = lookup.get((m.key, d))
            cells.append(
                f"<td>{m.format(p.p75 if p else None)}</td><td>{_pct(p.good if p else None)}</td>"
            )
        tag = "novo" if end and d > end else "base"
        body.append(f"<tr><td>{_d(d)}</td><td>{tag}</td>{''.join(cells)}</tr>")
    return (
        '<details class="data"><summary>Tabela de dados</summary><div class="table-wrap">'
        f"<table><thead><tr><th>Fim do período</th><th>Grupo</th>{head}</tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table></div></details>"
    )


def _events(a: SeriesAnalysis) -> str:
    if not a.events:
        return ""
    last = max((p.last_date for s in a.summaries.values() for p in s.series), default=None)
    items = "".join(
        f"<li><b>{n}</b> {_d(ev.date)} — {escape(ev.label)}"
        f"{' <span>(depois do último período)</span>' if last and ev.date > last else ''}</li>"
        for n, ev in enumerate(a.events, 1)
    )
    return f'<ol class="events">{items}</ol>'


def _panel(a: SeriesAnalysis, extra: list[Insight], panel_id: str, hidden: bool) -> str:
    if a.mode == "empty":
        return f'<div class="panel" id="{panel_id}" {"hidden" if hidden else ""}><p class="empty">Sem dados.</p></div>'
    end = a.baseline.end_date if a.baseline else None
    cur = a.current_window
    ref = a.reference_window
    ctx = [f"<b>Modo:</b> {MODE_LABELS[a.mode]}"]
    if cur:
        ctx.append(f"<b>Período atual:</b> {_d(cur[0])} – {_d(cur[1])}")
    if ref:
        ctx.append(f"<b>Referência:</b> {_d(ref[0])} – {_d(ref[1])}")
    if a.baseline:
        ctx.append(
            f"<b>Baseline:</b> {a.baseline.period_count} períodos até {_d(a.baseline.end_date)} "
            f"· {a.new_period_count} novo(s)"
        )
    cwv = {True: ("good", "Aprovado"), False: ("poor", "Reprovado"), None: ("none", "Sem dados")}[
        a.cwv_pass_current
    ]
    tiles = "".join(_tile(s) for s in a.summaries.values())
    charts = "".join(
        f'<figure class="card"><figcaption><strong>{s.metric.label}</strong> '
        f"<span>p75 por período de 28 dias</span></figcaption>"
        f"{_chart(s, end, f'{panel_id}-{s.metric.key}', a.events)}</figure>"
        for s in a.summaries.values()
    )
    return (
        f'<div class="panel" id="{panel_id}" role="tabpanel" {"hidden" if hidden else ""}>'
        f'<h3 class="print-only">{FORM_FACTOR_LABELS.get(a.form_factor, a.form_factor)}</h3>'
        f'<p class="context">{" · ".join(ctx)}</p>'
        f'<div class="cwv"><span class="chip big"><i class="dot-{cwv[0]}"></i>'
        f"Core Web Vitals: {cwv[1]}</span></div>"
        f"<h3>Insights</h3>{_insights([*a.insights, *extra])}"
        f'<h3>Período atual</h3><div class="tiles">{tiles}</div>'
        '<div class="legend"><span><i class="seg-good"></i>Bom</span>'
        '<span><i class="seg-ni"></i>Precisa melhorar</span><span><i class="seg-poor"></i>Ruim</span></div>'
        f'<h3>Histórico</h3><div class="charts">{charts}</div>{_events(a)}{_table(a)}</div>'
    )


def render_report(
    analyses: list[SeriesAnalysis],
    extra_insights: dict[str, list[Insight]] | None = None,
    generated_at: datetime | None = None,
    title: str = "CrUX Analytics",
) -> str:
    """Monta o HTML completo do relatório.

    Args:
        analyses: Resultado de :func:`analyze_series` para cada origin × form factor.
        extra_insights: Insights por origin que cruzam form factors.
        generated_at: Momento da geração (padrão: agora).
        title: Título da página.
    """
    extra_insights = extra_insights or {}
    generated_at = generated_at or datetime.now()
    by_origin: dict[str, list[SeriesAnalysis]] = {}
    for a in analyses:
        by_origin.setdefault(a.origin, []).append(a)

    order = {"PHONE": 0, "DESKTOP": 1, "TABLET": 2, "ALL": 3}
    overview_rows = []
    sections = []
    for oi, (origin, items) in enumerate(by_origin.items()):
        items.sort(key=lambda a: order.get(a.form_factor, 9))
        tabs, panels = [], []
        for fi, a in enumerate(items):
            pid = f"o{oi}-{a.form_factor.lower()}"
            ff = FORM_FACTOR_LABELS.get(a.form_factor, a.form_factor)
            tabs.append(
                f'<button role="tab" data-panel="{pid}" aria-selected="{str(fi == 0).lower()}">'
                f"{ff}</button>"
            )
            extra = extra_insights.get(origin, []) if a.form_factor == "PHONE" else []
            panels.append(_panel(a, extra, pid, hidden=fi != 0))
            counts = {k: sum(1 for i in a.insights if i.severity == k) for k in SEVERITY_LABELS}
            alerts = " ".join(
                f'<span class="sev"><i class="sev-{k}"></i>{counts[k]} '
                f"{SEVERITY_LABELS[k].lower()}</span>"
                for k in ("critical", "serious", "warning", "good")
                if counts[k]
            )
            cwv = {True: "good", False: "poor", None: "none"}[a.cwv_pass_current]
            cwv_txt = {True: "Aprovado", False: "Reprovado", None: "Sem dados"}[a.cwv_pass_current]
            overview_rows.append(
                f'<tr><td><a href="#o{oi}">{escape(origin)}</a></td><td>{ff}</td>'
                f'<td><span class="chip"><i class="dot-{cwv}"></i>{cwv_txt}</span></td>'
                f"<td>{alerts or '—'}</td><td>{MODE_LABELS[a.mode]}</td></tr>"
            )
        sections.append(
            f'<section class="origin" id="o{oi}"><h2>{escape(origin)}</h2>'
            f'<div class="tabs" role="tablist">{"".join(tabs)}</div>{"".join(panels)}</section>'
        )

    return (
        f"<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title>{THEME_HEAD}<style>{CSS}{NAV_CSS}</style></head>"
        f"<body>{render_nav('report')}<main>"
        f'<header><div class="page-head"><h1>{escape(title)}</h1>{PRINT_BUTTON}</div>'
        f"<p class=\"muted\">Gerado em "
        f"{generated_at.strftime('%d/%m/%Y %H:%M')} · Fonte: CrUX History API (janelas móveis "
        "de 28 dias, atualizadas semanalmente)</p></header>"
        '<section class="overview"><h2>Visão geral</h2><div class="table-wrap"><table>'
        "<thead><tr><th>Origin</th><th>Dispositivo</th><th>Core Web Vitals</th><th>Alertas</th>"
        f"<th>Modo</th></tr></thead><tbody>{''.join(overview_rows)}</tbody></table></div></section>"
        f"{''.join(sections)}</main><script>{JS}{PRINT_JS}</script></body></html>"
    )


def insights_payload(
    analyses: list[SeriesAnalysis], extra_insights: dict[str, list[Insight]] | None = None
) -> list[dict[str, Any]]:
    """Resumo em JSON dos insights, para automações (alertas, Slack, etc.)."""
    extra_insights = extra_insights or {}
    out = []
    for a in analyses:
        extra = extra_insights.get(a.origin, []) if a.form_factor == "PHONE" else []
        out.append(
            {
                "origin": a.origin,
                "form_factor": a.form_factor,
                "mode": a.mode,
                "current_window": [d.isoformat() for d in a.current_window or ()],
                "reference_window": [d.isoformat() for d in a.reference_window or ()],
                "cwv_pass": a.cwv_pass_current,
                "metrics": {
                    k: {
                        "p75": s.current.p75 if s.current else None,
                        "baseline_median": s.ref_median,
                        "delta_pct": s.delta_pct,
                        "z_score": s.z_score,
                        "status": s.status_current,
                        "trend_per_week": s.trend_per_week,
                    }
                    for k, s in a.summaries.items()
                },
                "insights": [
                    {"severity": i.severity, "metric": i.metric, "title": i.title, "detail": i.detail}
                    for i in [*a.insights, *extra]
                ],
            }
        )
    return out


CSS = """
:root{color-scheme:light;
--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink-2:#52514e;--muted:#6b6964;--link:#1f63b8;
--grid:#e1e0d9;--axis:#c3c2b7;--border:rgba(11,11,11,.10);--series:#2a78d6;
--new-wash:rgba(42,120,214,.07);--better:#006300;--worse:#d03b3b;
--good:#0ca30c;--warning:#fab219;--serious:#ec835a;--critical:#d03b3b;--info:#898781;
/* Barra de rolagem: magenta forte sobre o azul mais escuro da escala do site (3,3:1). */
--scroll-thumb:#ff4fa3;--scroll-track:#104281;
/* Título do menu: o rosa da rolagem; no claro, o mesmo tom mais escuro (4,9:1). */
--nav-title:#d60066}
html{scrollbar-color:var(--scroll-thumb) var(--scroll-track)}
::-webkit-scrollbar{width:12px;height:12px}
::-webkit-scrollbar-track{background:var(--scroll-track)}
::-webkit-scrollbar-thumb{background:var(--scroll-thumb);border-radius:6px;border:2px solid var(--scroll-track)}
@media (forced-colors:active){html{scrollbar-color:auto}}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;
--muted:#898781;--link:#3987e5;--page:#0d0d0d;--surface:#1a1a19;--ink:#fff;--ink-2:#c3c2b7;--grid:#2c2c2a;--axis:#383835;
--border:rgba(255,255,255,.10);--series:#3987e5;--new-wash:rgba(57,135,229,.10);--better:#0ca30c;--worse:#e66767;--nav-title:#ff4fa3}}
:root[data-theme="dark"]{color-scheme:dark;
--muted:#898781;--link:#3987e5;--page:#0d0d0d;--surface:#1a1a19;--ink:#fff;--ink-2:#c3c2b7;--grid:#2c2c2a;--axis:#383835;
--border:rgba(255,255,255,.10);--series:#3987e5;--new-wash:rgba(57,135,229,.10);--better:#0ca30c;--worse:#e66767;--nav-title:#ff4fa3}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:32px 0 12px;word-break:break-all}
h3{font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:var(--ink-2);margin:24px 0 8px}
.muted,.context{color:var(--ink-2);margin:0}.context{font-size:13px}
a{color:var(--link)}
.table-wrap{overflow-x:auto;background:var(--surface);border:1px solid var(--border);border-radius:8px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--grid);white-space:nowrap}
th{font-weight:600;color:var(--ink-2);font-size:12px}tbody tr:last-child td{border-bottom:0}
.chip,.sev{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--ink);white-space:nowrap}
.chip.big{font-size:14px;font-weight:600}
.chip i,.sev i,.legend i{display:inline-block;width:8px;height:8px;border-radius:50%}
.sev{margin-right:8px}
.dot-good,.sev-good,.seg-good{background:var(--good)}.dot-ni,.seg-ni{background:var(--warning)}
.dot-poor,.seg-poor,.sev-critical{background:var(--critical)}.sev-serious{background:var(--serious)}
.sev-warning{background:var(--warning)}.sev-info,.dot-none{background:var(--info)}
.tabs{display:flex;gap:4px;flex-wrap:wrap;margin-bottom:12px}
.tabs button{font:inherit;padding:6px 14px;border-radius:999px;border:1px solid var(--border);background:var(--surface);color:var(--ink-2);cursor:pointer}
.tabs button[aria-selected="true"]{background:var(--ink);color:var(--surface);border-color:var(--ink)}
.cwv{margin:12px 0}
.insights{list-style:none;padding:0;margin:0;display:grid;gap:6px}
.insight{display:grid;grid-template-columns:92px 1fr;gap:8px;padding:10px 12px;background:var(--surface);border:1px solid var(--border);border-radius:8px}
.insight p{margin:2px 0 0;color:var(--ink-2)}.insight .sev{align-self:start;margin-top:2px}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:8px}
.tile{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:12px}
.tile-head{display:flex;justify-content:space-between;align-items:center;gap:8px}
.tile-label{font-weight:600}.core{font-size:10px;color:var(--muted);margin-left:6px;font-weight:500}
.tile-value{font-size:28px;font-weight:600;margin:4px 0}
.delta{font-size:12px;color:var(--ink-2)}.delta span{color:var(--muted)}
.delta.worse{color:var(--worse)}.delta.better{color:var(--better)}
.dist{display:flex;gap:2px;height:8px;margin:10px 0 6px;background:var(--surface)}
.seg{display:block;min-width:2px}.seg:first-child{border-radius:4px 0 0 4px}.seg:last-child{border-radius:0 4px 4px 0}
.sub{font-size:12px;color:var(--muted)}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:12px;color:var(--ink-2);margin-top:8px}
.legend span{display:inline-flex;align-items:center;gap:6px}.legend i{border-radius:2px;width:12px}
.charts{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,460px),1fr));gap:8px}
.card{margin:0;background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:12px}
figcaption span{color:var(--muted);font-size:12px;margin-left:4px}
.chart{position:relative}.chart svg{width:100%;height:auto;display:block;overflow:visible}
.chart text{font:11px system-ui,-apple-system,"Segoe UI",sans-serif}
.tick{fill:var(--muted);font-variant-numeric:tabular-nums}
.grid{stroke:var(--grid);stroke-width:1}.axis{stroke:var(--axis);stroke-width:1}
.thr-good{stroke:var(--good);stroke-width:1;opacity:.7}.thr-poor{stroke:var(--critical);stroke-width:1;opacity:.7}
.thr-label,.region-label,.median-label{fill:var(--ink-2)}
.median{stroke:var(--ink-2);stroke-width:1}
.new-region{fill:var(--new-wash)}
.event{stroke:var(--ink-2);stroke-width:1;opacity:.6}.event-label{fill:var(--ink-2);font-weight:600}
.events{list-style:none;padding:0;margin:12px 0 0;display:flex;flex-wrap:wrap;gap:6px 20px;font-size:12px;color:var(--ink-2)}
.events b{display:inline-block;min-width:16px;text-align:center;border:1px solid var(--axis);border-radius:4px;margin-right:4px}
.events span{color:var(--muted)}
.line{fill:none;stroke:var(--series);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.dot,.end-dot,.hover-dot{fill:var(--series);stroke:var(--surface);stroke-width:2}
.crosshair{stroke:var(--axis);stroke-width:1}
.hit{fill:transparent;cursor:crosshair}
.tooltip{position:absolute;top:0;pointer-events:none;background:var(--surface);border:1px solid var(--border);border-radius:6px;padding:8px 10px;font-size:12px;box-shadow:0 4px 12px rgba(0,0,0,.12);white-space:nowrap;z-index:2}
.tooltip b{font-size:14px}.tooltip .muted{font-size:11px}
.empty{color:var(--muted)}
details.data{margin-top:12px}details.data summary{cursor:pointer;color:var(--ink-2);margin-bottom:8px}
.page-head{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.print-btn{font:inherit;font-size:13px;padding:6px 14px;border-radius:999px;border:1px solid var(--border);background:var(--surface);color:var(--ink);cursor:pointer}
.print-btn:hover{border-color:var(--link)}
.print-only{display:none}
@media print{
@page{size:A4;margin:12mm}
/* Especificidade (0,2,1) vence os blocos do tema escuro: o PDF sai sempre claro. */
html:root:not([data-print]){color-scheme:light;--page:#fff;--surface:#fff;--ink:#0b0b0b;--ink-2:#52514e;--muted:#6b6964;--link:#1f63b8;
--grid:#e1e0d9;--axis:#c3c2b7;--border:rgba(11,11,11,.18);--series:#2a78d6;--new-wash:rgba(42,120,214,.07);--better:#006300;--worse:#d03b3b}
*{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{background:#fff;font-size:12px}main{max-width:none;padding:0}
.topnav,.tabs,.print-btn,.tooltip,.crosshair,.hover-dot,details.data{display:none!important}
.panel[hidden]{display:block!important}
.print-only{display:block;font-size:15px;text-transform:none;letter-spacing:0;color:var(--ink);margin:20px 0 4px;border-bottom:1px solid var(--border);padding-bottom:4px}
.origin{break-before:page}.origin .panel+.panel{break-before:page}
.card,.tile,.insight,.windows,.notice,tr,.tiles.summary{break-inside:avoid}
h2,h3{break-after:avoid}
.charts{grid-template-columns:1fr 1fr}.chart text{font-size:13px}
.table-wrap{overflow:visible}table{font-size:11px}th,td{padding:5px 8px;white-space:normal}
a{color:var(--ink);text-decoration:none}
}
@media (max-width:520px){.insight{grid-template-columns:1fr}.tile-value{font-size:24px}
.chart text{font-size:17px}}
"""

JS = """
document.querySelectorAll('.tabs').forEach(function(bar){
  bar.addEventListener('click',function(e){
    var btn=e.target.closest('button');if(!btn)return;
    bar.querySelectorAll('button').forEach(function(b){
      var on=b===btn;b.setAttribute('aria-selected',on);
      document.getElementById(b.dataset.panel).hidden=!on;});
  });
});
document.querySelectorAll('.chart').forEach(function(chart){
  var pts=JSON.parse(chart.dataset.points),svg=chart.querySelector('svg');
  var hit=svg.querySelector('.hit'),cross=svg.querySelector('.crosshair'),
      dot=svg.querySelector('.hover-dot'),tip=chart.querySelector('.tooltip');
  var vb=svg.viewBox.baseVal;
  function hide(){cross.setAttribute('visibility','hidden');dot.setAttribute('visibility','hidden');tip.hidden=true;}
  hit.addEventListener('pointermove',function(e){
    var r=svg.getBoundingClientRect(),sx=(e.clientX-r.left)*vb.width/r.width,best=pts[0];
    pts.forEach(function(p){if(Math.abs(p.x-sx)<Math.abs(best.x-sx))best=p;});
    cross.setAttribute('x1',best.x);cross.setAttribute('x2',best.x);cross.setAttribute('visibility','visible');
    if(best.y===null){dot.setAttribute('visibility','hidden');}
    else{dot.setAttribute('cx',best.x);dot.setAttribute('cy',best.y);dot.setAttribute('visibility','visible');}
    tip.innerHTML='<div class="muted">'+best.period+(best.new?' · novo':'')+'</div><b>'+best.value+
      '</b> p75<div class="muted">Bom '+best.good+' · Médio '+best.ni+' · Ruim '+best.poor+'</div>';
    tip.hidden=false;
    var px=best.x/vb.width*r.width,w=tip.offsetWidth;
    tip.style.left=Math.max(0,Math.min(r.width-w,px+12>r.width-w?px-w-12:px+12))+'px';
    tip.style.top='8px';
  });
  hit.addEventListener('pointerleave',hide);
});
"""
