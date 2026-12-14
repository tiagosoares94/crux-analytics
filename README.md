# CrUX Analytics

Track your site's **Core Web Vitals** using real-user data from Chrome.

CrUX Analytics downloads the [Chrome UX Report (CrUX)](https://developer.chrome.com/docs/crux) history for the pages you choose, stores it in a local SQLite database, and generates HTML reports with:

- **regressions and improvements** in LCP, INP, CLS, FCP and TTFB against a baseline;
- **trends** that project when a metric will cross a threshold;
- **rating changes** (good / needs improvement / poor) and Core Web Vitals pass/fail;
- **before × after comparisons** to measure the effect of a deploy, a caching rule, etc.

Reports work offline, support light and dark themes, and can be exported to PDF. A JSON file with the same data is also generated, ready to feed alerts (Slack, email, etc.).

No external dependencies: just Python 3.11+.

> **Language note:** the CLI messages and generated reports are in Brazilian Portuguese.

---

## Contents

1. [Quick start](#quick-start)
2. [Getting an API key](#getting-an-api-key)
3. [Configuration](#configuration)
4. [Commands](#commands)
5. [Running weekly (cron)](#running-weekly-cron)
6. [Measuring the effect of a change (before × after)](#measuring-the-effect-of-a-change-before--after)
7. [How CrUX data works](#how-crux-data-works)
8. [How the analysis works](#how-the-analysis-works)
9. [Output](#output)
10. [Troubleshooting](#troubleshooting)
11. [Development](#development)

---

## Quick start

```bash
git clone https://github.com/tiagosoares94/crux-analytics.git
cd crux-analytics

# 1. See a sample report built from synthetic data (no API key needed)
./bin/crux-analytics demo
# open reports/demo.html in your browser

# 2. Configure your site
cp config.example.toml config.toml        # edit the origins/URLs
echo 'CRUX_API_KEY=your-key' > .env       # see "Getting an API key"

# 3. Download the history and generate the report
./bin/crux-analytics run
# open reports/index.html
```

The `bin/crux-analytics` script runs the tool without installing it. If you'd rather install the command:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
crux-analytics --help
```

On Windows, run `python -m crux_analytics` with `PYTHONPATH=src` set, or install it with `pip install -e .`.

## Getting an API key

The CrUX API is free. To create a key:

1. Go to the [Google Cloud Console](https://console.cloud.google.com/) and create a project (or use an existing one).
2. Under **APIs & Services → Library**, search for **Chrome UX Report API** and click **Enable**.
3. Under **APIs & Services → Credentials**, click **Create credentials → API key**.
4. (Recommended) Restrict the key to the Chrome UX Report API only.

Official guide: <https://developer.chrome.com/docs/crux/guides/crux-api#APIKey>.

Put the key in a `.env` file at the project root (it's already in `.gitignore`):

```
CRUX_API_KEY=AIza...
```

Or export it in your environment: `export CRUX_API_KEY=AIza...`. Never put the key in `config.toml`.

## Configuration

All configuration lives in `config.toml`. Start from `config.example.toml`. The main fields:

```toml
[crux]
api_key_env = "CRUX_API_KEY"   # name of the environment variable holding the key
period_count = 40              # weekly periods requested from the API (max 40, ~10 months)
form_factors = ["PHONE", "DESKTOP"]   # PHONE, DESKTOP, TABLET or ALL

# Whole site: scheme + domain only, no path
origins = ["https://www.example.com"]

# Specific pages (optional)
urls = [
  "https://www.example.com/",
  "https://www.example.com/pricing/",
]

[storage]
database = "data/crux.sqlite"

[report]
output_dir = "reports"
```

**Origins or URLs?** An *origin* aggregates every page on the domain. A *URL* measures a single page, but CrUX only publishes data for pages with enough traffic from Chrome users. If a URL has no data, the report shows it as "sem dados" (no data). In that case, use the origin.

The `[analysis]` section controls alert sensitivity. The defaults work well in most cases:

| Parameter | Default | What it does |
|---|---|---|
| `regression_pct` | `10` | Minimum p75 change (%) against the baseline to raise an alert |
| `z_threshold` | `2.0` | Minimum robust z-score, so noise doesn't trigger alerts |
| `trend_window` | `8` | How many recent periods go into the trend calculation |
| `good_share_drop_pp` | `5` | Drop (percentage points) in the "good" share that raises an alert |
| `projection_weeks` | `12` | Only project a threshold crossing if it happens within N weeks |

Relative paths (`database`, `output_dir`) are resolved from the folder containing `config.toml`. To use a different config file: `crux-analytics -c other.toml run`.

## Commands

| Command | What it does |
|---|---|
| `demo` | Generates `reports/demo.html` from synthetic data, no key needed |
| `fetch` | Downloads the history. On the first run, freezes the baseline |
| `report` | Generates the HTML + JSON report from stored data |
| `compare` | Generates the before × after page (see below) |
| `run` | `fetch` + `report` + `compare`. This is the command to schedule |
| `baseline show` | Shows the frozen baseline for each page and device |
| `baseline freeze` | Re-freezes the baseline with the current data |

Examples:

```bash
./bin/crux-analytics fetch
./bin/crux-analytics report -o /path/to/folder
./bin/crux-analytics baseline show
./bin/crux-analytics baseline freeze --origin https://www.example.com --form-factor PHONE
./bin/crux-analytics compare --before 2026-03-01 --after 2026-04-12
```

Run any command with `--help` to see all options.

## Running weekly (cron)

CrUX updates its data once a week, on Mondays. Running more often brings nothing new. A suggested schedule:

```cron
# Every Tuesday at 07:00
0 7 * * 2 cd /path/to/crux-analytics && ./bin/crux-analytics run >> data/cron.log 2>&1
```

Old data stays in SQLite even after it falls out of the API's 40-week window. Over time, your history grows beyond what the API offers.

## Measuring the effect of a change (before × after)

Record site changes in `config.toml`:

```toml
[[events]]
date = 2026-01-15
label = "New theme"

[[events]]
date = 2026-02-03
label = "Image CDN"
targets = ["https://www.example.com/"]   # optional; default: all pages
```

Events are marked on the charts. The `compare` command (also run by `run`) generates `reports/antes-depois.html` for the most recent event, comparing for each page and device:

- **Before:** the last 28-day window that ends before the change.
- **After:** the most recent window that starts after it.

This way, neither window mixes the two states of the site. Right after a change, the "after" window doesn't exist yet. Until then, the page shows the expected date, about 4 weeks and a few days later.

When several changes happen less than 28 days apart, their effects blend together. Measure them as a group with a `[compare]` section:

```toml
[compare]
label = "New theme + CDN"
start = 2026-01-15   # first change
end = 2026-02-03     # last change
```

You can also compare any two periods by giving the end date of each window:

```bash
./bin/crux-analytics compare --before 2026-03-01 --after 2026-04-12
./bin/crux-analytics compare --event "New theme"
```

## How CrUX data works

- The **CrUX History API** returns up to 40 **weekly periods** (~10 months).
- Each period is a **rolling 28-day window**, not a single week. Neighboring windows overlap by 3 of 4 weeks, so a change to the site shows up gradually over ~4 periods.
- The value used is the **p75**: 75% of visits had an experience equal to or better than it. This is the same criterion Google uses for Core Web Vitals.
- Data comes only from Chrome users who opted in to sharing usage statistics.

## How the analysis works

**Baseline.** On the first `fetch` for each page × device, every period received is frozen as the baseline. Later runs accumulate new periods and compare them against that baseline.

| Mode | When | Compares |
|---|---|---|
| Initial | No periods after the baseline yet | Most recent period vs. earlier periods that **don't overlap** its window |
| Monitoring | New periods exist | Most recent period vs. **the whole baseline** |

**Insight detectors:**

| Insight | Rule | Severity |
|---|---|---|
| Rating change | The p75 moved to a different rating than the baseline median | Critical (if it became poor), High or Positive |
| Core Web Vitals | LCP, INP and CLS started failing (or passing) | Critical or Positive |
| Significant change | Difference ≥ `regression_pct`% from the median **and** robust z-score (median/MAD) ≥ `z_threshold` | Warning, High or Positive |
| Drop in good experiences | The "good" share fell by ≥ `good_share_drop_pp` percentage points | Warning |
| Trend | The Theil-Sen slope of the last `trend_window` periods projects crossing the next threshold within `projection_weeks` weeks | Warning |
| Mobile vs. desktop | Mobile p75 ≥ 1.5× desktop on a metric that isn't good | Info |

Rating thresholds follow the official ones from [web.dev](https://web.dev/articles/vitals):

| Metric | Good | Poor |
|---|---|---|
| LCP | ≤ 2.5 s | > 4 s |
| INP | ≤ 200 ms | > 500 ms |
| CLS | ≤ 0.1 | > 0.25 |
| FCP | ≤ 1.8 s | > 3 s |
| TTFB | ≤ 800 ms | > 1.8 s |

## Output

Everything is written to `reports/` (or the `output_dir` folder):

| File | Contents |
|---|---|
| `index.html` | Home page, linking to the current report, the before × after page and the history |
| `crux-YYYY-MM-DD.html` / `latest.html` | Full report: insights, charts with tooltips, and a data table |
| `crux-YYYY-MM-DD.json` | Metrics and insights per series, for automation |
| `antes-depois.html` / `.json` | Before × after comparison |

**PDF:** reports have an **Exportar PDF** (Export PDF) button that opens the browser's print dialog ("Save as PDF") with an A4, light-theme layout. To generate the PDF from the command line:

```bash
google-chrome --headless --no-pdf-header-footer --print-to-pdf=report.pdf reports/latest.html
```

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `Defina a variável de ambiente CRUX_API_KEY` | The `.env` file or the environment variable is missing |
| API error 403 | The Chrome UX Report API isn't enabled in the project, or the key is restricted to another API |
| A page shows as "sem dados" (no data) | The URL doesn't have enough traffic in CrUX. Use the origin |
| Nothing changes between runs | CrUX only updates once a week, on Mondays |
| Error 429 | API rate limit. The tool already retries, but reduce the number of URLs if it persists |

## Development

```
src/crux_analytics/
  cli.py             # commands
  config.py          # config.toml + .env
  client.py          # CrUX History API (retries on 429/5xx)
  storage.py         # SQLite: periods and baselines
  analysis.py        # statistics and insight detectors
  compare.py         # before × after logic
  report.py          # HTML + JSON report
  compare_report.py  # before × after page
  index_page.py      # home page
  metrics.py         # metric definitions and thresholds
  demo.py            # synthetic data
tests/               # unittest (pytest-compatible)
```

Run the tests:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -t .
```

With the development tools:

```bash
pip install -e '.[dev]'
black src tests
pytest --cov=crux_analytics
```
