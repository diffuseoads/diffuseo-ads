"""Public prices must be visible without leaking Shopify billing state or enabling purchases."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

billing = None  # import différé pour ne pas initialiser app_config avant les tests Shopify


class BillingHandler:
    def __init__(self, path, *, origin=None):
        self.path=path
        self.headers={'Content-Length':'2'}
        if origin:
            self.headers['Origin']=origin
        self.response=None

    def reply(self,status,body,mime,headers=None):
        self.response=(status,json.loads(body))

    def error_json(self,status,message):
        self.response=(status,{'error':message})


class PublicBillingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global billing
        import billing as module
        billing = module

    def test_public_catalog_contains_only_offers(self):
        catalog=billing.public_plan_catalog()
        self.assertEqual([x['id'] for x in catalog['plans']],['starter','pro','business'])
        self.assertEqual([x['monthly'] for x in catalog['plans']],[19,49,99])
        self.assertEqual(catalog['annual_discount'],17)
        self.assertEqual(catalog['currency'],'USD')
        for key in ('shop','subscription_id','status','test','period_end','limits','trial_ends','plan'):
            self.assertNotIn(key,catalog)
        for plan in catalog['plans']:
            self.assertNotIn('subscription_id',plan)
            self.assertNotIn('active',plan)

    def test_public_get_works_without_shopify_token_and_without_database(self):
        handler=BillingHandler('/api/billing/plans')
        with patch('shopify_catalog.authenticate',side_effect=AssertionError('authentication must not run')), \
             patch.object(billing,'ensure_synced',side_effect=AssertionError('no Shopify call')):
            self.assertTrue(billing.route(handler,'GET'))
        self.assertEqual(handler.response[0],200)
        self.assertEqual(len(handler.response[1]['plans']),3)

    def test_private_status_requires_shopify_session(self):
        handler=BillingHandler('/api/billing')
        with patch('shopify_catalog.authenticate',return_value=(None,None)):
            self.assertTrue(billing.route(handler,'GET'))
        self.assertEqual(handler.response[0],401)

    def test_subscription_post_requires_shopify_session(self):
        handler=BillingHandler('/api/billing/subscribe',origin=billing.cfg.BASE_URL)
        with patch('shopify_catalog.authenticate',return_value=(None,None)), \
             patch.object(billing,'subscribe',side_effect=AssertionError('must not charge')):
            self.assertTrue(billing.route(handler,'POST'))
        self.assertEqual(handler.response[0],401)

    def test_public_catalog_is_read_only(self):
        handler=BillingHandler('/api/billing/plans',origin=billing.cfg.BASE_URL)
        with patch('shopify_catalog.authenticate',return_value=(None,None)):
            self.assertTrue(billing.route(handler,'POST'))
        self.assertEqual(handler.response[0],401)

    def test_frontend_fallback_is_read_only(self):
        html=Path('index.html').read_text(encoding='utf-8')
        self.assertIn("fetch('/api/billing/plans'",html)
        self.assertIn('if(response.status===401)',html)
        self.assertIn('billing.preview=true;',html)
        self.assertIn('button.disabled=current||billing.busy||billing.preview;',html)
        self.assertIn('if(!billing.data||billing.busy||billing.preview)return;',html)
        self.assertIn('https://admin.shopify.com/',html)


if __name__=='__main__':
    unittest.main()
