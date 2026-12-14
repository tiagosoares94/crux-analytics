import unittest
from datetime import timedelta

from crux_analytics.compare import build_scenario
from crux_analytics.compare_report import compare_payload, render_compare
from crux_analytics.models import Event
from tests.helpers import make_series

O = "https://x.test/br/"


def series(values_lcp, values_inp=None, values_cls=None, ff="PHONE"):
    n = len(values_lcp)
    return (
        make_series("lcp", values_lcp, ff, O)
        + make_series("inp", values_inp or [150] * n, ff, O)
        + make_series("cls", values_cls or [0.05] * n, ff, O)
    )


class ScenarioTest(unittest.TestCase):
    def test_event_uses_last_window_before_and_first_full_after(self):
        data = series([3000] * 10 + [2800, 2500, 2300, 2100, 2000, 2000])
        lcp = [p for p in data if p.metric == "lcp"]
        event = Event(lcp[9].last_date + timedelta(days=1), "Cache")
        s = build_scenario({(O, "PHONE"): data}, event=event)
        self.assertEqual(s.before_end, lcp[9].last_date)
        # Primeira janela inteira depois do evento começa após a data do evento.
        self.assertGreater(s.after_window[0], event.date)
        c = s.comparisons[0]
        self.assertEqual(c.changes["lcp"].direction, "better")
        self.assertAlmostEqual(c.changes["lcp"].pct, -33.33, places=1)
        self.assertFalse(c.cwv("before"))
        self.assertTrue(c.cwv("after"))
        self.assertEqual(c.changes["inp"].direction, "stable")

    def test_pending_after(self):
        data = series([3000] * 8)
        event = Event(data[7].last_date + timedelta(days=3), "Cache")
        s = build_scenario({(O, "PHONE"): data}, event=event)
        self.assertTrue(s.pending)
        self.assertGreater(s.expected_after_end - timedelta(days=27), event.date)
        html = render_compare(s)
        self.assertIn("aguardando dados", html)
        self.assertIsNone(compare_payload(s)["after_window"][0] if compare_payload(s)["after_window"] else None)

    def test_explicit_dates_and_cls_absolute(self):
        data = series([2000] * 10, values_cls=[0.1] * 5 + [0.0] * 5)
        ends = sorted({p.last_date for p in data})
        s = build_scenario({(O, "PHONE"): data}, before=ends[2], after=ends[-1])
        cls = s.comparisons[0].changes["cls"]
        self.assertEqual(cls.direction, "better")
        self.assertIn("−0,10", render_compare(s))

    def test_invalid_inputs(self):
        data = series([2000] * 5)
        ends = sorted({p.last_date for p in data})
        with self.assertRaises(ValueError):
            build_scenario({(O, "PHONE"): data})
        with self.assertRaises(ValueError):
            build_scenario({(O, "PHONE"): data}, before=ends[-1], after=ends[0])


class SpanTest(unittest.TestCase):
    def test_span_uses_window_before_first_and_after_last_change(self):
        data = series([3000] * 20)
        ends = sorted({p.last_date for p in data})
        start, end = ends[5] + timedelta(days=2), ends[7] + timedelta(days=2)
        s = build_scenario({(O, "PHONE"): data}, span=(start, end), label="Cache + reset")
        self.assertEqual(s.before_end, ends[5])
        self.assertGreater(s.after_window[0], end)
        self.assertIn("Cache + reset (", s.label)
        self.assertIn(" – ", s.label)

    def test_span_pending_uses_last_change_for_expected_date(self):
        data = series([3000] * 6)
        ends = sorted({p.last_date for p in data})
        start, end = ends[-1] + timedelta(days=3), ends[-1] + timedelta(days=10)
        s = build_scenario({(O, "PHONE"): data}, span=(start, end))
        self.assertTrue(s.pending)
        self.assertGreater(s.expected_after_end - timedelta(days=27), end)
