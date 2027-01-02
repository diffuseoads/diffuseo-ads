"""Vérification locale des callbacks Meta, sans aucun appel réseau."""
import base64
import hashlib
import hmac
import io
import json
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from test_meta_ads import store, meta_privacy, connectors


def sign(user, issued=None, algorithm='HMAC-SHA256'):
    payload = base64.urlsafe_b64encode(json.dumps({'user_id':user,'issued_at':int(time.time()) if issued is None else issued,'algorithm':algorithm}).encode()).rstrip(b'=')
    sig = base64.urlsafe_b64encode(hmac.new(meta_privacy.key(),payload,hashlib.sha256).digest()).rstrip(b'=')
    return (sig+b'.'+payload).decode()


class Handler:
    def __init__(self,path,raw=None):
        self.path=path
        body=urlencode({'signed_request':raw}).encode() if raw is not None else b''
        self.headers={'Content-Type':'application/x-www-form-urlencoded','Content-Length':str(len(body))}
        self.rfile=io.BytesIO(body)
    def reply(self,status,body,mime,headers):
        self.status=status
        self.data=json.loads(body)


class PrivacyTests(unittest.TestCase):
    def setUp(self):
        store.init()
        self.shops=['privacy-a.myshopify.com','privacy-b.myshopify.com','privacy-c.myshopify.com']
        self.a,self.b,self.c=self.shops
        self.owner=meta_privacy.owner_digest('123')
        self.other=meta_privacy.owner_digest('456')
        for shop,owner in ((self.a,self.owner),(self.b,self.other),(self.c,self.owner)):
            store.delete_shop(shop)
            store.save_connection(shop,'meta','secret',None,time.time()+86400*50,[{'id':'act_99','currency':'EUR'}],meta_owner=owner)
            store.save_connection(shop,'google','unrelated',None,None,[])
            store.save_campaign(shop,{'provider':'meta','campaign_id':'99','status':'PAUSED'},meta_owner=owner)
    def tearDown(self):
        for shop in self.shops: store.delete_shop(shop)
    def test_signed_request_tamper_and_invalid(self):
        raw=sign('123')
        self.assertEqual(meta_privacy.signed_request(raw)[0],self.owner)
        for bad in [raw+'A',sign('123',algorithm='SHA1'),sign('123',issued=int(time.time())-9*86400),sign('abc'), 'x.y', 'a', 'ü.x']:
            with self.subTest(bad=bad), self.assertRaises((ValueError,UnicodeError)):
                meta_privacy.signed_request(bad)
    def test_deauthorize_only_matching_owner(self):
        h=Handler('/meta/deauthorize',sign('123'))
        self.assertTrue(meta_privacy.route(h,'POST'));self.assertEqual(h.status,200)
        self.assertIsNone(store.get_connection(self.a,'meta'));self.assertIsNone(store.get_connection(self.c,'meta'))
        self.assertIsNotNone(store.get_connection(self.b,'meta'));self.assertIsNotNone(store.get_connection(self.a,'google'))
        self.assertIsNotNone(store.get_campaign(self.a,'meta','99'))
    def test_deletion_receipt_and_replay(self):
        raw=sign('123');h=Handler('/meta/data-deletion',raw);meta_privacy.route(h,'POST')
        self.assertEqual(h.status,200);self.assertEqual(set(h.data),{'url','confirmation_code'})
        self.assertIsNone(store.get_campaign(self.a,'meta','99'));self.assertIsNone(store.get_campaign(self.c,'meta','99'))
        self.assertIsNotNone(store.get_campaign(self.b,'meta','99'));self.assertIsNotNone(store.get_connection(self.a,'google'))
        again=Handler('/meta/data-deletion',raw);meta_privacy.route(again,'POST');self.assertEqual(h.data,again.data)
        poll=Handler('/meta/deletion-status?code='+h.data['confirmation_code']);meta_privacy.route(poll,'GET')
        self.assertEqual(poll.status,200);self.assertIn(poll.data['status'],['completed','manual_review'])
    def test_bad_request_no_deletion(self):
        h=Handler('/meta/data-deletion','forged.request');meta_privacy.route(h,'POST');self.assertEqual(h.status,400)
        self.assertIsNotNone(store.get_connection(self.a,'meta'))
    def test_legacy_reconnect(self):
        store.delete_connection(self.a,'meta')
        store.save_connection(self.a,'meta','legacy',None,time.time()+86400*50,[])
        self.assertIsNone(connectors.valid_token(self.a,'meta'))
        self.assertEqual(store.get_connection(self.a,'meta')['status'],'reconnexion')
    def test_old_revocation_does_not_remove_new_connection(self):
        h=Handler('/meta/deauthorize',sign('123',issued=int(time.time())-100));meta_privacy.route(h,'POST')
        self.assertEqual(h.status,200);self.assertIsNotNone(store.get_connection(self.a,'meta'))


class ExistingProviderRegression(unittest.TestCase):
    def test_existing_oauth_callback_unchanged(self):
        """Google, TikTok, Microsoft et Pinterest: signature, état et persistance inchangés."""
        h=Handler('/connect/google/callback?code=code&state=state')
        shop='regression.myshopify.com'
        for provider in ('google','tiktok','microsoft','pinterest'):
            h.path=f'/connect/{provider}/callback?code=code&state=state'
            with self.subTest(provider=provider), patch.object(connectors,'configured',return_value=True), patch.object(connectors.cfg,'shopify_export_only',return_value=False), patch.object(connectors,'shop_providers',return_value=(provider,)), patch.object(store,'pop_pending',return_value=(shop,'verifier')), patch.object(connectors,'exchange_code',return_value=('access','refresh',999)), patch.object(connectors,'list_accounts',return_value=[{'id':'123'}]) as accounts, patch.object(store,'save_connection') as save, patch.object(connectors,'render_callback',return_value=True) as render, patch.object(meta_privacy,'complete_oauth') as meta:
                self.assertTrue(connectors.handle_callback(h,provider))
                accounts.assert_called_once_with(provider,'access')
                save.assert_called_once_with(shop,provider,'access','refresh',999,[{'id':'123'}])
                render.assert_called_once_with(h,provider,'ok',shop)
                meta.assert_not_called()
    def test_existing_tokens_unaffected(self):
        store.init();shop='regression.myshopify.com'
        try:
            for provider in ('google','tiktok','microsoft','pinterest'):
                store.save_connection(shop,provider,'existing-token','refresh',time.time()+86400*50,[{'id':'123'}])
                self.assertEqual(connectors.valid_token(shop,provider),'existing-token')
        finally:store.delete_shop(shop)
    def test_meta_callback_persists_identity(self):
        store.init();shop='regression.myshopify.com';h=Handler('/meta/callback?code=code&state=state')
        try:
            with patch.object(connectors,'configured',return_value=True),patch.object(connectors.cfg,'shopify_export_only',return_value=False),patch.object(connectors,'shop_providers',return_value=('meta',)),patch.object(store,'pop_pending',return_value=(shop,'verifier')),patch.object(connectors,'exchange_code',return_value=('access',None,time.time()+86400*50)),patch.object(connectors,'request_json',return_value={'id':'12345'}),patch.object(connectors,'list_accounts',return_value=[{'id':'act_77','currency':'EUR'}]),patch.object(connectors,'render_callback',return_value=True):
                self.assertTrue(connectors.handle_callback(h,'meta'))
            self.assertEqual(store.get_connection(shop,'meta')['meta_owner'],meta_privacy.owner_digest('12345'))
            self.assertEqual(connectors.valid_token(shop,'meta'),'access')
        finally:store.delete_shop(shop)
