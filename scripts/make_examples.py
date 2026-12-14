"""Regenera os exemplos do README (docs/examples e docs/images) com dados fictícios.

Cria um site imaginário (www.example.com) com duas páginas e uma história: a performance
piora aos poucos, uma mudança ("Novo servidor + cache de página") melhora LCP e TTFB mas
introduz uma regressão de CLS em /produtos/, e o INP no celular está em tendência de piora.

Uso (precisa do Google Chrome ou Chromium para gerar PDFs e imagens):

    python3 scripts/make_examples.py
"""

from __future__ import annotations

import random
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from crux_analytics.cli import main as cli_main  # noqa: E402
from crux_analytics.demo import _shares  # noqa: E402
from crux_analytics.metrics import METRICS  # noqa: E402
from crux_analytics.models import Period  # noqa: E402
from crux_analytics.storage import Store  # noqa: E402

TOTAL, BASELINE = 49, 40
LAST_END = date(2026, 11, 28)  # o CrUX fecha as janelas aos sábados
ENDS = [LAST_END - timedelta(weeks=TOTAL - 1 - i) for i in range(TOTAL)]
EVENT = ENDS[40] + timedelta(days=3)
EVENT_LABEL = "Novo servidor + cache de página"

HOME = "https://www.example.com/"
SHOP = "https://www.example.com/produtos/"

# métrica: (p75 inicial, deriva até o evento ×, efeito do evento ×, ruído, tendência final/semana)
PROFILES = {
    (HOME, "PHONE"): {
        "lcp": (2300, 1.30, 0.62, 0.02, 0),
        "inp": (180, 1.05, 1.00, 0.02, 6),
        "cls": (0.05, 1.0, 1.0, 0.05, 0),
        "fcp": (1900, 1.28, 0.65, 0.02, 0),
        "ttfb": (900, 1.45, 0.45, 0.03, 0),
    },
    (HOME, "DESKTOP"): {
        "lcp": (1600, 1.25, 0.68, 0.02, 0),
        "inp": (80, 1.0, 1.0, 0.03, 0),
        "cls": (0.04, 1.0, 1.0, 0.05, 0),
        "fcp": (1300, 1.25, 0.70, 0.02, 0),
        "ttfb": (650, 1.40, 0.45, 0.03, 0),
    },
    (SHOP, "PHONE"): {
        "lcp": (2700, 1.35, 0.60, 0.02, 0),
        "inp": (240, 1.10, 0.95, 0.02, 4),
        "cls": (0.08, 1.0, 1.9, 0.04, 0),
        "fcp": (2100, 1.30, 0.66, 0.02, 0),
        "ttfb": (1000, 1.45, 0.42, 0.03, 0),
    },
    (SHOP, "DESKTOP"): {
        "lcp": (1900, 1.30, 0.62, 0.02, 0),
        "inp": (110, 1.05, 1.0, 0.03, 0),
        "cls": (0.06, 1.0, 1.8, 0.04, 0),
        "fcp": (1400, 1.28, 0.68, 0.02, 0),
        "ttfb": (700, 1.40, 0.45, 0.03, 0),
    },
}


def _after_share(end: date) -> float:
    """Fração da janela de 28 dias que fica depois do evento."""
    if end < EVENT:
        return 0.0
    start = end - timedelta(days=27)
    return min(1.0, ((end - EVENT).days + 1) / 28) if start < EVENT else 1.0


def fake_periods(seed: int = 42) -> list[Period]:
    rng = random.Random(seed)
    out = []
    for (url, ff), profile in PROFILES.items():
        for metric in METRICS:
            base, drift, effect, noise, trend = profile[metric.key]
            for i, end in enumerate(ENDS):
                level = base * (1 + (drift - 1) * min(i, 40) / 40)
                level *= 1 + (effect - 1) * _after_share(end)
                weeks_left = TOTAL - 1 - i
                if trend and weeks_left < 8:
                    level += trend * (8 - weeks_left)
                p75 = level * (1 + rng.gauss(0, noise))
                p75 = round(p75) if metric.unit == "ms" else round(p75, 2)
                good, ni, poor = _shares(metric, p75)
                out.append(
                    Period(url, ff, metric.key, end - timedelta(days=27), end, p75,
                           round(good, 4), round(ni, 4), round(poor, 4))
                )
    return out


def build_site(workdir: Path) -> Path:
    """Cria banco + config fictícios e roda report e compare. Retorna a pasta de relatórios."""
    periods = fake_periods()
    with Store(workdir / "data" / "crux.sqlite") as store:
        store.upsert_periods(p for p in periods if p.last_date <= ENDS[BASELINE - 1])
        for url, ff in PROFILES:
            store.freeze_baseline(url, ff)
        store.upsert_periods(p for p in periods if p.last_date > ENDS[BASELINE - 1])
    config = workdir / "config.toml"
    config.write_text(
        f'[crux]\nurls = ["{HOME}", "{SHOP}"]\n\n'
        f'[[events]]\ndate = {EVENT.isoformat()}\nlabel = "{EVENT_LABEL}"\n',
        encoding="utf-8",
    )
    for command in ("report", "compare"):
        if cli_main(["-c", str(config), command]) != 0:
            raise SystemExit(f"Falha no comando {command}")
    return workdir / "reports"


def chrome(*args: str) -> None:
    exe = next(
        (shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser") if shutil.which(n)),
        None,
    )
    if exe is None:
        raise SystemExit("Google Chrome/Chromium não encontrado.")
    base = [exe, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
            "--virtual-time-budget=5000"]
    subprocess.run([*base, *args], check=True, capture_output=True)


def main() -> None:
    examples, images = ROOT / "docs" / "examples", ROOT / "docs" / "images"
    examples.mkdir(parents=True, exist_ok=True)
    images.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        reports = build_site(Path(tmp))
        report, compare, home = (
            (reports / n).as_uri() for n in ("latest.html", "antes-depois.html", "index.html")
        )
        pdf = "--no-pdf-header-footer"
        chrome(pdf, f"--print-to-pdf={examples / 'relatorio-exemplo.pdf'}", report)
        chrome(pdf, f"--print-to-pdf={examples / 'antes-depois-exemplo.pdf'}", compare)
        shot = "--force-device-scale-factor=1"
        chrome(shot, "--window-size=1280,2150", f"--screenshot={images / 'report.png'}", report)
        chrome(shot, "--window-size=1280,1150", "--blink-settings=preferredColorScheme=0",
               f"--screenshot={images / 'report-dark.png'}", report)
        chrome(shot, "--window-size=1280,1140", f"--screenshot={images / 'before-after.png'}",
               compare)
        chrome(shot, "--window-size=1280,1290", f"--screenshot={images / 'home.png'}", home)
    print(f"\nExemplos atualizados em {examples} e {images}")


if __name__ == "__main__":
    main()
