"""Navigation menu and home page with links to the reports."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from html import escape
from pathlib import Path
from typing import Any

from crux_analytics.text import fmt_date, fmt_datetime
from crux_analytics.text import t as tr
from crux_analytics.metrics import METRICS

REPORT_RE = re.compile(r"^crux-(\d{4}-\d{2}-\d{2})\.html$")

NAV_ITEMS = (
    ("index", "index.html"),
    ("report", "latest.html"),
    ("compare", "before-after.html"),
)

# Apply the saved choice before the page paints (avoids flashing the wrong theme).
THEME_HEAD = (
    "<script>(function(){try{var t=localStorage.getItem('crux-theme');"
    "if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t);"
    "}catch(e){}})();</script>"
)

THEME_JS = """
(function(){
  var btn=document.querySelector('[data-theme-toggle]');if(!btn)return;
  var root=document.documentElement,mq=window.matchMedia('(prefers-color-scheme: dark)');
  function current(){return root.getAttribute('data-theme')||(mq.matches?'dark':'light');}
  var T=__THEME_LABELS__;
  // The button shows the theme it will switch to.
  function sync(){var target=current()==='dark'?'light':'dark';
    btn.querySelector('[data-icon]').textContent=target==='light'?'☀':'☾';
    btn.querySelector('[data-label]').textContent=T[target];
    btn.setAttribute('aria-label',T['to_'+target]);}
  btn.addEventListener('click',function(){
    var next=current()==='dark'?'light':'dark';root.setAttribute('data-theme',next);
    try{localStorage.setItem('crux-theme',next);}catch(e){}
    sync();
  });
  if(mq.addEventListener)mq.addEventListener('change',sync);
  sync();
})();
"""

NAV_CSS = """
.topnav{position:sticky;top:env(safe-area-inset-top,0px);z-index:5;background:var(--page);border-bottom:1px solid var(--border)}
.topnav div{max-width:1180px;margin:0 auto;padding:10px 16px;display:flex;gap:4px;flex-wrap:wrap;align-items:center}
.topnav strong{margin-right:12px;font-size:14px;color:var(--nav-title)}
.theme-toggle{margin-left:auto;font:inherit;font-size:13px;padding:6px 12px;border-radius:999px;border:1px solid var(--border);background:var(--surface);color:var(--ink);cursor:pointer}
.theme-toggle:hover{border-color:var(--link)}
.topnav a{color:var(--ink-2);text-decoration:none;padding:6px 12px;border-radius:999px;font-size:13px}
.topnav a:hover{background:var(--surface)}
.topnav a[aria-current="page"]{background:var(--ink);color:var(--surface)}
"""

INDEX_CSS = """
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr));gap:8px;margin-top:16px}
.card-link{display:block;background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:16px;color:var(--ink);text-decoration:none}
.card-link:hover{border-color:var(--link)}
.card-link h3{margin:0 0 4px;font-size:16px;text-transform:none;letter-spacing:0;color:var(--ink)}
.about .lead{font-size:16px;line-height:1.6;max-width:820px;color:var(--ink)}
.steps{list-style:none;padding:0;margin:16px 0;display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,250px),1fr));gap:8px}
.steps li{display:flex;gap:12px;background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:14px}
.steps h3{margin:0 0 4px;font-size:14px;text-transform:none;letter-spacing:0;color:var(--ink)}
.steps p{margin:0;color:var(--ink-2)}
.step-n{flex:none;width:26px;height:26px;border-radius:50%;background:var(--ink);color:var(--surface);display:grid;place-items:center;font-weight:600;font-size:13px}
.about-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:24px}
table.metrics td{white-space:normal;color:var(--ink-2)}table.metrics td:nth-child(n+3){white-space:nowrap;color:var(--ink)}
.note{font-size:12px;color:var(--ink-2)}
.reading{margin:0;padding-left:18px;display:grid;gap:6px;color:var(--ink-2)}.reading b{color:var(--ink)}
.pages{list-style:none;padding:0;margin:0;display:grid;gap:4px}
.pages li{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;background:var(--surface);border:1px solid var(--border);border-radius:6px;padding:6px 10px}
.pages small{color:var(--muted)}
.card-link p{margin:4px 0 0;color:var(--ink-2)}
.card-link .meta{font-size:12px;color:var(--muted)}
.history td a{color:var(--link)}
"""




def _monitored(data: Any) -> str:
    """List of pages and devices in the latest report."""
    if not isinstance(data, list) or not data:
        return ""
    from crux_analytics.report import ff_label

    pages: dict[str, list[str]] = {}
    for s in data:
        pages.setdefault(s.get("origin", ""), []).append(ff_label(s.get("form_factor", "")))
    items = "".join(
        f"<li><span>{escape(page)}</span><small>{escape(' · '.join(ffs))}</small></li>"
        for page, ffs in pages.items()
    )
    return f'<h3>{tr("idx.pages")}</h3><ul class="pages">{items}</ul>'


def _about(latest: Any) -> str:
    steps = "".join(
        f'<li><span class="step-n" aria-hidden="true">{n}</span>'
        f"<div><h3>{tr(f'idx.step{n}.title')}</h3><p>{tr(f'idx.step{n}.text')}</p></div></li>"
        for n in range(1, 5)
    )
    metrics = "".join(
        f"<tr><th scope=\"row\">{m.label}{' <span class=\"core\">CWV</span>' if m.core else ''}</th>"
        f"<td>{tr('idx.desc.' + m.key)}</td><td>≤ {m.format(m.good)}</td>"
        f"<td>&gt; {m.format(m.poor)}</td></tr>"
        for m in METRICS
    )
    return (
        '<section class="about" aria-labelledby="about-title">'
        f'<h2 id="about-title">{tr("idx.about")}</h2>'
        f'<p class="lead">{tr("idx.lead")}</p>'
        f'<ol class="steps">{steps}</ol>'
        f'<div class="about-grid"><div><h3>{tr("idx.metrics")}</h3>'
        f'<div class="table-wrap"><table class="metrics"><thead><tr><th>{tr("idx.col.metric")}</th>'
        f"<th>{tr('idx.col.what')}</th><th>{tr('status.good')}</th><th>{tr('status.poor')}</th>"
        f"</tr></thead><tbody>{metrics}</tbody></table></div>"
        f'<p class="note"><span class="core">CWV</span> {tr("idx.cwv_note")}</p></div>'
        f"<div><h3>{tr('idx.reading')}</h3><ul class=\"reading\">"
        + "".join(
            f"<li>{tr('idx.read.' + k)}</li>" for k in ("p75", "windows", "lower", "devices")
        )
        + f"</ul>{_monitored(latest)}</div></div></section>"
    )


def render_nav(active: str) -> str:
    """Navigation bar shown at the top of every page."""
    links = "".join(
        f'<a href="{href}"{" aria-current=\"page\"" if key == active else ""}>'
        f"{tr('nav.' + key)}</a>"
        for key, href in NAV_ITEMS
    )
    toggle = (
        '<button type="button" class="theme-toggle" data-theme-toggle '
        f'aria-label="{tr("theme.to_dark")}"><span data-icon aria-hidden="true">☾</span> '
        f"<span data-label>{tr('theme.dark')}</span></button>"
    )
    labels = {
        "light": tr("theme.light"),
        "dark": tr("theme.dark"),
        "to_light": tr("theme.to_light"),
        "to_dark": tr("theme.to_dark"),
    }
    script = THEME_JS.replace("__THEME_LABELS__", json.dumps(labels, ensure_ascii=False))
    return (
        f'<nav class="topnav" aria-label="{tr("nav.aria")}"><div><strong>CrUX Analytics</strong>'
        f"{links}{toggle}</div></nav><script>{script}</script>"
    )


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _br(iso: str) -> str:
    return fmt_date(date.fromisoformat(iso))


def _report_summary(data: Any) -> tuple[str, str]:
    """(CWV pass count, alerts) from a report's JSON."""
    if not isinstance(data, list) or not data:
        return "—", "—"
    passed = sum(1 for s in data if s.get("cwv_pass"))
    severities = [i.get("severity") for s in data for i in s.get("insights", [])]
    crit = severities.count("critical")
    high = severities.count("serious")
    parts = [tr("idx.critical", n=crit) if crit else "", tr("idx.high", n=high) if high else ""]
    alerts = ", ".join(p for p in parts if p)
    return tr("idx.of", passed=passed, total=len(data)), alerts or tr("idx.no_alerts")


def render_index(out_dir: Path, generated_at: datetime | None = None) -> str:
    """Home page with links to the current report, the Before × After and the history."""
    from crux_analytics.compare_report import CMP_CSS
    from crux_analytics.report import CSS

    generated_at = generated_at or datetime.now()
    dated = sorted(
        ((m.group(1), p) for p in out_dir.glob("crux-*.html") if (m := REPORT_RE.match(p.name))),
        reverse=True,
    )

    cards = []
    if dated:
        day, path = dated[0]
        cwv, alerts = _report_summary(_load(path.with_suffix(".json")))
        cards.append(
            f'<a class="card-link" href="latest.html"><h3>{tr("nav.report")}</h3>'
            f'<p class="meta">{tr("idx.card.generated", when=_br(day))}</p>'
            f"<p>{tr('idx.card.cwv', value=cwv)}</p><p>{tr('idx.card.alerts', value=alerts)}</p></a>"
        )
    cmp_data = _load(out_dir / "before-after.json")
    if (out_dir / "before-after.html").exists() and isinstance(cmp_data, dict):
        before = cmp_data.get("before_window") or []
        after = cmp_data.get("after_window") or []
        if after:
            targets = cmp_data.get("targets", [])
            b = sum(1 for t in targets if t.get("cwv_before"))
            a = sum(1 for t in targets if t.get("cwv_after"))
            status = tr("idx.card.cmp_status", before=b, after=a, total=len(targets))
            windows = f"{_br(before[1])} vs. {_br(after[1])}"
        else:
            expected = cmp_data.get("expected_after_end")
            status = tr("idx.card.cmp_waiting") + (
                tr("idx.card.cmp_expected", end=_br(expected)) if expected else ""
            )
            windows = tr("idx.card.cmp_before", end=_br(before[1])) if before else ""
        cards.append(
            f'<a class="card-link" href="before-after.html"><h3>{tr("nav.compare")}</h3>'
            f'<p class="meta">{escape(cmp_data.get("label", ""))}</p>'
            f"<p>{windows}</p><p>{status}</p></a>"
        )
    if (out_dir / "demo.html").exists():
        cards.append(
            f'<a class="card-link" href="demo.html"><h3>{tr("idx.demo.title")}</h3>'
            f'<p class="meta">{tr("idx.demo.meta")}</p><p>{tr("idx.demo.text")}</p></a>'
        )

    rows = []
    for day, path in dated:
        cwv, alerts = _report_summary(_load(path.with_suffix(".json")))
        rows.append(
            f'<tr><td><a href="{path.name}">{_br(day)}</a></td><td>{cwv}</td><td>{alerts}</td></tr>'
        )
    history = (
        f'<h3>{tr("idx.history")}</h3><div class="table-wrap history"><table><thead><tr>'
        f"<th>{tr('idx.col.date')}</th><th>{tr('idx.col.cwv')}</th>"
        f"<th>{tr('rep.col.alerts')}</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
        if rows
        else f'<p class="empty">{tr("idx.empty")}</p>'
    )
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>CrUX Analytics</title>{THEME_HEAD}<style>{CSS}{CMP_CSS}{NAV_CSS}{INDEX_CSS}</style></head>"
        f"<body>{render_nav('index')}<main><header><h1>CrUX Analytics</h1>"
        f'<p class="muted">{tr("idx.updated", when=fmt_datetime(generated_at))}</p></header>'
        f"{_about(_load(dated[0][1].with_suffix('.json')) if dated else None)}"
        f'<section aria-labelledby="reports-title"><h2 id="reports-title">{tr("idx.reports")}</h2>'
        f'<div class="cards">{"".join(cards)}</div>{history}</section></main></body></html>'
    )


def write_index(out_dir: Path) -> Path:
    """Regenerate ``index.html`` in the reports folder."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "index.html"
    path.write_text(render_index(out_dir), encoding="utf-8")
    return path
