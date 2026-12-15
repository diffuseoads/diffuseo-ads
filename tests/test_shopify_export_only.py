import os
import unittest
from unittest.mock import Mock, patch

import ai
import billing
import connectors
import google_ads
import legal
import meta_ads


SHOP = 'diffuseo-ads-test.myshopify.com'


class ShopifyExportOnly(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {'SHOPIFY_EXPORT_ONLY': '1', 'GOOGLE_REVIEW_SHOP': SHOP})
        env.start()
        self.addCleanup(env.stop)

    def test_existing_connections_are_hidden_and_not_loaded(self):
        with patch.object(connectors.store, 'get_connection') as get_connection:
            payload = connectors.status_payload(SHOP)
        self.assertTrue(payload['export_only'])
        self.assertFalse(payload['google_review'])
        self.assertEqual([row['id'] for row in payload['providers']], ['google', 'tiktok'])
        self.assertTrue(all(not row['configured'] and not row['connected'] for row in payload['providers']))
        get_connection.assert_not_called()

    def test_publication_requires_a_different_release_mode(self):
        for module, endpoint in ((meta_ads, '/api/campaigns'), (google_ads, '/api/campaigns/google')):
            with self.subTest(endpoint=endpoint):
                handler = Mock(path=endpoint, headers={})
                with patch.object(module, 'authenticate', return_value=(SHOP, 'session')), \
                     patch.object(module.cfg, 'origin_ok', return_value=True):
                    self.assertTrue(module.route(handler, 'POST'))
                self.assertEqual(handler.error_json.call_args.args[0], 404)

    def test_ai_plan_and_budget_use_only_export_channels(self):
        with patch.object(ai, 'llm_json', return_value=None), \
             patch.object(ai, 'audience_signals', return_value={}):
            plan = ai.autopilot(SHOP, {'product': {'name':'Diffuséo Ads'}, 'budget': 30})
            spread = ai.budget(SHOP, {'budget': 30, 'channels':['Facebook', 'Instagram']})
        self.assertTrue(plan['copy']['channels'])
        self.assertLessEqual(set(plan['copy']['channels']), {'Google Search', 'TikTok'})
        self.assertEqual({row['channel'] for row in spread['allocation']}, {'Google Search', 'TikTok'})
        self.assertNotIn('Meta', ' '.join(plan['steps']))

    def test_paid_plans_keep_prices_without_ad_connection_claims(self):
        offers = billing.public_plan_catalog()['plans']
        self.assertEqual([offer['monthly'] for offer in offers], [19, 49, 99])
        self.assertFalse(any('régies publicitaires' in feature for offer in offers for feature in offer['features']))
        self.assertNotIn('5 ad platforms', legal.render('pricing', 'en'))
