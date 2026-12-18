import unittest
from concurrent.futures import ThreadPoolExecutor

from askmydocs.auth import Actor
from askmydocs.limits import ProcessCounters, Rate, limits_for


class RateLimitTests(unittest.TestCase):
    def test_global_guest_budget_applies_to_new_sessions(self):
        counters = ProcessCounters()
        shared = Rate("all_guests", 60, 1)
        self.assertEqual(counters.take([shared, Rate("a", 60, 1)], now=4), 0)
        self.assertEqual(counters.take([shared, Rate("b", 60, 1)], now=4), 56)
        self.assertEqual(counters.take([Rate("b", 60, 1)], now=4), 0)
        self.assertEqual(counters.take([shared], now=60), 0)

    def test_concurrent_requests_cannot_overshoot_a_window(self):
        counters = ProcessCounters()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: counters.take([Rate("member", 60, 3)], now=0), range(10)))
        self.assertEqual(results.count(0), 3)

    def test_guest_cannot_request_an_ai_edit(self):
        with self.assertRaises(PermissionError):
            limits_for(Actor("guest", member=False), "draft")
