"""User-facing text and number/date formatting.

Every string shown in reports, insights, CLI output and error messages lives in
:data:`MESSAGES`, so wording stays consistent and is easy to review in one place.
"""

from __future__ import annotations

from datetime import date, datetime

# A value is either plain text or {"one": ..., "other": ...} for plurals (chosen by ``n``).
Entry = str | dict[str, str]

MESSAGES: dict[str, Entry] = {
    "status.good": "Good",
    "status.ni": "Needs improvement",
    "status.poor": "Poor",
    "status.none": "No data",
    "cwv.pass": "Passing",
    "cwv.fail": "Failing",
    "severity.critical": "Critical",
    "severity.serious": "High",
    "severity.warning": "Warning",
    "severity.good": "Positive",
    "severity.info": "Info",
    "ff.PHONE": "Mobile",
    "ff.DESKTOP": "Desktop",
    "ff.TABLET": "Tablet",
    "ff.ALL": "All",
    "mode.monitoring": "Monitoring",
    "mode.initial": "Initial (no new periods yet)",
    "mode.empty": "No data",
    "ins.no_data.title": "{metric}: no data for the current period",
    "ins.no_data.detail": "CrUX published no p75 for this window (not enough traffic).",
    "ins.band.worse": "{metric} dropped to “{status}”",
    "ins.band.better": "{metric} improved to “{status}”",
    "ins.band.detail": "p75 went from {ref} (baseline median, “{ref_status}”) to {cur}.",
    "ins.shift.worse": "{metric} got {amount} worse than the baseline",
    "ins.shift.better": "{metric} improved {amount} over the baseline",
    "ins.shift.detail": "p75 {cur} vs. median {ref} ({delta}{z}).",
    "ins.good_drop.title": "{metric}: {pp} pp fewer good experiences",
    "ins.good_drop.detail": "{now}% good now vs. {ref}% in the baseline.",
    "ins.trend.title": "{metric} trending worse",
    "ins.trend.detail": {
        "one": "Rising about {rate}/week. At this pace it will exceed {threshold} in ~{n} week.",
        "other": "Rising about {rate}/week. At this pace it will exceed {threshold} in ~{n} weeks.",
    },
    "ins.event.waiting.title": "“{label}” ({date}): waiting for data",
    "ins.event.waiting.detail": (
        "The first full 28-day period after the change ends on {end} and should show up in "
        "the API a few days later. Until then, periods mix both states."
    ),
    "ins.event.none.title": "“{label}” ({date}): no significant effect",
    "ins.event.none.detail": (
        "No metric changed by {pct}% or more between the windows before and after the event."
    ),
    "ins.event.effect.title": "Effect of “{label}” ({date})",
    "ins.event.effect.detail": "Window before vs. after the event: {parts}.",
    "ins.cwv_lost.title": "Core Web Vitals stopped passing",
    "ins.cwv_lost.detail": (
        "In the baseline, LCP, INP and CLS were good at p75; in the current period they no "
        "longer are."
    ),
    "ins.cwv_gained.title": "Core Web Vitals now passing",
    "ins.cwv_gained.detail": "LCP, INP and CLS are all good at p75 in the current period.",
    "ins.stable.title": "No significant changes",
    "ins.stable.detail": "No metric moved outside the baseline range in the current period.",
    "ins.mobile.title": "Mobile {metric} is {ratio}× desktop",
    "ins.mobile.detail": (
        "Mobile {phone} vs. desktop {desktop}. Optimization should prioritize mobile devices."
    ),
    "nav.aria": "Reports",
    "nav.index": "Home",
    "nav.report": "Current report",
    "nav.compare": "Before × After",
    "theme.light": "Light theme",
    "theme.dark": "Dark theme",
    "theme.to_light": "Switch to light theme",
    "theme.to_dark": "Switch to dark theme",
    "print": "Export PDF",
    "rep.generated": (
        "Generated on {when} · Source: CrUX History API (rolling 28-day windows, updated weekly)"
    ),
    "rep.overview": "Overview",
    "rep.col.origin": "Origin",
    "rep.col.device": "Device",
    "rep.col.alerts": "Alerts",
    "rep.col.mode": "Mode",
    "rep.no_data": "No data.",
    "rep.ctx.mode": "Mode:",
    "rep.ctx.current": "Current period:",
    "rep.ctx.reference": "Reference:",
    "rep.ctx.baseline": "{count} periods through {end} · {n} new",
    "rep.insights": "Insights",
    "rep.current": "Current period",
    "rep.history": "History",
    "rep.chart.title": "{metric}: p75 per 28-day period",
    "rep.chart.caption": "p75 per 28-day period",
    "rep.chart.empty": "Not enough data for the chart.",
    "rep.chart.new": "new",
    "rep.chart.good": "good",
    "rep.chart.poor": "poor",
    "rep.chart.median": "baseline median {value}",
    "rep.dist": "Good {good}, needs improvement {ni}, poor {poor}",
    "rep.tile.vs": "vs. baseline median {value}",
    "rep.tile.good": "{now} good · baseline {ref}",
    "rep.table": "Data table",
    "rep.table.end": "Period end",
    "rep.table.group": "Group",
    "rep.table.good": "{metric} % good",
    "rep.table.new": "new",
    "rep.table.base": "baseline",
    "rep.event.after": "(after the last period)",
    "rep.tip.new": "new",
    "rep.tip.good": "Good",
    "rep.tip.ni": "Needs impr.",
    "rep.tip.poor": "Poor",
    "cmp.title": "Before × After",
    "cmp.before": "Before",
    "cmp.after": "After",
    "cmp.change": "Change",
    "cmp.metric": "Metric (p75)",
    "cmp.waiting": "waiting for data",
    "cmp.dir.better": "improved",
    "cmp.dir.worse": "worsened",
    "cmp.dir.stable": "stable",
    "cmp.cwv.same": "no change",
    "cmp.cwv.gained": "now passing",
    "cmp.cwv.lost": "stopped passing",
    "cmp.fallback": "Window through {end} (no data in the main window)",
    "cmp.good_share": "{value} good",
    "cmp.tile.cwv": "Core Web Vitals passing",
    "cmp.tile.of": "of {total}",
    "cmp.tile.targets": "pages × devices",
    "cmp.tile.core": "LCP, INP and CLS improved",
    "cmp.tile.rest": "{worse} worsened · {stable} stable",
    "cmp.best": "Biggest gains",
    "cmp.pending": (
        "The first full 28-day period after the change ends on <b>{end}</b> and should show "
        "up in the CrUX API a few days later. Until then this page records the <b>before</b>. "
        "The weekly cron fills in the <b>after</b> automatically."
    ),
    "cmp.footer": (
        "Source: Chrome UX Report (real Chrome users). Each column is the p75 of a 28-day "
        "window. “Before” ends before the change and “after” starts after it, so neither mixes "
        "the two states. Changes under 5% (or {cls} for CLS) count as stable. * means the page "
        "had no data in the main window and the closest earlier window was used."
    ),
    "cmp.generated": "Generated on {when}.",
    "cmp.label.default": "Comparison between periods",
    "cmp.label.span_default": "Site changes",
    "cmp.err.no_data": "No data to compare.",
    "cmp.err.span": "The end of the change period must be after its start.",
    "cmp.err.need_before": "Provide an event or the 'before' date.",
    "cmp.err.no_before": "There is no period before the requested date.",
    "cmp.err.order": "The 'after' window must end after the 'before' window.",
    "idx.updated": "Updated on {when}",
    "idx.about": "About",
    "idx.lead": (
        "<b>CrUX Analytics</b> tracks how real users experience the speed and stability of "
        "the site's pages. It shows, week by week, whether performance is improving or getting "
        "worse, and measures the impact of every change made to the site."
    ),
    "idx.step1.title": "Collects real data",
    "idx.step1.text": (
        "Every week it pulls the last ~10 months of each page, on mobile and desktop, from the "
        "Chrome UX Report: Google's public dataset of anonymous real-user experience in Chrome."
    ),
    "idx.step2.title": "Keeps a reference",
    "idx.step2.text": (
        "On the first run, the 40 available weekly periods are frozen as the <b>baseline</b>: "
        "each page's “normal”, which everything else is compared against."
    ),
    "idx.step3.title": "Flags what changed",
    "idx.step3.text": (
        "Each new week is compared with the baseline and turned into alerts: regressions, "
        "improvements, trends and pages that changed rating (good, needs improvement, poor)."
    ),
    "idx.step4.title": "Measures the effect of fixes",
    "idx.step4.text": (
        "Every change recorded for the site, such as a caching rule, gets a "
        "<b>Before × After</b> comparison with the same metrics."
    ),
    "idx.metrics": "Tracked metrics",
    "idx.col.metric": "Metric",
    "idx.col.what": "What it measures",
    "idx.desc.lcp": "Time until the largest content on screen (image or text block) appears.",
    "idx.desc.inp": "How long the page takes to respond to clicks, taps and key presses.",
    "idx.desc.cls": "How much the layout “jumps” while the page loads.",
    "idx.desc.fcp": "Time until the first text or image appears.",
    "idx.desc.ttfb": "Time until the server starts responding.",
    "idx.cwv_note": (
        "= Core Web Vitals, the three metrics Google uses to assess page experience. A page "
        "<b>passes</b> when all three are in the “good” range."
    ),
    "idx.reading": "How to read the numbers",
    "idx.read.p75": (
        "<b>p75:</b> 75% of visits had an experience equal to or better than the value shown. "
        "It's Google's standard for Core Web Vitals."
    ),
    "idx.read.windows": (
        "<b>28-day windows:</b> each point summarizes the last 4 weeks and is updated once a "
        "week. That's why the full effect of a change takes about 4 weeks to show up."
    ),
    "idx.read.lower": (
        "<b>Lower is better</b> for every metric. In the reports, ▼ means improvement and ▲ "
        "means regression."
    ),
    "idx.read.devices": (
        "<b>Mobile and desktop</b> are analyzed separately, because the experience is usually "
        "quite different."
    ),
    "idx.pages": "Monitored pages",
    "idx.reports": "Reports",
    "idx.card.generated": "Generated on {when}",
    "idx.card.cwv": "Core Web Vitals passing: <b>{value}</b>",
    "idx.card.alerts": "Alerts: {value}",
    "idx.card.cmp_status": "CWV passing: <b>{before} → {after}</b> of {total}",
    "idx.card.cmp_waiting": "After: waiting for data",
    "idx.card.cmp_expected": " (period through {end})",
    "idx.card.cmp_before": "Before through {end}",
    "idx.demo.title": "Demo",
    "idx.demo.meta": "Synthetic data",
    "idx.demo.text": "Example of every insight type.",
    "idx.history": "Report history",
    "idx.col.date": "Date",
    "idx.col.cwv": "CWV passing",
    "idx.empty": "No reports yet. Run <code>crux-analytics run</code>.",
    "idx.of": "{passed} of {total}",
    "idx.critical": "{n} critical",
    "idx.high": "{n} high",
    "idx.no_alerts": "no critical or high",
    "cli.description": "Core Web Vitals analysis via the CrUX History API.",
    "cli.help.config": "configuration file",
    "cli.help.fetch": "download the history and freeze the baseline on the first run",
    "cli.help.report": "generate the HTML report + JSON insights",
    "cli.help.run": "fetch + report + compare (for cron)",
    "cli.help.baseline": "show or re-freeze the baseline",
    "cli.help.compare": "Before × After page for a change",
    "cli.help.event": "event label (default: the most recent in the config)",
    "cli.help.before": "end of the before window (YYYY-MM-DD)",
    "cli.help.after": "end of the after window (YYYY-MM-DD)",
    "cli.help.out": "output folder",
    "cli.help.demo": "sample report with synthetic data",
    "cli.warning": "  warning: {msg}",
    "cli.error": "  error: {msg}",
    "cli.fetched": {
        "one": "{target} [{ff}]: {periods} periods received, {n} new record",
        "other": "{target} [{ff}]: {periods} periods received, {n} new records",
    },
    "cli.frozen": "  baseline frozen: {count} periods ({start} → {end})",
    "cli.summary": "Core Web Vitals {status}",
    "cli.cwv.pass": "passing",
    "cli.cwv.fail": "failing",
    "cli.cwv.none": "no data",
    "cli.no_data": "No data in the database. Run `crux-analytics fetch` first.",
    "cli.report": "Report: {path}",
    "cli.home": "Home:   {path}",
    "cli.event_missing": "Event not found in config: {label!r}",
    "cli.need_event": "Add an [[events]] entry to config.toml or pass --before (and optionally --after).",
    "cli.compare_failed": "Could not build the comparison: {msg}",
    "cli.cmp.before": "  before: {start} → {end}",
    "cli.cmp.before_none": "  before: —",
    "cli.cmp.after": "  after:  {start} → {end}",
    "cli.cmp.after_waiting": "  after:  waiting (first full period ends on {end})",
    "cli.page": "Page: {path}",
    "cli.no_series": "No series found.",
    "cli.baseline.frozen": "frozen",
    "cli.baseline.current": "current",
    "cli.baseline.line": "{target} [{ff}] {state} baseline: {count} periods, {start} → {end}",
    "cli.baseline.none": "{target} [{ff}]: no baseline",
    "cli.demo": "Demo report (synthetic data): {path}",
    "cli.config_error": "Configuration error: {msg}",
    "cfg.no_key": (
        "Set the {name} environment variable to your CrUX API key, or create a .env file next "
        "to config.toml with the line {name}=your-key"
    ),
    "cfg.dotenv": "Invalid line in {path}: use the NAME=value format.",
    "cfg.missing": "Configuration file not found: {path}",
    "cfg.no_targets": "Provide at least one origin in [crux].origins or one URL in [crux].urls.",
    "cfg.bad_target": "Invalid address (must start with http:// or https://): {target}",
    "cfg.origin_path": (
        "An origin can't have a path: {origin}. To monitor a specific page, put it in "
        "[crux].urls."
    ),
    "cfg.form_factors": "Invalid form_factors: {invalid}. Use {valid}.",
    "cfg.period_count": "period_count must be between 1 and 40.",
    "cfg.event_date": "Invalid date in [[events]]: {value!r} (use YYYY-MM-DD).",
    "cfg.event_label": "Event on {date} has no label.",
    "cfg.compare_dates": "[compare] needs start and end in YYYY-MM-DD format.",
    "cfg.compare_order": "[compare] end must be on or after start.",
    "api.not_found": "No CrUX data for {target} ({ff}).",
    "api.http": "HTTP {code} querying {target}: {detail}",
    "api.network": "Network error querying {target}: {reason}",
    "api.retries": "Maximum number of retries exceeded.",
}


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def t(key: str, **kwargs: object) -> str:
    """Message text for ``key``, formatted with ``kwargs``.

    Plural entries pick their form from ``n`` (``one`` when ``n == 1``).
    """
    entry = MESSAGES[key]
    if isinstance(entry, dict):
        entry = entry["one" if kwargs.get("n") == 1 else "other"]
    return entry.format(**kwargs) if kwargs else entry


def num(value: float, decimals: int = 0) -> str:
    """Number with a fixed number of decimals."""
    return f"{value:.{decimals}f}"


def fmt_date(value: date) -> str:
    """Short date, e.g. 11/28/2026."""
    return f"{value.month:02d}/{value.day:02d}/{value.year}"


def fmt_datetime(value: datetime) -> str:
    """Date and time, e.g. 11/28/2026 2:05 PM."""
    hour = value.hour % 12 or 12
    return f"{fmt_date(value)} {hour}:{value:%M} {'AM' if value.hour < 12 else 'PM'}"


def fmt_month(value: date) -> str:
    """Axis month label, e.g. Nov '26."""
    return f"{MONTHS[value.month - 1]} '{value.year % 100:02d}"
