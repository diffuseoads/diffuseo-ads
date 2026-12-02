"""Vérifie les dates de campagne avant la publication Meta."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import meta_ads


class CampaignDateTests(unittest.TestCase):
    def setUp(self):
        self.tomorrow = datetime.now(timezone.utc).date() + timedelta(days=2)
        self.body = {
            'objective': 'traffic', 'page_id': '123456789', 'budget_cents': 1500,
            'countries': ['FR'], 'placements': ['facebook'],
            'link': 'https://example.com/product', 'title': 'Produit',
            'message': 'Découvrez le produit', 'beneficiary': 'Boutique',
            'image_data': 'placeholder', 'start_date': self.tomorrow.isoformat(),
            'end_date': (self.tomorrow + timedelta(days=5)).isoformat(),
        }

    def validate(self, **updates):
        with patch.object(meta_ads, 'decode_image', return_value=b'fakeimage'):
            return meta_ads.validate({**self.body, **updates})

    def test_valid_date_range_and_meta_schedule(self):
        result = self.validate()
        self.assertEqual(result['start_date'], self.body['start_date'])
        self.assertEqual(result['end_date'], self.body['end_date'])
        self.assertTrue(result['start_time'].endswith('00:00:00+0000'))
        self.assertTrue(result['end_time'].endswith('23:59:59+0000'))

    def test_missing_dates_rejected(self):
        for key in ('start_date', 'end_date'):
            body = self.body.copy()
            del body[key]
            with self.subTest(key=key), patch.object(meta_ads, 'decode_image', return_value=b'fakeimage'):
                with self.assertRaises(meta_ads.MetaError):
                    meta_ads.validate(body)

    def test_invalid_calendar_and_order_rejected(self):
        cases = [
            {'start_date': '2026-02-30'},
            {'end_date': '2026-02-30'},
            {'start_date': '01/01/2027'},
            {'end_date': (self.tomorrow-timedelta(days=1)).isoformat()},
            {'start_date': datetime.now(timezone.utc).date().isoformat()},
            {'end_date': (self.tomorrow+timedelta(days=366)).isoformat()},
        ]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(meta_ads.MetaError):
                self.validate(**change)


if __name__ == '__main__':
    unittest.main()
