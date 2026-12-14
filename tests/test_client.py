import io
import json
import unittest
import urllib.error
from datetime import date

from crux_analytics.client import CruxError, CruxNotFoundError, fetch_history, parse_history

PAYLOAD = {
    "record": {
        "key": {"origin": "https://x.test", "formFactor": "PHONE"},
        "metrics": {
            "largest_contentful_paint": {
                "histogramTimeseries": [
                    {"start": 0, "end": 2500, "densities": [0.8, 0.7]},
                    {"start": 2500, "end": 4000, "densities": [0.15, 0.2]},
                    {"start": 4000, "densities": [0.05, 0.1]},
                ],
                "percentilesTimeseries": {"p75s": [2100, None]},
            },
            "cumulative_layout_shift": {
                "histogramTimeseries": [
                    {"densities": ["NaN", 0.9]},
                    {"densities": ["NaN", 0.05]},
                    {"densities": ["NaN", 0.05]},
                ],
                "percentilesTimeseries": {"p75s": ["NaN", "0.05"]},
            },
            "navigation_types": {"fractionTimeseries": {}},
        },
        "collectionPeriods": [
            {"firstDate": {"year": 2026, "month": 8, "day": 2},
             "lastDate": {"year": 2026, "month": 8, "day": 29}},
            {"firstDate": {"year": 2026, "month": 8, "day": 9},
             "lastDate": {"year": 2026, "month": 9, "day": 5}},
        ],
    }
}


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("u", code, "err", {}, io.BytesIO(b'{"error":"x"}'))


class ParseTest(unittest.TestCase):
    def test_parses_known_metrics_and_handles_missing(self):
        periods = parse_history(PAYLOAD, "https://x.test", "PHONE")
        self.assertEqual(len(periods), 4)  # navigation_types ignorado
        lcp = [p for p in periods if p.metric == "lcp"]
        self.assertEqual(lcp[0].p75, 2100)
        self.assertEqual(lcp[0].good, 0.8)
        self.assertIsNone(lcp[1].p75)
        self.assertEqual(lcp[1].last_date, date(2026, 9, 5))
        cls = [p for p in periods if p.metric == "cls"]
        self.assertIsNone(cls[0].p75)
        self.assertIsNone(cls[0].good)
        self.assertEqual(cls[1].p75, 0.05)


class FetchTest(unittest.TestCase):
    def test_sends_body_and_omits_form_factor_for_all(self):
        seen = {}

        def opener(req, timeout):
            seen["body"] = json.loads(req.data)
            seen["url"] = req.full_url
            return FakeResponse(json.dumps(PAYLOAD).encode())

        fetch_history("https://x.test", "ALL", "KEY", 40, opener=opener)
        self.assertEqual(seen["body"], {"origin": "https://x.test", "collectionPeriodCount": 40})
        self.assertIn("key=KEY", seen["url"])

    def test_url_kind_sends_url_field(self):
        seen = {}

        def opener(req, timeout):
            seen["body"] = json.loads(req.data)
            return FakeResponse(json.dumps(PAYLOAD).encode())

        fetch_history("https://x.test/br/", "PHONE", "K", kind="url", opener=opener)
        self.assertEqual(seen["body"]["url"], "https://x.test/br/")
        self.assertNotIn("origin", seen["body"])

    def test_retries_on_429_then_succeeds(self):
        calls = []

        def opener(req, timeout):
            calls.append(1)
            if len(calls) < 3:
                raise http_error(429)
            return FakeResponse(json.dumps(PAYLOAD).encode())

        sleeps = []
        periods = fetch_history("https://x.test", "PHONE", "K", opener=opener, sleep=sleeps.append)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [1, 2])
        self.assertTrue(periods)

    def test_404_raises_not_found(self):
        def opener(req, timeout):
            raise http_error(404)

        with self.assertRaises(CruxNotFoundError):
            fetch_history("https://x.test", "PHONE", "K", opener=opener)

    def test_403_raises_without_retry(self):
        calls = []

        def opener(req, timeout):
            calls.append(1)
            raise http_error(403)

        with self.assertRaises(CruxError):
            fetch_history("https://x.test", "PHONE", "K", opener=opener, sleep=lambda s: None)
        self.assertEqual(len(calls), 1)

    def test_network_error_after_retries(self):
        def opener(req, timeout):
            raise urllib.error.URLError("down")

        with self.assertRaises(CruxError):
            fetch_history("https://x.test", "PHONE", "K", opener=opener, sleep=lambda s: None)
