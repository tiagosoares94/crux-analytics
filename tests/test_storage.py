import unittest

from crux_analytics.storage import Store
from tests.helpers import make_series


class StoreTest(unittest.TestCase):
    def test_upsert_counts_new_and_roundtrips(self):
        with Store(":memory:") as store:
            series = make_series("lcp", [2000, 2100, None])
            self.assertEqual(store.upsert_periods(series), 3)
            self.assertEqual(store.upsert_periods(series), 0)
            self.assertEqual(store.get_periods("https://x.test", "PHONE"), series)
            self.assertEqual(store.list_series(), [("https://x.test", "PHONE")])

    def test_freeze_baseline_covers_stored_periods(self):
        with Store(":memory:") as store:
            self.assertIsNone(store.freeze_baseline("https://x.test", "PHONE"))
            series = make_series("lcp", [2000] * 5)
            store.upsert_periods(series)
            b = store.freeze_baseline("https://x.test", "PHONE")
            self.assertEqual(b.period_count, 5)
            self.assertEqual(b.end_date, series[-1].last_date)
            self.assertEqual(store.get_baseline("https://x.test", "PHONE"), b)
            self.assertIsNone(store.get_baseline("https://x.test", "DESKTOP"))
