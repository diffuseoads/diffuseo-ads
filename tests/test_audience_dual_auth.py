"""Audience Shopify + accès direct : confidentialité, facturation et absence de CSRF.

Ces tests utilisent des boutiques factices et ne touchent pas aux comptes réels.
"""
import json
import unittest
from unittest.mock import patch


class FakeHandler:
    def __init__(self, path='/api/analytics/summary?period=7d&tz=UTC', headers=None):
        self.path=path
        self.headers=headers or {}
        self.response=None

    def reply(self, status, body, mime, headers=None):
        self.response=(status, body.decode() if isinstance(body,bytes) else body, mime)

    def error_json(self, status, message):
        self.response=(status, json.dumps({'error': message}), 'application/json')

    def body_json(self):
        return json.loads(self.response[1])


class AudienceDualAccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global analytics, billing, cfg, auth
        import analytics
        import billing
        import app_config as cfg
        import standalone_auth as auth

    def test_owner_session_reads_only_its_own_shop(self):
        handler=FakeHandler()
        shop='owner.myshopify.com'
        with patch.object(auth,'authenticate_connections', return_value=(shop,None)), \
             patch.object(cfg,'LOCAL',False), \
             patch.object(billing,'gate',return_value=False) as gate, \
             patch.object(billing,'period_allowed',return_value=True), \
             patch.object(billing,'limits',return_value={'alerts':True}), \
             patch.object(analytics,'summary',return_value={'trend':{}}) as summary, \
             patch.object(analytics,'install_pixel',side_effect=AssertionError('no implicit installation')):
            self.assertTrue(analytics.route(handler,'GET'))
        self.assertEqual(handler.response[0],200)
        self.assertEqual(handler.body_json()['shop'],shop)
        self.assertFalse(handler.body_json()['demo'])
        summary.assert_called_once_with(shop,'7d','UTC')
        gate.assert_called_once()

    def test_shopify_session_keeps_automatic_pixel_install(self):
        handler=FakeHandler()
        with patch.object(auth,'authenticate_connections',return_value=('shop.myshopify.com','valid-token')), \
             patch.object(billing,'period_allowed',return_value=True), \
             patch.object(billing,'limits',return_value={'alerts':True}), \
             patch.object(billing,'gate',side_effect=AssertionError('Shopify token must not be re-gated in analytics')), \
             patch.object(analytics,'pixel_ready',return_value=False), \
             patch.object(analytics,'install_pixel',return_value=(True,'installé')) as pixel, \
             patch.object(analytics,'summary',return_value={'trend':{}}):
            self.assertTrue(analytics.route(handler,'GET'))
        self.assertEqual(handler.response[0],200)
        pixel.assert_called_once_with('shop.myshopify.com','valid-token')

    def test_unauthenticated_access_is_401_not_public_data(self):
        handler=FakeHandler()
        with patch.object(auth,'authenticate_connections',return_value=(None,None)), \
             patch.object(analytics,'summary',side_effect=AssertionError('private data leak')):
            self.assertTrue(analytics.route(handler,'GET'))
        self.assertEqual(handler.response[0],401)

    def test_direct_owner_requires_subscription(self):
        handler=FakeHandler()
        with patch.object(auth,'authenticate_connections',return_value=('owner.myshopify.com',None)), \
             patch.object(cfg,'LOCAL',False), \
             patch('store.get_billing',return_value=None), \
             patch.object(billing,'subscribed',return_value=False), \
             patch.object(billing,'ensure_synced',side_effect=PermissionError('offline')), \
             patch.object(analytics,'summary',side_effect=AssertionError('data must be gated')):
            self.assertTrue(analytics.route(handler,'GET'))
        self.assertEqual(handler.response[0],402)

    def test_export_requires_business_plan(self):
        handler=FakeHandler('/api/analytics/export.csv?period=7d')
        with patch.object(auth,'authenticate_connections',return_value=('owner.myshopify.com',None)), \
             patch.object(cfg,'LOCAL',False), \
             patch.object(billing,'gate',return_value=False), \
             patch.object(billing,'period_allowed',return_value=True), \
             patch.object(billing,'limits',return_value={'export':False}), \
             patch.object(analytics,'export_csv',side_effect=AssertionError('export forbidden')):
            self.assertTrue(analytics.route(handler,'GET'))
        self.assertEqual(handler.response[0],403)

    def test_export_allowed_only_for_the_owner_shop(self):
        handler=FakeHandler('/api/analytics/export.csv?period=7d')
        with patch.object(auth,'authenticate_connections',return_value=('owner.myshopify.com',None)), \
             patch.object(cfg,'LOCAL',False), \
             patch.object(billing,'gate',return_value=False), \
             patch.object(billing,'period_allowed',return_value=True), \
             patch.object(billing,'limits',return_value={'export':True}), \
             patch.object(analytics,'export_csv',return_value='header,value\n') as exporter:
            self.assertTrue(analytics.route(handler,'GET'))
        self.assertEqual(handler.response[0],200)
        exporter.assert_called_once_with('owner.myshopify.com','7d','UTC')

    def test_direct_owner_cannot_install_pixel_or_mutate_audience(self):
        for method,path in [('POST','/api/analytics/install'),('POST','/api/analytics/demo'),('DELETE','/api/analytics/demo')]:
            with self.subTest(method=method,path=path):
                handler=FakeHandler(path,{'Origin':'https://app.diffuseoads.com'})
                with patch.object(auth,'authenticate_connections',return_value=('owner.myshopify.com',None)), \
                     patch.object(cfg,'origin_ok',return_value=True), \
                     patch.object(cfg,'LOCAL',False), \
                     patch.object(analytics,'install_pixel',side_effect=AssertionError('must not modify Shopify')):
                    self.assertTrue(analytics.route(handler,method))
                self.assertEqual(handler.response[0],403)

    def test_cross_origin_delete_rejected(self):
        handler=FakeHandler('/api/analytics/demo',{'Origin':'https://attacker.example'})
        with patch.object(auth,'authenticate_connections',return_value=('shop.myshopify.com','valid-token')), \
             patch.object(cfg,'origin_ok',return_value=False):
            self.assertTrue(analytics.route(handler,'DELETE'))
        self.assertEqual(handler.response[0],403)

    def test_frontend_has_secure_audience_login_flow(self):
        from pathlib import Path
        html=Path('index.html').read_text(encoding='utf-8')
        self.assertIn("openStandaloneAuth([],'audience')",html)
        self.assertIn("if(intent==='audience')",html)
        self.assertIn("await loadAudience();",html)
        self.assertIn("if(response.status===401)",html)
        self.assertIn("Se connecter à l’audience",html)


if __name__ == '__main__':
    unittest.main()
