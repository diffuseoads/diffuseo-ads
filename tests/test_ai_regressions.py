"""Régressions : quotas IA concurrents et entrées de budget invalides."""
import sqlite3
import threading
import unittest
from unittest.mock import patch

import ai


class AIRegressionTests(unittest.TestCase):
    def setUp(self):
        self.database = sqlite3.connect(':memory:', check_same_thread=False)
        self.lock = threading.RLock()
        self.store_patches = [
            patch.object(ai.store, '_db', self.database),
            patch.object(ai.store, '_lock', self.lock),
        ]
        for item in self.store_patches:
            item.start()
        self.addCleanup(self.database.close)
        for item in self.store_patches:
            self.addCleanup(item.stop)
        with ai._lock:
            ai._calls.clear()
        ai._ensure_table()

    def test_quota_concurrent_calls_never_exceeds_limit(self):
        with patch.dict(ai.QUOTA, {'starter': 5}):
            barrier = threading.Barrier(12)
            accepted = []
            guard = threading.Lock()

            def worker():
                barrier.wait()
                try:
                    ai.consume('concurrent.myshopify.com', 'starter', now=1_700_000_000)
                    ok = True
                except ai.AIError as error:
                    self.assertEqual(error.status, 402)
                    ok = False
                with guard:
                    accepted.append(ok)

            threads = [threading.Thread(target=worker) for _ in range(12)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=5)
                self.assertFalse(thread.is_alive())
            self.assertEqual(sum(accepted), 5)
            self.assertEqual(ai.usage('concurrent.myshopify.com', 'starter', now=1_700_000_000)['used'], 5)

    def test_denied_quota_does_not_consume_minute_rate(self):
        with patch.dict(ai.QUOTA, {'starter': 0}):
            for _ in range(20):
                with self.assertRaises(ai.AIError) as error:
                    ai.consume('denied.myshopify.com', 'starter', now=1_700_000_000)
                self.assertEqual(error.exception.status, 402)

    def test_budget_rejects_nonfinite_or_malformed_performance(self):
        with patch.object(ai, 'llm_json', return_value=None), patch.object(ai, 'real_performance', return_value=[]):
            for value in ('NaN', 'Infinity', '-Infinity', 'oops'):
                with self.subTest(budget=value), self.assertRaises(ai.AIError):
                    ai.budget('shop', {'budget': value})
            for value in ('oops', 'NaN', 'Infinity', '-1', {}, []):
                with self.subTest(performance=value), self.assertRaises(ai.AIError):
                    ai.budget('shop', {'budget': 20, 'performance': [
                        {'channel': 'Facebook', 'spend': value}]})
            with self.assertRaises(ai.AIError):
                ai.budget('shop', {'budget': 20, 'channels': 'Facebook'})

    def test_budget_deduplicates_channels(self):
        with patch.object(ai, 'llm_json', return_value=None), patch.object(ai, 'real_performance', return_value=[]):
            result = ai.budget('shop', {'budget': 30, 'channels': ['Facebook', 'Facebook', 'Instagram']})
        self.assertEqual([r['channel'] for r in result['allocation']], ['Facebook', 'Instagram'])
        self.assertEqual(sum(r['percent'] for r in result['allocation']), 100)


if __name__ == '__main__':
    unittest.main()
