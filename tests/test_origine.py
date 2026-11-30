import unittest
import app_config as cfg


class OrigineTest(unittest.TestCase):
    def test_origines(self):
        self.assertTrue(cfg.origin_ok({}))
        self.assertTrue(cfg.origin_ok({'Origin': cfg.BASE_URL}))
        self.assertTrue(cfg.origin_ok({'Origin': 'https://app.exemple.com', 'Host': 'app.exemple.com'}))
        self.assertFalse(cfg.origin_ok({'Origin': 'https://pirate.example', 'Host': 'app.exemple.com'}))
        self.assertFalse(cfg.origin_ok({'Origin': 'https://pirate.example'}))


if __name__ == '__main__':
    unittest.main()
