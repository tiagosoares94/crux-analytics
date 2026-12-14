import unittest


class PrintTest(unittest.TestCase):
    def test_pages_have_print_button_and_print_css(self):
        from crux_analytics.analysis import analyze_series
        from crux_analytics.config import AnalysisConfig
        from crux_analytics.report import render_report
        from tests.helpers import make_series

        a = analyze_series("https://x.test", "PHONE", make_series("lcp", [2000] * 5), None, AnalysisConfig())
        html = render_report([a])
        self.assertIn("data-print", html)
        self.assertIn("@media print", html)
        self.assertIn('class="print-only"', html)
