"""Shopify embedded bootstrapping: invalid launch URL != permission to private APIs."""
import base64
import hashlib
import hmac
import json
import unittest
from urllib.parse import urlencode
from unittest.mock import patch


class Handler:
    def __init__(self,path):
        self.path=path
        self.headers={}
        self.result=None

    def reply(self,status,body,mime,headers=None):
        self.result=(status,body.decode('utf-8'),mime,headers or {})

    def error_json(self,status,message):
        self.result=(status,json.dumps({'error':message}),'application/json',{})

    def send_response(self,status):
        self.result=(status,'','',{})

    def send_header(self,k,v):
        self.result[3][k]=v

    def end_headers(self):
        pass


class ShopifyEmbedBootstrapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global catalog
        import shopify_catalog as catalog

    def test_strict_host_allowlist(self):
        allowed=[
            'admin.shopify.com/store/u69110-hi',
            'another.myshopify.com/admin',
        ]
        for value in allowed:
            with self.subTest(value=value):
                encoded=base64.urlsafe_b64encode(value.encode()).decode().rstrip('=')
                self.assertTrue(catalog.valid_embedded_host(encoded))
        blocked=[
            'evil.example/store/u69110-hi',
            'admin.shopify.com.evil.example/store/u69110-hi',
            'admin.shopify.com/',
            'admin.shopify.com/store/',
            'another.myshopify.com.evil.example/admin',
            'user@admin.shopify.com/store/x',
            'admin.shopify.com/store/x?next=evil',
            'admin.shopify.com:8080/store/x',
        ]
        for value in blocked:
            with self.subTest(value=value):
                encoded=base64.urlsafe_b64encode(value.encode()).decode().rstrip('=')
                self.assertFalse(catalog.valid_embedded_host(encoded))
        self.assertFalse(catalog.valid_embedded_host('not-base64@@@'))

    def test_launch_hmac_rejects_missing_empty_duplicate_and_ambiguous_values(self):
        base={'shop':'alpha.myshopify.com','embedded':'1',
              'host':base64.urlsafe_b64encode(b'admin.shopify.com/store/alpha').decode().rstrip('=')}
        signed='&'.join(f'{k}={v}' for k,v in sorted(base.items()))
        valid=hmac.new(b'shop-secret',signed.encode(),hashlib.sha256).hexdigest()
        self.assertTrue(catalog.verify_launch_hmac(urlencode({**base,'hmac':valid}),'shop-secret'))
        self.assertFalse(catalog.verify_launch_hmac(urlencode(base),'shop-secret'))
        self.assertFalse(catalog.verify_launch_hmac(urlencode({**base,'hmac':''}),'shop-secret'))
        self.assertFalse(catalog.verify_launch_hmac(urlencode({**base,'hmac':'not-a-signature'}),'shop-secret'))
        self.assertFalse(catalog.verify_launch_hmac(urlencode(base)+'&hmac='+valid+'&hmac='+valid,'shop-secret'))
        self.assertFalse(catalog.verify_launch_hmac(urlencode(base)+'&hmac='+valid+'&shop=evil.myshopify.com','shop-secret'))

    def test_unsigned_embedded_launch_renders_public_shell_only(self):
        encoded=base64.urlsafe_b64encode(b'admin.shopify.com/store/alpha').decode().rstrip('=')
        handler=Handler('/shopify?'+urlencode({'shop':'alpha.myshopify.com','embedded':'1','host':encoded}))
        with patch.object(catalog.cfg,'SHOPIFY_API_KEY','shop-key'), \
             patch.object(catalog.cfg,'SHOPIFY_API_SECRET','shop-secret'), \
             patch.object(catalog.cfg,'SHOPIFY_ALLOWED_SHOPS',set()):
            self.assertTrue(catalog.handle_catalog(handler))
        self.assertEqual(handler.result[0],200)
        self.assertIn('app-bridge.js',handler.result[1])
        self.assertNotIn('X-Shopify-Access-Token',handler.result[1])

    def test_unsigned_standalone_link_redirects_only_to_admin(self):
        handler=Handler('/shopify?shop=alpha.myshopify.com')
        with patch.object(catalog.cfg,'SHOPIFY_API_KEY','shop-key'), \
             patch.object(catalog.cfg,'SHOPIFY_API_SECRET','shop-secret'), \
             patch.object(catalog.cfg,'SHOPIFY_ALLOWED_SHOPS',set()):
            self.assertTrue(catalog.handle_catalog(handler))
        self.assertEqual(handler.result[0],302)
        self.assertEqual(handler.result[3]['Location'],
                         'https://admin.shopify.com/store/alpha/apps/shop-key')
        self.assertNotIn('app-bridge.js',handler.result[1])

    def test_unavailable_ad_integrations_do_not_offer_fake_connections(self):
        from pathlib import Path
        html=Path('index.html').read_text(encoding='utf-8')
        self.assertIn('id="connectAll" class="bigCta" disabled',html)
        self.assertIn('allButton.disabled=!!connectionState.popup||connectable.length===0;',html)
        self.assertNotIn(":['meta','google','tiktok','microsoft','pinterest']",html)
        self.assertIn("if(ready.length)askPermissions(ready);",html)
        self.assertNotIn('Changement ou résiliation à tout moment depuis cette page.</small>',html)

    def test_signed_embed_still_works(self):
        query={'shop':'alpha.myshopify.com','embedded':'1',
               'host':base64.urlsafe_b64encode(b'admin.shopify.com/store/alpha').decode().rstrip('='),
               'timestamp':'1'}
        message='&'.join(f'{k}={v}' for k,v in sorted(query.items()))
        query['hmac']=hmac.new(b'shop-secret',message.encode(),hashlib.sha256).hexdigest()
        handler=Handler('/shopify?'+urlencode(query))
        with patch.object(catalog.cfg,'SHOPIFY_API_KEY','shop-key'), \
             patch.object(catalog.cfg,'SHOPIFY_API_SECRET','shop-secret'), \
             patch.object(catalog.cfg,'SHOPIFY_ALLOWED_SHOPS',set()):
            self.assertTrue(catalog.handle_catalog(handler))
        self.assertEqual(handler.result[0],200)

    def test_invalid_hmac_allows_only_public_embedded_shell(self):
        encoded=base64.urlsafe_b64encode(b'admin.shopify.com/store/alpha').decode().rstrip('=')
        handler=Handler('/shopify?'+urlencode({'shop':'alpha.myshopify.com','embedded':'1',
                                                'host':encoded,'hmac':'0'*64}))
        with patch.object(catalog.cfg,'SHOPIFY_API_KEY','shop-key'), \
             patch.object(catalog.cfg,'SHOPIFY_API_SECRET','shop-secret'), \
             patch.object(catalog.cfg,'SHOPIFY_ALLOWED_SHOPS',set()):
            self.assertTrue(catalog.handle_catalog(handler))
        self.assertEqual(handler.result[0],200)
        self.assertIn('app-bridge.js',handler.result[1])
        self.assertIn('data-shopify-embedded="true"',handler.result[1])
        self.assertIn('frame-ancestors https://alpha.myshopify.com https://admin.shopify.com',
                      handler.result[3]['Content-Security-Policy'])
        self.assertNotIn('X-Shopify-Access-Token',handler.result[1])

    def test_forged_host_or_nonembedded_hmac_is_rejected(self):
        for path in [
            '/shopify?shop=alpha.myshopify.com&embedded=1&host=YmFkLmhvc3Q&hmac=invalid',
            '/shopify?shop=alpha.myshopify.com&embedded=1&hmac=invalid',
            '/shopify?shop=alpha.myshopify.com&embedded=0&hmac=invalid',
        ]:
            with self.subTest(path=path):
                handler=Handler(path)
                with patch.object(catalog.cfg,'SHOPIFY_API_KEY','shop-key'), \
                     patch.object(catalog.cfg,'SHOPIFY_API_SECRET','shop-secret'), \
                     patch.object(catalog.cfg,'SHOPIFY_ALLOWED_SHOPS',set()):
                    self.assertTrue(catalog.handle_catalog(handler))
                self.assertEqual(handler.result[0],401)

    def test_private_catalog_still_requires_verified_id_token(self):
        handler=Handler('/shopify/catalog')
        handler.headers={}
        with patch.object(catalog.cfg,'SHOPIFY_API_KEY','shop-key'), \
             patch.object(catalog.cfg,'SHOPIFY_API_SECRET','shop-secret'), \
             patch.object(catalog.cfg,'STANDALONE',False):
            self.assertTrue(catalog.handle_catalog(handler))
        self.assertEqual(handler.result[0],401)


if __name__ == '__main__':
    unittest.main()
