import unittest
from dataclasses import replace

from crux_analytics.analysis import (
    analyze_series,
    compare_form_factors,
    cwv_pass,
    theil_sen_slope,
)
from crux_analytics.config import AnalysisConfig
from crux_analytics.metrics import METRICS_BY_KEY
from crux_analytics.models import Baseline
from tests.helpers import make_series

CFG = AnalysisConfig()
O = "https://x.test"


def baseline_for(series, n):
    return Baseline(O, "PHONE", series[0].last_date, series[n - 1].last_date, n)


def titles(result):
    return [i.title for i in result.insights]


def noisy(base, n, amp=0.02):
    return [base * (1 + amp * ((i % 5) - 2) / 2) for i in range(n)]


class HelpersTest(unittest.TestCase):
    def test_theil_sen_ignores_outlier(self):
        pts = [(0, 0), (1, 1), (2, 2), (3, 30), (4, 4)]
        self.assertAlmostEqual(theil_sen_slope(pts), 1.0)
        self.assertIsNone(theil_sen_slope([(1, 1)]))

    def test_status_and_format(self):
        lcp = METRICS_BY_KEY["lcp"]
        self.assertEqual(lcp.status(2500), "good")
        self.assertEqual(lcp.status(2501), "ni")
        self.assertEqual(lcp.status(4001), "poor")
        self.assertIsNone(lcp.status(None))
        self.assertEqual(lcp.format(2750), "2.75 s")
        self.assertEqual(lcp.format(180), "180 ms")
        self.assertEqual(METRICS_BY_KEY["cls"].format(0.1), "0.10")
        self.assertEqual(lcp.format_delta(-300), "−300 ms")

    def test_cwv_pass(self):
        self.assertTrue(cwv_pass({"lcp": "good", "inp": "good", "cls": "good"}))
        self.assertFalse(cwv_pass({"lcp": "ni", "inp": "good", "cls": "good"}))
        self.assertIsNone(cwv_pass({"lcp": "good", "inp": None, "cls": "good"}))


class AnalyzeTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(analyze_series(O, "PHONE", [], None, CFG).mode, "empty")

    def test_threshold_crossing_and_cwv_fail(self):
        periods = (
            make_series("lcp", noisy(2200, 40) + [2600, 2700])
            + make_series("inp", noisy(150, 42))
            + make_series("cls", noisy(0.05, 42))
        )
        lcp = [p for p in periods if p.metric == "lcp"]
        r = analyze_series(O, "PHONE", periods, baseline_for(lcp, 40), CFG)
        self.assertEqual(r.mode, "monitoring")
        self.assertEqual(r.new_period_count, 2)
        self.assertEqual(r.insights[0].severity, "critical")
        self.assertIn("Core Web Vitals stopped passing", titles(r))
        self.assertIn("LCP dropped to “Needs improvement”", titles(r))
        self.assertFalse(r.cwv_pass_current)
        self.assertTrue(r.cwv_pass_ref)

    def test_regression_within_band_needs_to_beat_noise(self):
        lcp = make_series("lcp", noisy(1500, 40) + [1800])
        r = analyze_series(O, "PHONE", lcp, baseline_for(lcp, 40), CFG)
        found = [i for i in r.insights if i.metric == "lcp"]
        self.assertEqual(found[0].severity, "warning")
        self.assertIn("got 20% worse", found[0].title)

        # Same +20%, but the baseline is very noisy: no alert.
        wild = make_series("lcp", noisy(1500, 40, amp=0.6) + [1800])
        r2 = analyze_series(O, "PHONE", wild, baseline_for(wild, 40), CFG)
        self.assertFalse(any("worse than the baseline" in t for t in titles(r2)))

    def test_improvement(self):
        lcp = make_series("lcp", noisy(2000, 40) + [1600])
        r = analyze_series(O, "PHONE", lcp, baseline_for(lcp, 40), CFG)
        self.assertTrue(any(i.severity == "good" and "improved" in i.title for i in r.insights))

    def test_cls_change_reported_in_absolute_terms(self):
        cls = make_series("cls", [0.1] * 40 + [0.0])
        r = analyze_series(O, "PHONE", cls, baseline_for(cls, 40), CFG)
        self.assertIn("CLS improved 0.10 over the baseline", titles(r))

    def test_good_share_drop(self):
        lcp = make_series("lcp", [2000] * 41)
        last = lcp[-1]
        lcp[-1] = replace(last, good=0.7)
        r = analyze_series(O, "PHONE", lcp, baseline_for(lcp, 40), CFG)
        self.assertTrue(any("pp fewer good experiences" in t for t in titles(r)))

    def test_trend_projection(self):
        inp = make_series("inp", [150] * 34 + [150, 155, 160, 165, 170, 175, 180, 185])
        r = analyze_series(O, "PHONE", inp, baseline_for(inp, 40), CFG)
        s = r.summaries["inp"]
        self.assertAlmostEqual(s.trend_per_week, 5.0)
        self.assertAlmostEqual(s.weeks_to_threshold, 3.0)
        self.assertIn("INP trending worse", titles(r))

    def test_initial_mode_excludes_overlapping_windows(self):
        lcp = make_series("lcp", [2000] * 36 + [2000, 2400, 2400, 2400])
        r = analyze_series(O, "PHONE", lcp, None, CFG)
        self.assertEqual(r.mode, "initial")
        s = r.summaries["lcp"]
        # Reference ends before the current window starts (no overlap).
        self.assertLess(s.reference[-1].last_date, s.current.first_date)
        self.assertEqual(s.ref_median, 2000)
        self.assertAlmostEqual(s.delta_pct, 20.0)

    def test_missing_current_data(self):
        lcp = make_series("lcp", [2000] * 40 + [None])
        r = analyze_series(O, "PHONE", lcp, baseline_for(lcp, 40), CFG)
        self.assertIn("LCP: no data for the current period", titles(r))
        self.assertIn("No significant changes", titles(r))

    def test_stable(self):
        lcp = make_series("lcp", noisy(2000, 41))
        r = analyze_series(O, "PHONE", lcp, baseline_for(lcp, 40), CFG)
        self.assertEqual(titles(r), ["No significant changes"])

    def test_form_factor_gap(self):
        phone = make_series("lcp", [3000] * 10)
        desk = make_series("lcp", [1500] * 10, form_factor="DESKTOP")
        a = [
            analyze_series(O, "PHONE", phone, None, CFG),
            analyze_series(O, "DESKTOP", desk, None, CFG),
        ]
        found = compare_form_factors(a)
        self.assertEqual(len(found), 1)
        self.assertIn("2.0\u00d7", found[0].title)
        self.assertEqual(compare_form_factors(a[:1]), [])


class EventTest(unittest.TestCase):
    def test_next_full_window_end(self):
        from datetime import date

        from crux_analytics.analysis import next_full_window_end

        self.assertEqual(next_full_window_end(date(2026, 9, 26), date(2026, 9, 29)), date(2026, 10, 31))

    def test_event_after_last_period_waits(self):
        from datetime import timedelta

        from crux_analytics.models import Event

        lcp = make_series("lcp", [2000] * 10)
        ev = Event(lcp[-1].last_date + timedelta(days=3), "Cache enabled")
        r = analyze_series(O, "PHONE", lcp, None, CFG, (ev,))
        self.assertEqual(r.events, [ev])
        found = [i for i in r.insights if "Cache enabled" in i.title]
        self.assertIn("waiting for data", found[0].title)

    def test_event_effect_uses_non_overlapping_windows(self):
        from datetime import timedelta

        from crux_analytics.models import Event

        # 10 weeks at 1800 ms, then 6 weeks at 1200 ms.
        ttfb = make_series("ttfb", [1800] * 10 + [1500, 1350, 1250] + [1200] * 3)
        ev = Event(ttfb[9].last_date + timedelta(days=1), "Cache enabled")
        r = analyze_series(O, "PHONE", ttfb, None, CFG, (ev,))
        found = [i for i in r.insights if "Cache enabled" in i.title][0]
        self.assertEqual(found.severity, "good")
        self.assertIn("TTFB −33% (1.80 s → 1.20 s)", found.detail)

    def test_event_targets_filter(self):
        from datetime import date

        from crux_analytics.models import Event

        ev = Event(date(2026, 1, 1), "x", ("https://other.test",))
        r = analyze_series(O, "PHONE", make_series("lcp", [2000] * 5), None, CFG, (ev,))
        self.assertEqual(r.events, [])
