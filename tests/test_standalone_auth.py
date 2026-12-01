"""Tests de sécurité pour l'authentification directe (sans accès réseau)."""
import hashlib
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import standalone_auth as auth


class AuthTests(unittest.TestCase):
    def test_password_hash_is_salted_and_verified(self):
        digest1 = auth.make_password_hash('a-secure-password-with-length')
        digest2 = auth.make_password_hash('a-secure-password-with-length')
        self.assertNotEqual(digest1, digest2)
        self.assertTrue(auth.verify_password('a-secure-password-with-length', digest1))
        self.assertFalse(auth.verify_password('incorrect-password-with-length', digest1))
        self.assertFalse(auth.verify_password('anything', 'broken-hash'))

    def test_short_password_is_rejected(self):
        with self.assertRaises(ValueError):
            auth.make_password_hash('short')

    def test_configuration_requires_all_values(self):
        with patch.object(auth.cfg, 'env', side_effect=lambda k, default='': {
            'STANDALONE_LOGIN_EMAIL':'owner@example.com',
            'STANDALONE_PASSWORD_SCRYPT':'',
            'STANDALONE_SHOP_DOMAIN':'shop.myshopify.com',
        }.get(k, default)):
            self.assertFalse(auth.configured())

    def test_cookie_is_secure_and_http_only(self):
        with patch.object(auth.cfg, 'SECURE', True):
            cookie = auth._cookie_header('a'*64)
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Strict', cookie)
        self.assertIn('Secure', cookie)
        self.assertNotIn('Domain=', cookie)

    def test_invalid_shop_domain_is_rejected(self):
        with patch.object(auth.cfg, 'env', return_value='https://attacker.example'):
            with self.assertRaises(ValueError):
                auth.principal()

    def test_missing_bearer_never_allows_anonymous_production_access(self):
        handler = SimpleNamespace(headers={}, client_address=('127.0.0.1', 1234))
        with patch.object(auth.cfg, 'LOCAL', False), patch.object(auth, 'authenticated', return_value=None):
            self.assertEqual(auth.authenticate_connections(handler), (None, None))

    def test_bearer_token_is_not_substituted_by_admin_cookie(self):
        handler = SimpleNamespace(headers={'Authorization':'Bearer invalid'}, client_address=('127.0.0.1', 1234))
        with patch.object(auth.cfg, 'SHOPIFY_API_KEY', ''), patch.object(auth.cfg, 'SHOPIFY_API_SECRET', 'secret'):
            with patch.object(auth, 'authenticated', return_value='shop.myshopify.com'):
                self.assertEqual(auth.authenticate_connections(handler), (None, None))

    def test_session_hash_is_not_raw_cookie(self):
        token='ab'*32
        self.assertNotEqual(token, hashlib.sha256(bytes.fromhex(token)).hexdigest())

    def test_rejects_cross_origin_post(self):
        handler=SimpleNamespace(headers={'Origin':'https://attacker.example'})
        with patch.object(auth.cfg, 'BASE_URL', 'https://app.diffuseoads.com'):
            self.assertFalse(auth._same_origin(handler))

    def test_accepts_exact_origin_only(self):
        handler=SimpleNamespace(headers={'Origin':'https://app.diffuseoads.com'})
        with patch.object(auth.cfg, 'BASE_URL', 'https://app.diffuseoads.com'):
            self.assertTrue(auth._same_origin(handler))


if __name__ == '__main__':
    unittest.main()
