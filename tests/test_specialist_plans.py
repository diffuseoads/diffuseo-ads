"""Specialist Shopify plans: safe rollout, currency, access, and no paid AI calls."""
import io
import json
import os
import unittest
from unittest.mock import patch, Mock


class Handler:
    def __init__(self, path, body=None):
        import app_config as cfg
        self.path = path
        data = json.dumps(body or {}).encode()
        self.headers = {'Content-Length': str(len(data)), 'Origin': cfg.BASE_URL}
        self.rfile = io.BytesIO(data)
        self.response = None

    def reply(self, status, body, mime, headers=None):
        self.response = status, json.loads(body)

    def error_json(self, status, message):
        self.response = status, {'error': message}


class SpecialistPlansTests(unittest.TestCase):
    SHOP = 'specialist-test.myshopify.com'

    def setUp(self):
        import billing
        self.billing = billing
        patcher = patch.dict(os.environ, {'ADS_SPECIALIST_PLANS': '1', 'ADS_SPECIALIST_TEST_SHOP': ''})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_catalogue_and_legacy_prices(self):
        b = self.billing
        catalogue = b.public_plan_catalog()['plans']
        self.assertEqual([(x['id'], x['monthly'], x['currency']) for x in catalogue], [
            ('starter', 19, 'USD'), ('pro', 49, 'USD'), ('business', 99, 'USD'),
            ('analytics_pro', 14.99, 'EUR'), ('creative_ai', 19.99, 'EUR')])
        self.assertEqual([x['annual'] for x in catalogue], [189, 488, 986, 149.30, 199.10])
        for plan in b.SPECIALIST_PLANS:
            for interval in b.INTERVALS:
                self.assertEqual(b.parse_name(b.subscription_name(plan, interval)), (plan, interval))

    def test_rollout_flag_hides_new_plans_but_retains_active(self):
        b = self.billing
        with patch.dict(os.environ, {'ADS_SPECIALIST_PLANS': '0'}):
            self.assertEqual(b.offered_plans(self.SHOP), b.ORDER)
            self.assertIn('creative_ai', b.offered_plans(self.SHOP, 'creative_ai'))
            with patch.object(b, '_graphql') as graphql:
                with self.assertRaises(b.PlanUnavailable):
                    b.subscribe(self.SHOP, 'creative_ai', 'monthly')
                graphql.assert_not_called()

    def test_pilot_catalog_is_strictly_limited_to_named_shop(self):
        b = self.billing
        with patch.dict(os.environ, {'ADS_SPECIALIST_PLANS': '0', 'ADS_SPECIALIST_TEST_SHOP': self.SHOP}):
            self.assertEqual(b.offered_plans(self.SHOP), b.ORDER + b.SPECIALIST_PLANS)
            self.assertEqual(b.offered_plans('other.myshopify.com'), b.ORDER)
            self.assertEqual([x['id'] for x in b.public_plan_catalog()['plans']], ['starter', 'pro', 'business'])
            self.assertFalse(b.specialist_enabled(self.SHOP + '.example.com'))
            with patch.object(b, '_graphql') as graphql:
                with self.assertRaises(b.PlanUnavailable):
                    b.subscribe('other.myshopify.com', 'creative_ai', 'monthly')
                graphql.assert_not_called()

    def test_pilot_forces_test_charge_and_validates_actual_development_shop(self):
        b = self.billing
        with patch.dict(os.environ, {'ADS_SPECIALIST_PLANS': '0', 'ADS_SPECIALIST_TEST_SHOP': self.SHOP,
                                     'SHOPIFY_BILLING_TEST': '0'}):
            with patch.object(b, '_graphql', return_value={'shop': {'plan': {'partnerDevelopment': True}}}) as graphql:
                self.assertIs(b.test_charges(self.SHOP), True)
                self.assertEqual(graphql.call_args.args[1], b.DEV_STORE_QUERY)
            with patch.object(b, '_graphql', return_value={'shop': {'plan': {'partnerDevelopment': False}}}):
                with self.assertRaises(b.PlanUnavailable):
                    b.test_charges(self.SHOP)
            self.assertFalse(b.test_charges('other.myshopify.com'))

    def test_pilot_creates_test_charge_only_after_development_and_eur_checks(self):
        b = self.billing
        def reply(shop, query, variables=None, id_token=None):
            if query == b.BILLING_CURRENCY_QUERY:
                return {'shopBillingPreferences': {'currency': 'EUR'}}
            if query == b.DEV_STORE_QUERY:
                return {'shop': {'plan': {'partnerDevelopment': True}}}
            if query == b.CREATE_MUTATION:
                self.assertIs(variables['test'], True)
                return {'appSubscriptionCreate': {'userErrors': [], 'confirmationUrl': 'https://admin.shopify.com/store/demo/charges/confirm'}}
            self.fail('unexpected API call')
        with patch.dict(os.environ, {'ADS_SPECIALIST_PLANS': '0', 'ADS_SPECIALIST_TEST_SHOP': self.SHOP,
                                     'SHOPIFY_BILLING_TEST': '0'}), patch.object(b, '_local_shop', return_value=False), \
                patch.object(b, 'ensure_synced', return_value={'plan': 'free'}), patch.object(b, '_graphql', side_effect=reply) as graphql:
            for plan in (*b.SPECIALIST_PLANS, 'starter'):
                self.assertIn('confirmation_url', b.subscribe(self.SHOP, plan, 'monthly'))
                self.assertIs(graphql.call_args.args[2]['test'], True)

    def test_independent_saas_unchanged(self):
        b = self.billing
        with patch.object(b.saas_auth, 'is_tenant', return_value=True):
            self.assertEqual(b.offered_plans('saas_test'), b.ORDER)
            with patch.object(b.saas_stripe, 'checkout') as checkout:
                with patch('shopify_catalog.authenticate', return_value=('saas_test', None)):
                    handler = Handler('/api/billing/subscribe', {'plan': 'analytics_pro', 'interval': 'monthly'})
                    self.assertTrue(b.route(handler, 'POST'))
                    self.assertEqual(handler.response[0], 409)
                checkout.assert_not_called()

    def test_shopify_approval_uses_exact_eur_amount_no_real_charge(self):
        b = self.billing
        def reply(shop, query, variables=None, id_token=None):
            if query == b.BILLING_CURRENCY_QUERY:
                return {'shopBillingPreferences': {'currency': 'EUR'}}
            if query == b.CREATE_MUTATION:
                return {'appSubscriptionCreate': {'userErrors': [], 'confirmationUrl': 'https://admin.shopify.com/store/demo/charges/confirm'}}
            self.fail('unexpected API call')
        for plan, interval, amount in [('analytics_pro', 'monthly', 14.99), ('creative_ai', 'annual', 199.10)]:
            with self.subTest(plan=plan), patch.object(b, '_local_shop', return_value=False), \
                    patch.object(b, 'ensure_synced', return_value={'plan': 'free'}), \
                    patch.object(b, 'test_charges', return_value=True), patch.object(b, '_graphql', side_effect=reply) as graphql, \
                    patch.object(b.store, 'save_billing') as save:
                result = b.subscribe(self.SHOP, plan, interval)
                self.assertIn('confirmation_url', result)
                variables = graphql.call_args.args[2]
                pricing = variables['lineItems'][0]['plan']['appRecurringPricingDetails']
                self.assertEqual(pricing['price'], {'amount': amount, 'currencyCode': 'EUR'})
                self.assertEqual(pricing['interval'], b.INTERVALS[interval])
                self.assertTrue(variables['test'])
                self.assertEqual(variables['trialDays'], 0)
                save.assert_not_called()  # only approval/sync can grant paid access

    def test_incompatible_currency_never_creates_subscription(self):
        b = self.billing
        with patch.object(b, '_local_shop', return_value=False), \
                patch.object(b, 'ensure_synced', return_value={'plan': 'free'}), \
                patch.object(b, '_graphql', return_value={'shopBillingPreferences': {'currency': 'USD'}}) as graphql:
            with self.assertRaises(b.PlanUnavailable):
                b.subscribe(self.SHOP, 'analytics_pro', 'monthly')
            self.assertEqual(graphql.call_args.args[1], b.BILLING_CURRENCY_QUERY)
            self.assertEqual(graphql.call_count, 1)

    def test_specialist_entitlements_are_enforced_server_side(self):
        b = self.billing
        checks = {'analytics_pro': (('/api/analytics/summary?period=90d', '/api/analytics/export.csv'),
                                    ('/api/ai/copy', '/voice', '/api/campaigns/meta', '/api/connections/verify')),
                  'creative_ai': (('/api/ai/copy', '/voice'),
                                  ('/api/analytics/summary', '/api/analytics/export.csv', '/api/campaigns/google', '/api/connect/meta/start'))}
        for plan, (allowed, denied) in checks.items():
            with patch.object(b, 'current', return_value={'plan': plan}):
                for path in allowed + ('/api/connect/meta/disconnect',):
                    self.assertFalse(b.gate(Handler(path), self.SHOP), (plan, path))
                for path in denied:
                    handler = Handler(path)
                    self.assertTrue(b.gate(handler, self.SHOP), (plan, path))
                    self.assertEqual(handler.response[0], 403)
                limits = b.limits(self.SHOP)
                self.assertEqual(limits['providers'], 0)
                self.assertEqual(limits['voice'], plan == 'creative_ai')
                self.assertEqual(limits['export'], plan == 'analytics_pro')
        with patch.object(b, 'current', return_value={'plan': 'business'}):
            self.assertFalse(b.gate(Handler('/api/campaigns/meta'), self.SHOP))
            self.assertTrue(b.limits(self.SHOP)['export'])

    def test_creative_local_engine_and_quota(self):
        import ai
        b = self.billing
        def local_action(shop, body):
            self.assertFalse(ai.enabled())
            return {'source': 'local'}
        usage = {'used': 1, 'limit': 150, 'remaining': 149}
        with patch.dict(os.environ, {'AI_API_KEY': 'unit-test-not-a-real-key'}), \
                patch('shopify_catalog.authenticate', return_value=(self.SHOP, 'test-token')), \
                patch.object(b, 'limits', return_value={'plan': 'creative_ai'}), \
                patch.object(ai, 'consume', return_value=usage), patch.dict(ai.ROUTES, {'/api/ai/copy': local_action}), \
                patch.object(ai.urllib.request, 'urlopen', side_effect=AssertionError('no external model')) as network:
            handler = Handler('/api/ai/copy', {'product': {'name': 'Test'}})
            self.assertTrue(ai.route(handler, 'POST'))
            self.assertEqual(handler.response[0], 200)
            self.assertTrue(ai.enabled())  # context reset; legacy plans unchanged
            network.assert_not_called()
        self.assertEqual(ai.QUOTA['creative_ai'], 150)
        self.assertEqual(ai.QUOTA['analytics_pro'], 0)

    def test_approval_and_cancellation_webhooks_recognize_specialist(self):
        b = self.billing
        for plan in b.SPECIALIST_PLANS:
            sub = {'name': b.subscription_name(plan, 'monthly'), 'status': 'ACTIVE',
                   'admin_graphql_api_id': 'gid://shopify/AppSubscription/42'}
            with patch.object(b.store, 'get_billing', return_value=None), patch.object(b.store, 'save_billing') as save:
                self.assertTrue(b.handle_webhook(self.SHOP, {'app_subscription': sub}))
                self.assertEqual(save.call_args.args[1:5], (plan, 'monthly', 'ACTIVE', sub['admin_graphql_api_id']))
                self.assertTrue(save.call_args.kwargs['stale'])
            sub['status'] = 'CANCELLED'
            with patch.object(b.store, 'get_billing', return_value={'subscription_id': sub['admin_graphql_api_id']}), \
                    patch.object(b.store, 'save_billing') as save:
                self.assertTrue(b.handle_webhook(self.SHOP, {'app_subscription': sub}))
                self.assertEqual(save.call_args.args[1:4], ('free', None, 'CANCELLED'))

    def test_authenticated_catalog_has_specialist_cards_and_per_plan_currency(self):
        b = self.billing
        with patch.object(b, 'current', return_value={'plan': 'analytics_pro', 'status': 'ACTIVE', 'interval': 'monthly'}), \
                patch.object(b, 'free_access', return_value={'days': 3, 'active': False}):
            plans = {p['id']: p for p in b.payload(self.SHOP)['plans']}
            self.assertEqual(plans['analytics_pro']['name'], 'Diffuséo Analytics Pro')
            self.assertEqual(plans['creative_ai']['name'], 'Diffuséo Creative IA')
            self.assertTrue(plans['analytics_pro']['specialist'])
            self.assertEqual(plans['analytics_pro']['currency'], 'EUR')
            self.assertEqual(plans['starter']['currency'], 'USD')


if __name__ == '__main__':
    unittest.main()
