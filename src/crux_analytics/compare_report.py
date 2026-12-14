"""Página HTML "Antes × Depois" (para apresentar resultados)."""

from __future__ import annotations

from datetime import date, datetime
from html import escape
from typing import Any

from crux_analytics.compare import MetricChange, Scenario, TargetComparison
from crux_analytics.index_page import NAV_CSS, THEME_HEAD, render_nav
from crux_analytics.metrics import METRICS, STATUS_LABELS
from crux_analytics.report import CSS, FORM_FACTOR_LABELS, PRINT_BUTTON, PRINT_JS, _d, _pct

ARROWS = {"better": "▼", "worse": "▲", "stable": "≈"}
DIRECTION_LABELS = {"better": "melhorou", "worse": "piorou", "stable": "estável"}
FF_ORDER = {"PHONE": 0, "DESKTOP": 1, "TABLET": 2, "ALL": 3}


def _value(c: MetricChange, side: str, expected_end: date | None) -> str:
    p = c.before if side == "before" else c.after
    if p is None:
        return '<td class="val muted">—</td>'
    status = c.status_before if side == "before" else c.status_after
    note = ""
    if expected_end and p.last_date != expected_end:
        note = f'<sup title="Janela até {_d(p.last_date)} (sem dados na janela principal)">*</sup>'
    good = f'<span class="good-share">{_pct(p.good)} boas</span>' if p.good is not None else ""
    return (
        f'<td class="val"><span class="num">{c.metric.format(p.p75)}{note}</span>'
        f'<span class="chip"><i class="dot-{status}"></i>{STATUS_LABELS[status]}</span>'
        f"{good}</td>"
    )


def _delta(c: MetricChange) -> str:
    direction = c.direction
    if direction is None:
        return '<td class="delta muted">—</td>'
    if c.metric.unit:
        amount = f"{c.pct:+.0f}%".replace("-", "−")
    else:
        amount = c.metric.format_delta(c.delta or 0)
    return (
        f'<td class="delta {direction}"><b>{ARROWS[direction]} {amount}</b>'
        f"<span>{DIRECTION_LABELS[direction]}</span></td>"
    )


def _cwv_cell(value: bool | None) -> str:
    cls, text = {True: ("good", "Aprovado"), False: ("poor", "Reprovado"), None: ("none", "—")}[
        value
    ]
    return f'<td class="val"><span class="chip"><i class="dot-{cls}"></i>{text}</span></td>'


def _target_section(target: str, items: list[TargetComparison], s: Scenario) -> str:
    items = sorted(items, key=lambda t: FF_ORDER.get(t.form_factor, 9))
    head = "".join(
        f'<th colspan="3" class="group">{FORM_FACTOR_LABELS.get(t.form_factor, t.form_factor)}</th>'
        for t in items
    )
    sub = "<th>Antes</th><th>Depois</th><th>Variação</th>" * len(items)
    cwv_row = "".join(
        f"{_cwv_cell(t.cwv('before'))}{_cwv_cell(t.cwv('after'))}"
        f'<td class="delta {_cwv_dir(t)}">{_cwv_text(t)}</td>'
        for t in items
    )
    rows = [f'<tr class="cwv-row"><th scope="row">Core Web Vitals</th>{cwv_row}</tr>']
    for metric in METRICS:
        cells = []
        for t in items:
            c = t.changes.get(metric.key)
            if c is None:
                cells.append('<td class="muted">—</td>' * 3)
                continue
            cells.append(
                _value(c, "before", s.before_end) + _value(c, "after", s.after_end) + _delta(c)
            )
        tag = ' <span class="core">CWV</span>' if metric.core else ""
        rows.append(f'<tr><th scope="row">{metric.label}{tag}</th>{"".join(cells)}</tr>')
    return (
        f"<section><h2>{escape(target)}</h2><div class=\"table-wrap\"><table class=\"cmp\">"
        f"<thead><tr><th rowspan=\"2\">Métrica (p75)</th>{head}</tr><tr>{sub}</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div></section>"
    )


def _cwv_dir(t: TargetComparison) -> str:
    b, a = t.cwv("before"), t.cwv("after")
    if b is None or a is None or a == b:
        return "stable" if a is not None and b is not None else "muted"
    return "better" if a else "worse"


def _cwv_text(t: TargetComparison) -> str:
    b, a = t.cwv("before"), t.cwv("after")
    if a is None or b is None:
        return "—"
    if a == b:
        return "<b>≈</b><span>sem mudança</span>"
    return "<b>▼</b><span>passou a aprovar</span>" if a else "<b>▲</b><span>deixou de aprovar</span>"


def _summary(s: Scenario) -> str:
    changes = [c for t in s.comparisons for c in t.changes.values() if c.direction]
    core = [c for c in changes if c.metric.core]
    better = sum(c.direction == "better" for c in core)
    worse = sum(c.direction == "worse" for c in core)
    total = len(s.comparisons)
    cwv_b = sum(bool(t.cwv("before")) for t in s.comparisons)
    cwv_a = sum(bool(t.cwv("after")) for t in s.comparisons)
    ranked = sorted(
        (c for c in changes if c.direction == "better" and c.pct is not None and c.metric.unit),
        key=lambda c: c.pct or 0,
    )
    owner = {id(c): t for t in s.comparisons for c in t.changes.values()}

    def where(c: MetricChange) -> str:
        t = owner[id(c)]
        path = t.target.split("://", 1)[-1].split("/", 1)[-1]
        return f"/{path}" + f" · {FORM_FACTOR_LABELS.get(t.form_factor, t.form_factor).lower()}"

    best = "".join(
        f"<li><b>{c.metric.label} {c.pct:+.0f}%</b>".replace("-", "−")
        + f" <span>{escape(where(c))} · {c.metric.format(c.before.p75)} → "  # type: ignore[union-attr]
        f"{c.metric.format(c.after.p75)}</span></li>"  # type: ignore[union-attr]
        for c in ranked[:5]
    )
    tiles = (
        f'<div class="tile"><div class="tile-label">Core Web Vitals aprovados</div>'
        f'<div class="tile-value">{cwv_b} → {cwv_a}<small> de {total}</small></div>'
        f'<div class="sub">páginas × dispositivos</div></div>'
        f'<div class="tile"><div class="tile-label">LCP, INP e CLS que melhoraram</div>'
        f'<div class="tile-value">{better}<small> de {len(core)}</small></div>'
        f'<div class="sub">{worse} piorou(aram) · {len(core) - better - worse} estável(is)</div></div>'
    )
    return (
        f'<div class="tiles summary">{tiles}</div>'
        + (f'<h3>Maiores ganhos</h3><ul class="best">{best}</ul>' if best else "")
    )


def render_compare(s: Scenario, generated_at: datetime | None = None) -> str:
    """Monta o HTML do cenário antes × depois."""
    generated_at = generated_at or datetime.now()
    bw, aw = s.before_window, s.after_window
    windows = (
        f'<div class="windows"><div><span>Antes</span><b>{_d(bw[0])} – {_d(bw[1])}</b></div>'  # type: ignore[index]
        + (
            f"<div><span>Depois</span><b>{_d(aw[0])} – {_d(aw[1])}</b></div>"
            if aw
            else '<div class="pending"><span>Depois</span><b>aguardando dados</b></div>'
        )
        + "</div>"
    )
    pending = ""
    if s.pending and s.expected_after_end:
        pending = (
            '<p class="notice">O primeiro período de 28 dias inteiro depois da mudança termina em '
            f"<b>{_d(s.expected_after_end)}</b> e deve aparecer na CrUX API alguns dias depois. "
            "Até lá esta página registra o <b>antes</b>. O cron semanal preenche o "
            "<b>depois</b> automaticamente.</p>"
        )
    by_target: dict[str, list[TargetComparison]] = {}
    for t in s.comparisons:
        by_target.setdefault(t.target, []).append(t)
    sections = "".join(_target_section(k, v, s) for k, v in by_target.items())
    return (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Antes × Depois</title>{THEME_HEAD}<style>{CSS}{CMP_CSS}{NAV_CSS}</style></head>"
        f"<body>{render_nav('compare')}<main>"
        f'<header><div class="page-head"><h1>Antes × Depois</h1>{PRINT_BUTTON}</div>'
        f"<p class=\"lead\">{escape(s.label)}</p>{windows}"
        f"{pending}</header>"
        f"{'' if s.pending else _summary(s)}{sections}"
        '<footer><p>Fonte: Chrome UX Report (usuários reais do Chrome). Cada coluna é o p75 de '
        "uma janela de 28 dias. O “antes” termina antes da mudança e o “depois” começa depois "
        "dela, para que nenhuma das duas misture os dois estados. Variações menores que 5% "
        "(ou 0,02 no CLS) contam como estáveis. * indica que a página não tinha dados na "
        "janela principal e foi usada a janela anterior mais próxima.</p>"
        f"<p>Gerado em {generated_at.strftime('%d/%m/%Y %H:%M')}.</p></footer>"
        f"</main><script>{PRINT_JS}</script></body></html>"
    )


def compare_payload(s: Scenario) -> dict[str, Any]:
    """Versão JSON do cenário."""
    return {
        "label": s.label,
        "before_window": [d.isoformat() for d in s.before_window or ()],
        "after_window": [d.isoformat() for d in s.after_window or ()],
        "expected_after_end": s.expected_after_end.isoformat() if s.expected_after_end else None,
        "targets": [
            {
                "target": t.target,
                "form_factor": t.form_factor,
                "cwv_before": t.cwv("before"),
                "cwv_after": t.cwv("after"),
                "metrics": {
                    k: {
                        "before": c.before.p75 if c.before else None,
                        "after": c.after.p75 if c.after else None,
                        "pct": c.pct,
                        "direction": c.direction,
                    }
                    for k, c in t.changes.items()
                },
            }
            for t in s.comparisons
        ],
    }


CMP_CSS = """
.lead{font-size:16px;color:var(--ink-2);margin:0 0 16px}
.windows{display:flex;gap:8px;flex-wrap:wrap}
.windows div{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:10px 14px;display:grid}
.windows span{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
.windows .pending b{color:var(--muted)}
.notice{background:var(--surface);border:1px solid var(--border);border-left:3px solid var(--series);border-radius:8px;padding:10px 14px;margin:12px 0 0;color:var(--ink-2)}
.summary{margin-top:24px}.tile-value small{font-size:14px;color:var(--muted);font-weight:500}
.best{list-style:none;padding:0;margin:0;display:grid;gap:4px}.best span{color:var(--ink-2)}
table.cmp th.group{text-align:center;border-left:1px solid var(--grid)}
table.cmp thead tr:last-child th:nth-child(3n+1),table.cmp td:nth-child(3n+2){border-left:1px solid var(--grid)}
table.cmp td.val{vertical-align:top}
table.cmp .num{display:block;font-weight:600;font-size:15px}
table.cmp .chip{font-size:11px}
table.cmp .good-share{display:block;font-size:11px;color:var(--muted)}
table.cmp td.delta b{display:block}table.cmp td.delta span{font-size:11px;color:var(--muted)}
td.delta.better b{color:var(--better)}td.delta.worse b{color:var(--worse)}td.delta.stable b{color:var(--ink-2)}
.muted{color:var(--muted)}
.cwv-row th,.cwv-row td{background:color-mix(in srgb,var(--surface) 92%,var(--ink))}
footer{margin-top:32px;font-size:12px;color:var(--muted)}footer p{max-width:760px}
@media print{
section{break-inside:avoid}
table.cmp{font-size:10px}table.cmp .num{font-size:12px}table.cmp th,table.cmp td{padding:4px 6px}
.cwv-row th,.cwv-row td{background:#f1f1ef}
.windows div{padding:6px 10px}
}
"""
