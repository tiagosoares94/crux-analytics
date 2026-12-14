"""Menu de navegação e página inicial com os links dos relatórios."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from html import escape
from pathlib import Path
from typing import Any

from crux_analytics.metrics import METRICS

REPORT_RE = re.compile(r"^crux-(\d{4}-\d{2}-\d{2})\.html$")

NAV_ITEMS = (
    ("index", "index.html", "Início"),
    ("report", "latest.html", "Relatório atual"),
    ("compare", "antes-depois.html", "Antes × Depois"),
)

# Aplica a escolha salva antes da página pintar (evita piscar no tema errado).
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
  // O botão mostra o tema para o qual vai mudar.
  function sync(){var target=current()==='dark'?'claro':'escuro';
    btn.querySelector('[data-icon]').textContent=target==='claro'?'☀':'☾';
    btn.querySelector('[data-label]').textContent='Tema '+target;
    btn.setAttribute('aria-label','Mudar para tema '+target);}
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


METRIC_DESCRIPTIONS = {
    "lcp": "Tempo até o maior conteúdo da tela (imagem ou bloco de texto) aparecer.",
    "inp": "Tempo que a página leva para responder a cliques, toques e teclas.",
    "cls": "Quanto o layout “pula” enquanto a página carrega.",
    "fcp": "Tempo até o primeiro texto ou imagem aparecer.",
    "ttfb": "Tempo até o servidor começar a responder.",
}

STEPS = (
    (
        "Coleta dados reais",
        "Toda semana busca no Chrome UX Report, a base pública do Google com a experiência "
        "anônima de usuários reais do Chrome, os últimos ~10 meses de cada página, no celular "
        "e no desktop.",
    ),
    (
        "Guarda uma referência",
        "Na primeira coleta, os 40 períodos semanais disponíveis são congelados como "
        "<b>baseline</b>. É o “normal” de cada página contra o qual tudo é comparado.",
    ),
    (
        "Aponta o que mudou",
        "Cada semana nova é comparada com a baseline e vira alertas: pioras, melhorias, "
        "tendências e páginas que mudaram de faixa (bom, precisa melhorar, ruim).",
    ),
    (
        "Mede o efeito das melhorias",
        "Cada mudança registrada no site, como uma regra de cache, ganha um comparativo "
        "<b>Antes × Depois</b> com as mesmas métricas.",
    ),
)


def _monitored(data: Any) -> str:
    """Lista das páginas e dispositivos do relatório mais recente."""
    if not isinstance(data, list) or not data:
        return ""
    from crux_analytics.report import FORM_FACTOR_LABELS

    pages: dict[str, list[str]] = {}
    for s in data:
        pages.setdefault(s.get("origin", ""), []).append(
            FORM_FACTOR_LABELS.get(s.get("form_factor", ""), s.get("form_factor", ""))
        )
    items = "".join(
        f"<li><span>{escape(page)}</span><small>{escape(' · '.join(ffs))}</small></li>"
        for page, ffs in pages.items()
    )
    return f'<h3>Páginas monitoradas</h3><ul class="pages">{items}</ul>'


def _about(latest: Any) -> str:
    steps = "".join(
        f'<li><span class="step-n" aria-hidden="true">{n}</span><div><h3>{title}</h3>'
        f"<p>{text}</p></div></li>"
        for n, (title, text) in enumerate(STEPS, 1)
    )
    metrics = "".join(
        f"<tr><th scope=\"row\">{m.label}{' <span class=\"core\">CWV</span>' if m.core else ''}</th>"
        f"<td>{METRIC_DESCRIPTIONS[m.key]}</td><td>≤ {m.format(m.good)}</td>"
        f"<td>&gt; {m.format(m.poor)}</td></tr>"
        for m in METRICS
    )
    return (
        '<section class="about" aria-labelledby="about-title">'
        '<h2 id="about-title">Sobre o projeto</h2>'
        '<p class="lead">O <b>CrUX Analytics</b> acompanha como usuários reais experimentam '
        "a velocidade e a estabilidade das páginas do site. Ele mostra, semana a semana, se a "
        "performance está melhorando ou piorando e mede o impacto de cada mudança feita no site.</p>"
        f'<ol class="steps">{steps}</ol>'
        '<div class="about-grid"><div><h3>Métricas acompanhadas</h3>'
        '<div class="table-wrap"><table class="metrics"><thead><tr><th>Métrica</th>'
        "<th>O que mede</th><th>Bom</th><th>Ruim</th></tr></thead>"
        f"<tbody>{metrics}</tbody></table></div>"
        '<p class="note"><span class="core">CWV</span> = Core Web Vitals, as três métricas que o '
        "Google usa para avaliar a experiência da página. A página é <b>aprovada</b> quando as "
        "três estão na faixa “bom”.</p></div>"
        "<div><h3>Como ler os números</h3><ul class=\"reading\">"
        "<li><b>p75:</b> 75% das visitas tiveram uma experiência igual ou melhor que o valor "
        "mostrado. É o padrão do Google para Core Web Vitals.</li>"
        "<li><b>Janelas de 28 dias:</b> cada ponto resume as últimas 4 semanas e é atualizado "
        "uma vez por semana. Por isso o efeito completo de uma mudança leva cerca de 4 semanas "
        "para aparecer.</li>"
        "<li><b>Menor é melhor</b> em todas as métricas. Nos relatórios, ▼ indica melhora e ▲ "
        "indica piora.</li>"
        "<li><b>Celular e desktop</b> são analisados separadamente, porque a experiência costuma "
        "ser bem diferente.</li>"
        f"</ul>{_monitored(latest)}</div></div></section>"
    )


def render_nav(active: str) -> str:
    """Barra de navegação exibida no topo de todas as páginas."""
    links = "".join(
        f'<a href="{href}"{" aria-current=\"page\"" if key == active else ""}>{label}</a>'
        for key, href, label in NAV_ITEMS
    )
    toggle = (
        '<button type="button" class="theme-toggle" data-theme-toggle '
        'aria-label="Mudar para tema escuro"><span data-icon aria-hidden="true">☾</span> '
        "<span data-label>Tema escuro</span></button>"
    )
    return (
        f'<nav class="topnav" aria-label="Relatórios"><div><strong>CrUX Analytics</strong>'
        f"{links}{toggle}</div></nav><script>{THEME_JS}</script>"
    )


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _br(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def _report_summary(data: Any) -> tuple[str, str]:
    """(aprovação CWV, alertas) a partir do JSON de um relatório."""
    if not isinstance(data, list) or not data:
        return "—", "—"
    passed = sum(1 for s in data if s.get("cwv_pass"))
    severities = [i.get("severity") for s in data for i in s.get("insights", [])]
    crit = severities.count("critical")
    high = severities.count("serious")
    alerts = ", ".join(
        t for t in (f"{crit} crítico(s)" if crit else "", f"{high} alto(s)" if high else "") if t
    )
    return f"{passed} de {len(data)}", alerts or "nenhum crítico ou alto"


def render_index(out_dir: Path, generated_at: datetime | None = None) -> str:
    """Página inicial com links para o relatório atual, o antes × depois e o histórico."""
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
            '<a class="card-link" href="latest.html"><h3>Relatório atual</h3>'
            f'<p class="meta">Gerado em {_br(day)}</p>'
            f"<p>Core Web Vitals aprovados: <b>{cwv}</b></p><p>Alertas: {alerts}</p></a>"
        )
    cmp_data = _load(out_dir / "antes-depois.json")
    if (out_dir / "antes-depois.html").exists() and isinstance(cmp_data, dict):
        before = cmp_data.get("before_window") or []
        after = cmp_data.get("after_window") or []
        if after:
            targets = cmp_data.get("targets", [])
            b = sum(1 for t in targets if t.get("cwv_before"))
            a = sum(1 for t in targets if t.get("cwv_after"))
            status = f"CWV aprovados: <b>{b} → {a}</b> de {len(targets)}"
            windows = f"{_br(before[1])} vs. {_br(after[1])}"
        else:
            expected = cmp_data.get("expected_after_end")
            status = "Depois: aguardando dados" + (
                f" (período até {_br(expected)})" if expected else ""
            )
            windows = f"Antes até {_br(before[1])}" if before else ""
        cards.append(
            '<a class="card-link" href="antes-depois.html"><h3>Antes × Depois</h3>'
            f'<p class="meta">{escape(cmp_data.get("label", ""))}</p>'
            f"<p>{windows}</p><p>{status}</p></a>"
        )
    if (out_dir / "demo.html").exists():
        cards.append(
            '<a class="card-link" href="demo.html"><h3>Demonstração</h3>'
            '<p class="meta">Dados sintéticos</p><p>Exemplo de todos os tipos de insight.</p></a>'
        )

    rows = []
    for day, path in dated:
        cwv, alerts = _report_summary(_load(path.with_suffix(".json")))
        rows.append(
            f'<tr><td><a href="{path.name}">{_br(day)}</a></td><td>{cwv}</td><td>{alerts}</td></tr>'
        )
    history = (
        '<h3>Histórico de relatórios</h3><div class="table-wrap history"><table><thead><tr>'
        "<th>Data</th><th>CWV aprovados</th><th>Alertas</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
        if rows
        else '<p class="empty">Nenhum relatório ainda. Rode <code>crux-analytics run</code>.</p>'
    )
    return (
        '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>CrUX Analytics</title>{THEME_HEAD}<style>{CSS}{CMP_CSS}{NAV_CSS}{INDEX_CSS}</style></head>"
        f"<body>{render_nav('index')}<main><header><h1>CrUX Analytics</h1>"
        f'<p class="muted">Atualizado em {generated_at.strftime("%d/%m/%Y %H:%M")}</p></header>'
        f"{_about(_load(dated[0][1].with_suffix('.json')) if dated else None)}"
        '<section aria-labelledby="reports-title"><h2 id="reports-title">Relatórios</h2>'
        f'<div class="cards">{"".join(cards)}</div>{history}</section></main></body></html>'
    )


def write_index(out_dir: Path) -> Path:
    """Regenera ``index.html`` na pasta de relatórios."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "index.html"
    path.write_text(render_index(out_dir), encoding="utf-8")
    return path
