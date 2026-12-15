import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import google_ads


SHOP = 'diffuseo-ads-test.myshopify.com'
ACCOUNT = '1234567890'
REQUEST = {
    'name': "Planche d'hiver", 'budget_cents': 500, 'countries': ['FR'],
    'non_political': True, 'link': 'https://example.com/products/snowboard',
    'headlines': ['Snowboard Liquid', 'Explorez la collection', 'Voir la fiche produit'],
    'descriptions': ['Consultez la description.', 'Découvrez cette planche de snowboard.'],
    'keyword': 'planche de snowboard',
}


class GoogleAdsReview(unittest.TestCase):
    def test_build_validate_create_and_read_back(self):
        confirmed = {'id': '456789', 'name': 'Campagne de test', 'status': 'PAUSED'}
        with patch.object(google_ads, 'connection_for_test', return_value=(ACCOUNT, '', 'test-token')), \
             patch.object(google_ads, 'lookup_campaign', side_effect=[None, confirmed]), \
             patch.object(google_ads, 'countries_to_targets', return_value=['geoTargetConstants/2250']), \
             patch.object(google_ads, 'call') as call, \
             patch.object(google_ads.store, 'save_campaign') as save:
            result = google_ads.create_campaign(SHOP, REQUEST)
        self.assertEqual(result['campaign_id'], '456789')
        self.assertEqual(result['status'], 'PAUSED')
        self.assertTrue(result['test_account'])
        self.assertEqual(call.call_count, 2)
        validation, creation = [attempt.args[-1] for attempt in call.call_args_list]
        self.assertTrue(validation['validateOnly'])
        self.assertNotIn('validateOnly', creation)
        self.assertEqual(creation, {key: value for key, value in validation.items() if key != 'validateOnly'})
        self.assertIs(creation['partialFailure'], False)
        parts = creation['mutateOperations']
        self.assertEqual(parts[0]['campaignBudgetOperation']['create']['amountMicros'], '5000000')
        self.assertEqual(parts[1]['campaignOperation']['create']['status'], 'PAUSED')
        self.assertEqual(parts[-1]['adGroupAdOperation']['create']['status'], 'PAUSED')
        self.assertEqual(parts[-1]['adGroupAdOperation']['create']['ad']['finalUrls'], [REQUEST['link']])
        save.assert_called_once_with(SHOP, result)

    def test_reuses_previously_created_campaign(self):
        confirmed = {'id': '456789', 'name': 'Campagne trouvée', 'status': 'PAUSED'}
        with patch.object(google_ads, 'connection_for_test', return_value=(ACCOUNT, '', 'test-token')), \
             patch.object(google_ads, 'lookup_campaign', return_value=confirmed), \
             patch.object(google_ads, 'call') as call, patch.object(google_ads.store, 'save_campaign'):
            self.assertEqual(google_ads.create_campaign(SHOP, REQUEST)['campaign_id'], confirmed['id'])
        call.assert_not_called()

    def test_recovers_campaign_if_write_response_is_lost(self):
        confirmed = {'id': '456789', 'name': 'Campagne trouvée', 'status': 'PAUSED'}
        with patch.object(google_ads, 'connection_for_test', return_value=(ACCOUNT, '', 'test-token')), \
             patch.object(google_ads, 'lookup_campaign', side_effect=[None, confirmed]), \
             patch.object(google_ads, 'countries_to_targets', return_value=['geoTargetConstants/2250']), \
             patch.object(google_ads, 'call', side_effect=[{}, TimeoutError]) as call, \
             patch.object(google_ads.store, 'save_campaign'):
            self.assertEqual(google_ads.create_campaign(SHOP, REQUEST)['campaign_id'], confirmed['id'])
        self.assertEqual(call.call_count, 2)

    def test_refuses_production_even_if_account_has_valid_access(self):
        connection = {'access_token': 'test-token', 'selected': ACCOUNT, 'status': 'ok'}
        customer = {'id': ACCOUNT, 'testAccount': False, 'currencyCode': 'EUR'}
        with patch.object(google_ads.connectors, 'configured', return_value=True), \
             patch.object(google_ads.cfg, 'secret', return_value='developer-test-token'), \
             patch.object(google_ads, 'account_settings', return_value=(connection, ACCOUNT, '')), \
             patch.object(google_ads.connectors, 'valid_token', return_value='test-token'), \
             patch.object(google_ads, 'search', return_value=[{'customer': customer}]), \
             patch.object(google_ads, 'call') as call:
            with self.assertRaises(google_ads.GoogleError) as result:
                google_ads.create_campaign(SHOP, REQUEST)
        self.assertEqual(result.exception.status, 403)
        call.assert_not_called()

    def test_lookup_escapes_merchant_text(self):
        with patch.object(google_ads, 'search', return_value=[]) as search:
            self.assertIsNone(google_ads.lookup_campaign(ACCOUNT, '', 'test-token', "Planche d'hiver"))
        self.assertIn("Planche d\\'hiver", search.call_args.args[-1])

    def test_validates_inputs_and_mandatory_declaration(self):
        for invalid in ({'non_political': False}, {'budget_cents': True}, {'countries': ['FR\'']},
                        {'headlines': ['a', 'A', 'b']}, {'link': 'https://user@example.com/product'}):
            with self.subTest(invalid=invalid), self.assertRaises(google_ads.GoogleError):
                google_ads.validate({**REQUEST, **invalid})

    def test_google_rest_headers_and_json(self):
        with patch.object(google_ads.cfg, 'secret', return_value='dev'), \
             patch.object(google_ads.connectors, 'request_json') as send:
            google_ads.call(ACCOUNT, '9876543210', 'oauth', 'mutate', {'validateOnly': True})
        url, data, headers, method = send.call_args.args
        self.assertTrue(url.endswith(f'/customers/{ACCOUNT}/googleAds:mutate'))
        self.assertEqual(method, 'POST')
        self.assertEqual(json.loads(data), {'validateOnly': True})
        self.assertEqual(headers['login-customer-id'], '9876543210')
        self.assertEqual(headers['developer-token'], 'dev')


if __name__ == '__main__':
    unittest.main()
