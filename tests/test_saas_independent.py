import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

import app_config as cfg
import billing
import saas_auth as auth
import saas_stripe as stripe
import saas_routes as routes
import shopify_catalog
import standalone_auth
import store


class IndependentSaasTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        store.close()
        self.addCleanup(store.close)
        for key,value in [('DATA_DIR',Path(self.temp.name)),('SECURE',True),('LOCAL',False),
                          ('STANDALONE',False),('BASE_URL','https://app.example.com')]:
            p=patch.object(cfg,key,value);p.start();self.addCleanup(p.stop)
        env={'SAAS_ENABLED':'1','SAAS_PUBLIC_SIGNUP':'0','SAAS_TEST_EMAILS':'a@example.com,b@example.com',
             'SAAS_BREVO_API_KEY':'fake','SAAS_SENDER_EMAIL':'sender@example.com',
             'SAAS_TERMS_URL':'https://example.com/terms','SAAS_PRIVACY_URL':'https://example.com/privacy',
             'SAAS_TERMS_VERSION':'v1','SAAS_STRIPE_MODE':'test','SAAS_STRIPE_KEY':'rk_test_fake',
             'SAAS_STRIPE_WEBHOOK_SECRET':'whsec_fake','SAAS_STRIPE_PORTAL_CONFIGURATION':'bpc_fake'}
        for plan in stripe.PLANS:
            for interval in stripe.INTERVALS:
                env[f'SAAS_STRIPE_PRICE_{plan.upper()}_{interval.upper()}']='price_'+plan+interval
        p=patch.dict(os.environ,env);p.start();self.addCleanup(p.stop)
        store.init()

    def create(self,email):
        with patch.object(auth,'send_link') as send:
            auth.request_link(email,'Entreprise', '123.45.67.89')
            token=send.call_args.args[1]
        session=auth.exchange(token,True,'v1')
        h=SimpleNamespace(headers={'Cookie':auth.COOKIE+'='+session})
        return token,session,auth.authenticated(h),h

    def test_pilot_terms_are_public_and_separate(self):
        for path in ('/saas/terms','/saas/privacy'):
            handler = SimpleNamespace(path=path,reply=Mock())
            self.assertTrue(routes.route(handler,'GET'))
            code,body,content_type,headers=handler.reply.call_args.args
            self.assertEqual(code,200)
            self.assertIn(b'2026-12-21-pilot-1',body)
            self.assertIn(b'Aucun paiement',body)
            self.assertIn('text/html',content_type)
    
    def test_pilot_version_never_permits_live_checkout(self):
        with patch.dict(os.environ,{'SAAS_STRIPE_MODE':'live','SAAS_STRIPE_KEY':'rk_live_fake',
                                    'SAAS_PUBLIC_SIGNUP':'1','SAAS_COMMERCIAL_APPROVED':'1',
                                    'SAAS_TERMS_VERSION':'2026-12-21-pilot-1'}):
            self.assertFalse(auth.commercial_approved())
            self.assertFalse(auth.registration_open())
            self.assertFalse(auth.can_register('a@example.com'))
            self.assertFalse(stripe.ready())
    
    def test_feature_disabled_by_default(self):
        with patch.dict(os.environ,{'SAAS_ENABLED':'0'}):
            self.assertFalse(auth.enabled())
            self.assertFalse(stripe.ready())

    def test_emails_are_distinct_tenants_and_bearer_has_priority(self):
        _,_,a,h=self.create('a@example.com')
        _,_,b,_=self.create('b@example.com')
        self.assertNotEqual(a,b)
        self.assertTrue(auth.is_tenant(a))
        self.assertFalse(cfg.SHOP_HOST.fullmatch(a))
        self.assertEqual(shopify_catalog.authenticate(h),(a,None))
        self.assertEqual(standalone_auth.authenticate_connections(h),(a,None))
        h.headers['Authorization']='Bearer invalid'
        self.assertEqual(shopify_catalog.authenticate(h),(None,None))
        self.assertEqual(standalone_auth.authenticate_connections(h),(None,None))

    def test_requested_link_requires_acceptance_is_one_time_and_logout_revokes(self):
        with patch.object(auth,'send_link') as send:
            auth.request_link('a@example.com','Entreprise','123.45.67.89')
        token=send.call_args.args[1]
        with self.assertRaises(PermissionError):
            auth.exchange(token,False,'v1')
        session=auth.exchange(token,True,'v1')
        with self.assertRaises(ValueError):
            auth.exchange(token,True,'v1')
        h=SimpleNamespace(headers={'Cookie':auth.COOKIE+'='+session})
        self.assertIsNotNone(auth.authenticated(h))
        auth.logout(h)
        self.assertIsNone(auth.authenticated(h))

    def test_sandbox_never_opens_public_signup(self):
        with patch.dict(os.environ,{'SAAS_PUBLIC_SIGNUP':'1'}):
            self.assertFalse(auth.registration_open())
            with patch.object(auth,'send_link') as send:
                auth.request_link('unlisted@example.com','Entreprise','123.45.67.89')
                send.assert_not_called()

    def test_trial_is_isolated_and_risk_hold_blocks_access(self):
        _,_,a,_=self.create('a@example.com')
        _,_,b,_=self.create('b@example.com')
        store.start_free_access(a,time.time())
        self.assertTrue(billing.subscribed(a))
        self.assertFalse(billing.subscribed(b))
        with auth.db() as c:
            c.execute('UPDATE tenants SET risk_hold=1 WHERE id=?',(a,))
        self.assertFalse(billing.subscribed(a))

    def test_paid_cache_expiry_and_mode_separation(self):
        _,_,a,_=self.create('a@example.com')
        now=time.time()
        store.save_billing(a,'pro','monthly','ACTIVE','sub_demo',True,None,now+3600,now)
        self.assertTrue(billing.subscribed(a))
        with patch.dict(os.environ,{'SAAS_STRIPE_MODE':'live','SAAS_STRIPE_KEY':'rk_live_fake'}):
            self.assertFalse(billing.subscribed(a))
        store.save_billing(a,'pro','monthly','ACTIVE','sub_demo',True,None,now-1,now)
        self.assertFalse(billing.subscribed(a))

    def test_checkout_rejects_mismatched_price(self):
        _,_,a,_=self.create('a@example.com')
        c=Mock()
        c.v1.customers.create.return_value={'id':'cus_test'}
        c.v1.subscriptions.list.return_value={'data':[]}
        c.v1.checkout.sessions.list.return_value={'data':[]}
        c.v1.prices.retrieve.return_value={'active':True,'livemode':False,'currency':'usd','unit_amount':1,'recurring':{'interval':'month','interval_count':1}}
        with patch.object(stripe,'client',return_value=c):
            with self.assertRaises(ValueError):
                stripe.checkout(a,'pro','monthly')
        c.v1.checkout.sessions.create.assert_not_called()

    def test_signed_webhook_only_updates_matching_product_customer_and_is_idempotent(self):
        _,_,a,_=self.create('a@example.com')
        with auth.db() as db:
            db.execute('UPDATE tenants SET stripe_customer_test=? WHERE id=?',('cus_ads',a))
        event={'id':'evt_test','livemode':False,'type':'invoice.paid','data':{'object':{'customer':'cus_other'}}}
        with patch('stripe.Webhook.construct_event',return_value=event),patch.object(stripe,'sync') as sync:
            stripe.webhook(b'{}','sig');sync.assert_not_called()
            event['data']['object']['customer']='cus_ads'
            stripe.webhook(b'{}','sig');stripe.webhook(b'{}','sig')
            sync.assert_called_once_with(a)

    def test_invalid_webhook_signature_is_rejected(self):
        import stripe as sdk
        with self.assertRaises(sdk.SignatureVerificationError):
            stripe.webhook(b'{}','t=1,v1=invalid')

    def test_stripe_sdk_object_conversion(self):
        from stripe import StripeObject
        obj=StripeObject.construct_from({'id':'price_x','recurring':{'interval':'month'}},'fake')
        self.assertEqual(stripe.as_dict(obj)['recurring']['interval'],'month')

    def test_distinct_canonical_saas_origin(self):
        with patch.dict(os.environ, {'SAAS_BASE_URL':'https://saas.example.com'}):
            self.assertTrue(auth.enabled())
            self.assertEqual(auth.base_url(),'https://saas.example.com')
            self.assertFalse(auth.same_origin(SimpleNamespace(headers={'Origin':cfg.BASE_URL})))
            self.assertTrue(auth.same_origin(SimpleNamespace(headers={'Origin':auth.base_url()})))
            with patch.object(auth,'urlopen') as send:
                send.return_value.__enter__.return_value.status=201
                auth.send_link('a@example.com','abc')
                self.assertIn(b'https://saas.example.com/saas#abc',send.call_args.args[0].data)
        with patch.dict(os.environ, {'SAAS_BASE_URL':'https://saas.example.com/path'}):
            self.assertFalse(auth.enabled())

    def test_cookie_write_cannot_be_cross_origin(self):
        _,_,a,h=self.create('a@example.com')
        h.headers['Origin']='https://evil.example.com'
        h.error_json=Mock()
        self.assertFalse(routes.strict_cookie_origin(h))
        h.error_json.assert_called_once()
        h.headers['Origin']=cfg.BASE_URL
        self.assertTrue(routes.strict_cookie_origin(h))


if __name__=='__main__':
    unittest.main()
