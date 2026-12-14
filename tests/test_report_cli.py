import json
import tempfile
import unittest
from pathlib import Path

from crux_analytics.analysis import analyze_series
from crux_analytics.cli import main
from crux_analytics.config import AnalysisConfig, ConfigError, load_config
from crux_analytics.report import render_report
from tests.helpers import make_series


class ReportTest(unittest.TestCase):
    def test_renders_and_escapes(self):
        periods = make_series("lcp", [2000] * 40 + [2800], origin="https://a.test/<x>")
        a = analyze_series("https://a.test/<x>", "PHONE", periods, None, AnalysisConfig())
        html = render_report([a])
        self.assertIn("<svg", html)
        self.assertIn("&lt;x&gt;", html)
        self.assertNotIn("<x>", html)


class CliTest(unittest.TestCase):
    def test_demo_writes_html_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(main(["demo", "-o", tmp]), 0)
            data = json.loads((Path(tmp) / "demo.json").read_text())
            self.assertEqual({d["form_factor"] for d in data}, {"PHONE", "DESKTOP"})
            self.assertTrue((Path(tmp) / "demo.html").read_text().startswith("<!doctype html>"))

    def test_config_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.toml"
            cfg.write_text('[crux]\norigins = ["www.sem-esquema.com"]\n')
            with self.assertRaises(ConfigError):
                load_config(cfg)
            cfg.write_text('[crux]\norigins = ["https://a.test/"]\nform_factors = ["phone"]\n')
            loaded = load_config(cfg)
            self.assertEqual(loaded.origins, ("https://a.test",))
            self.assertEqual(loaded.form_factors, ("PHONE",))
            cfg.write_text('[crux]\norigins = ["https://a.test/br/"]\n')
            with self.assertRaises(ConfigError):
                load_config(cfg)
            cfg.write_text(
                '[crux]\norigins = ["https://a.test"]\nurls = ["https://a.test/br/"]\n'
            )
            self.assertEqual(
                load_config(cfg).targets(),
                [("https://a.test", "origin"), ("https://a.test/br/", "url")],
            )
            self.assertEqual(loaded.database, Path(tmp).resolve() / "data/crux.sqlite")

    def test_fetch_without_key_is_config_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.toml"
            cfg.write_text('[crux]\norigins = ["https://a.test"]\napi_key_env = "NOPE_KEY_X"\n')
            self.assertEqual(main(["-c", str(cfg), "fetch"]), 2)

    def test_report_without_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.toml"
            cfg.write_text('[crux]\norigins = ["https://a.test"]\n')
            self.assertEqual(main(["-c", str(cfg), "report"]), 1)


class EventConfigTest(unittest.TestCase):
    def test_events_parsed_and_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.toml"
            cfg.write_text(
                '[crux]\norigins = ["https://a.test"]\n'
                '[[events]]\ndate = 2026-09-29\nlabel = "Cache"\n'
                '[[events]]\ndate = "2026-01-02"\nlabel = "Deploy"\n'
            )
            events = load_config(cfg).events
            self.assertEqual([e.label for e in events], ["Deploy", "Cache"])
            cfg.write_text('[crux]\norigins = ["https://a.test"]\n[[events]]\ndate = "ontem"\nlabel = "x"\n')
            with self.assertRaises(ConfigError):
                load_config(cfg)


class IndexTest(unittest.TestCase):
    def test_index_lists_reports_and_nav_marks_active(self):
        from crux_analytics.index_page import render_nav, write_index

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "crux-2026-09-29.html").write_text("x")
            (out / "crux-2026-09-29.json").write_text(
                json.dumps([{"cwv_pass": True, "insights": [{"severity": "critical"}]},
                            {"cwv_pass": False, "insights": []}])
            )
            (out / "crux-2026-10-06.html").write_text("x")
            html = write_index(out).read_text()
            self.assertIn('href="crux-2026-09-29.html"', html)
            table = html[html.index("Histórico de relatórios"):]
            self.assertLess(table.index("06/10/2026"), table.index("29/09/2026"))
            self.assertIn("1 de 2", html)
            self.assertIn("1 crítico(s)", html)
        self.assertIn('href="antes-depois.html" aria-current="page"', render_nav("compare"))
