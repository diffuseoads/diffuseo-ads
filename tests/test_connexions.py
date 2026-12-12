"""Tests de bout en bout : serveur réel + régies et Shopify simulés.

Lancement : python -m unittest discover -s tests -v
Ces tests ne contactent aucune API réelle et ne valident pas les identifiants de production.
"""
import base64
import hashlib
import hmac
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

with socket.socket() as sock:
    sock.bind(('127.0.0.1', 0))
    PORT = sock.getsockname()[1]
BASE = f'http://127.0.0.1:{PORT}'
os.environ.update({
    'APP_URL': BASE, 'PORT': str(PORT), 'HOST': '127.0.0.1', 'DATA_DIR': tempfile.mkdtemp(),
    'SHOPIFY_API_KEY': 'shop-key', 'SHOPIFY_API_SECRET': 'shop-secret',
    'META_CLIENT_ID': '123456', 'META_APP_SECRET': 'ms', 'META_VERSION': 'v24.0',
    'GOOGLE_CLIENT_ID': 'g-id', 'GOOGLE_APP_SECRET': 'gs', 'GOOGLE_DEVELOPER_TOKEN': 'gdev',
    'TIKTOK_CLIENT_ID': 't-id', 'TIKTOK_APP_SECRET': 'ts',
    'MICROSOFT_CLIENT_ID': 'm-id', 'MICROSOFT_APP_SECRET': 'mss', 'MICROSOFT_DEVELOPER_TOKEN': 'mdev',
    'PINTEREST_CLIENT_ID': 'p-id', 'PINTEREST_APP_SECRET': 'ps',
})

import connectors  # noqa: E402
import diagnostics  # noqa: E402
import setup_connections  # noqa: E402
import server  # noqa: E402
import shopify_catalog  # noqa: E402
import store  # noqa: E402
import analytics  # noqa: E402

CALLS = []


def fake_provider(url, data=None, headers=None, method=None):
    CALLS.append((url, data, headers or {}))
    body = data.decode() if data else ''
    if 'oauth2.googleapis.com/token' in url:
        if 'grant_type=refresh_token' in body:
            return {'access_token': 'g-access-2', 'expires_in': 3599}
        assert 'code_verifier=' in body
        return {'access_token': 'g-access', 'refresh_token': 'g-refresh', 'expires_in': 3599}
    if 'listAccessibleCustomers' in url:
        assert headers['developer-token'] == 'gdev'
        return {'resourceNames': ['customers/1234567890']}
    if 'graph.facebook.com' in url and 'fb_exchange_token' in url:
        return {'access_token': 'meta-long', 'expires_in': 5184000}
    if 'graph.facebook.com' in url and '/oauth/access_token' in url:
        return {'access_token': 'meta-short'}
    if 'adaccounts' in url:
        return {'data': [{'id': 'act_1', 'name': 'Boutique FR', 'currency': 'EUR'}]}
    if 'business-api.tiktok.com' in url and 'access_token' in url:
        assert json.loads(body)['auth_code'] == 'tk-code'
        return {'code': 0, 'data': {'access_token': 'tt-access'}}
    if 'advertiser/get' in url:
        return {'code': 0, 'data': {'list': [{'advertiser_id': 77, 'advertiser_name': 'TT FR'}]}}
    if 'login.microsoftonline.com' in url:
        assert 'offline_access' in body
        return {'access_token': 'ms-access', 'refresh_token': 'ms-refresh', 'expires_in': 3600}
    if url.endswith('/User/Query'):
        assert headers['DeveloperToken'] == 'mdev'
        return {'User': {'Id': 42}}
    if url.endswith('/Accounts/Search'):
        assert json.loads(body)['Predicates'][0]['Value'] == '42'
        return {'Accounts': [{'Id': 1, 'Name': 'MS A', 'ParentCustomerId': 9}, {'Id': 2, 'Name': 'MS B'}]}
    if 'api.pinterest.com/v5/oauth/token' in url:
        assert headers['Authorization'].startswith('Basic ')
        return {'access_token': 'pin-access', 'refresh_token': 'pin-refresh', 'expires_in': 2592000}
    if 'ad_accounts' in url:
        return {'items': [{'id': 'p1', 'name': 'Pin FR'}]}
    raise AssertionError('URL inattendue : ' + url)


SHOP_CALLS = []
BILLING = {'active': [], 'created': [], 'cancelled': []}


def fake_shopify(url, data, headers):
    SHOP_CALLS.append((url, data.decode()))
    body = data.decode()
    if url.endswith('/admin/oauth/access_token'):
        if 'grant_type=refresh_token' in body:
            return {'access_token': 'shp-2', 'refresh_token': 'shprt-2', 'expires_in': 3600, 'refresh_token_expires_in': 7776000}
        assert 'expiring=1' in body and 'offline-access-token' in body
        return {'access_token': 'shp-1', 'refresh_token': 'shprt-1', 'expires_in': 3600,
                'refresh_token_expires_in': 7776000, 'scope': 'read_products'}
    if url.endswith('/graphql.json'):
        assert headers['X-Shopify-Access-Token'] in ('shp-1', 'shp-2')
        request = json.loads(body)
        if 'currentAppInstallation' in request['query']:
            return {'data': {'currentAppInstallation': {'activeSubscriptions': BILLING['active']}}}
        if 'partnerDevelopment' in request['query']:
            return {'data': {'shop': {'plan': {'partnerDevelopment': True}}}}
        if 'appSubscriptionCreate' in request['query']:
            BILLING['created'].append(request['variables'])
            return {'data': {'appSubscriptionCreate': {'userErrors': [], 'appSubscription': {'id': 'gid://shopify/AppSubscription/9', 'status': 'PENDING'},
                                                       'confirmationUrl': 'https://admin.shopify.com/store/factu/charges/9/confirm'}}}
        if 'appSubscriptionCancel' in request['query']:
            BILLING['cancelled'].append(request['variables']['id'])
            BILLING['active'] = []
            return {'data': {'appSubscriptionCancel': {'userErrors': [], 'appSubscription': {'id': request['variables']['id'], 'status': 'CANCELLED'}}}}
        return {'data': {'products': {'nodes': [{'title': 'Griffoir', 'handle': 'griffoir', 'description': '',
                                                  'onlineStoreUrl': 'https://pawzou.fr/products/griffoir', 'images': {'nodes': []}}]}}}
    raise AssertionError(url)


connectors.request_json = fake_provider
shopify_catalog.request_json = fake_shopify

PROBES = []


def google_error_location(error, message='Détail'):
    payload = b'\n' + bytes([len(error)]) + error.encode() + b'\x12' + bytes([len(message.encode())]) + message.encode()
    return 'https://accounts.google.com/signin/oauth/error?authError=' + base64.urlsafe_b64encode(payload).decode().rstrip('=')


def fake_probe(url, data=None, headers=None, method=None):
    """Réponses réelles observées des régies pour un code d'autorisation factice."""
    PROBES.append(url)
    body = data.decode() if data else ''
    if 'client_credentials' in url:
        return 200, {}, json.dumps({'access_token': '123456|app'})
    if 'graph.facebook.com' in url and 'fields=name' in url:
        return 200, {}, json.dumps({'name': 'Diffuséo', 'id': '123456'})
    if 'oauth2.googleapis.com/token' in url:
        assert diagnostics.FAKE_CODE in body
        return 400, {}, json.dumps({'error': 'invalid_grant'})
    if 'accounts.google.com/o/oauth2/v2/auth' in url:
        return 302, {'Location': google_error_location('redirect_uri_mismatch')}, ''
    if 'api.pinterest.com/v5/oauth/token' in url:
        return 400, {}, json.dumps({'code': 1, 'message': 'Invalid code'})
    if 'business-api.tiktok.com' in url:
        return 200, {}, json.dumps({'code': 40001, 'message': 'auth_code is invalid'})
    raise AssertionError('Sonde inattendue : ' + url)


diagnostics.probe = fake_probe


def b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


def id_token(shop, secret='shop-secret'):
    now = int(time.time())
    header = b64(json.dumps({'alg': 'HS256', 'typ': 'JWT'}).encode())
    payload = b64(json.dumps({'iss': f'https://{shop}/admin', 'dest': f'https://{shop}', 'aud': 'shop-key',
                              'sub': '1', 'exp': now + 60, 'nbf': now - 1, 'iat': now - 1}).encode())
    sig = b64(hmac.new(secret.encode(), f'{header}.{payload}'.encode(), hashlib.sha256).digest())
    return f'{header}.{payload}.{sig}'


def call(path, method='GET', body=None, shop=None, headers=None):
    hdrs = dict(headers or {})
    if shop:
        hdrs['Authorization'] = 'Bearer ' + id_token(shop)
    if method == 'POST':
        hdrs.setdefault('Origin', BASE)
        hdrs.setdefault('Content-Type', 'application/json')
    data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else (b'{}' if method == 'POST' else None))

    class NoRedirect(__import__('urllib.request').request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = __import__('urllib.request').request.build_opener(NoRedirect)
    try:
        with opener.open(Request(BASE + path, data=data, headers=hdrs, method=method), timeout=10) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except HTTPError as e:
        with e:
            return e.code, e.read().decode(), dict(e.headers)


def connect(provider, shop=None, code_param='code', code='abc'):
    if shop and not store.get_billing(shop):  # tests de connexion : forfait autorisant les 5 régies
        store.save_billing(shop, 'business', 'monthly', 'ACTIVE', 'gid://shopify/AppSubscription/0', True, None, None, time.time())
    status, body, _ = call(f'/api/connect/{provider}/start', 'POST', shop=shop)
    assert status == 200, body
    url = json.loads(body)['url']
    state = parse_qs(urlsplit(url).query)['state'][0]
    callback = urlsplit(connectors.callback_url(provider)).path
    return url, call(f'{callback}?' + urlencode({'state': state, code_param: code}))


def status_of(provider, shop=None):
    _, body, _ = call('/api/connections', shop=shop)
    return next(p for p in json.loads(body)['providers'] if p['id'] == provider)


def collect(shop, key, events, headers=None):
    payload = json.dumps({'shop': shop, 'key': key, 'events': events}).encode()
    request = Request(BASE + '/pixel/collect', data=payload, method='POST',
                      headers=dict({'Content-Type': 'text/plain'}, **(headers or {})))
    try:
        with urlopen(request) as response:
            return response.status, json.loads(response.read())
    except HTTPError as error:
        error.close()
        return error.code, None


def pixel_event(kind, client='visiteur-1', ts=None, path='/', **extra):
    stamp = ts if ts is not None else time.time()
    from datetime import datetime, timezone
    return dict({'n': kind, 'c': client, 'u': 'https://audience.myshopify.com' + path, 'h': 'audience.myshopify.com',
                 'ts': datetime.fromtimestamp(stamp, timezone.utc).isoformat()}, **extra)


class ConnexionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store.init()
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', PORT), partial(server.Handler, directory=str(ROOT)))
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_01_status_standalone(self):
        status, body, _ = call('/api/connections')
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data['shop'], 'local')
        self.assertTrue(all(p['configured'] for p in data['providers']))

    def test_02_google_offline_pkce_autoselect(self):
        url, (status, page, headers) = connect('google', shop='alpha.myshopify.com')
        q = parse_qs(urlsplit(url).query)
        self.assertEqual(q['access_type'], ['offline'])
        self.assertEqual(q['code_challenge_method'], ['S256'])
        self.assertIn('Compte connecté', page)
        self.assertIn("frame-ancestors 'none'", headers['Content-Security-Policy'])
        info = status_of('google', 'alpha.myshopify.com')
        self.assertTrue(info['connected'])
        self.assertEqual(info['selected'], '1234567890')  # compte unique sélectionné automatiquement
        self.assertEqual(info['last_result'], 'ok')

    def test_03_isolation_par_boutique(self):
        store.save_billing('beta.myshopify.com', 'starter', 'monthly', 'ACTIVE', 'gid://shopify/AppSubscription/3', True, None, None, time.time())
        self.assertFalse(status_of('google', 'beta.myshopify.com')['connected'])

    def test_04_refresh_automatique(self):
        shop = 'alpha.myshopify.com'
        conn = store.get_connection(shop, 'google')
        store.update_tokens(shop, 'google', conn['access_token'], None, time.time() - 10)
        self.assertEqual(connectors.valid_token(shop, 'google'), 'g-access-2')
        self.assertEqual(store.get_connection(shop, 'google')['refresh_token'], 'g-refresh')

    def test_05_meta_jeton_long(self):
        _, (status, page, _) = connect('meta', shop='alpha.myshopify.com')
        info = status_of('meta', 'alpha.myshopify.com')
        self.assertTrue(info['connected'])
        self.assertGreater(info['expires_at'], time.time() + 50 * 86400)
        self.assertEqual(store.get_connection('alpha.myshopify.com', 'meta')['access_token'], 'meta-long')

    def test_06_microsoft_liste_et_selection(self):
        url, _ = connect('microsoft', shop='alpha.myshopify.com')
        self.assertIn('offline_access', parse_qs(urlsplit(url).query)['scope'][0])
        info = status_of('microsoft', 'alpha.myshopify.com')
        self.assertEqual([a['id'] for a in info['accounts']], ['1', '2'])
        self.assertIsNone(info['selected'])
        status, _, _ = call('/api/connections/microsoft/account', 'POST', {'id': '2'}, shop='alpha.myshopify.com')
        self.assertEqual(status, 200)
        self.assertEqual(status_of('microsoft', 'alpha.myshopify.com')['selected'], '2')
        status, _, _ = call('/api/connections/microsoft/account', 'POST', {'id': '999'}, shop='alpha.myshopify.com')
        self.assertEqual(status, 400)

    def test_07_tiktok_et_pinterest(self):
        connect('tiktok', shop='alpha.myshopify.com', code_param='auth_code', code='tk-code')
        connect('pinterest', shop='alpha.myshopify.com')
        self.assertEqual(status_of('tiktok', 'alpha.myshopify.com')['selected'], '77')
        self.assertEqual(status_of('pinterest', 'alpha.myshopify.com')['selected'], 'p1')

    def test_08_state_reutilise_refuse(self):
        status, body, _ = call('/api/connect/google/start', 'POST', shop='alpha.myshopify.com')
        state = parse_qs(urlsplit(json.loads(body)['url']).query)['state'][0]
        call('/connect/google/callback?' + urlencode({'state': state, 'error': 'access_denied'}))
        self.assertEqual(status_of('google', 'alpha.myshopify.com')['last_result'], 'refus')
        _, page, _ = call('/connect/google/callback?' + urlencode({'state': state, 'code': 'x'}))
        self.assertIn('annulée ou expirée', page)

    def test_09_securite(self):
        status, _, _ = call('/api/connect/google/start', 'POST', shop='alpha.myshopify.com', headers={'Origin': 'https://evil.example'})
        self.assertEqual(status, 403)
        status, _, _ = call('/api/connections', headers={'Authorization': 'Bearer ' + id_token('alpha.myshopify.com', 'faux')})
        self.assertEqual(status, 401)

    def test_10_catalogue_jeton_expirant(self):
        SHOP_CALLS.clear()
        status, body, _ = call('/shopify/catalog', shop='gamma.myshopify.com')
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)['products'][0]['title'], 'Griffoir')
        call('/shopify/catalog', shop='gamma.myshopify.com')
        exchanges = [c for c in SHOP_CALLS if c[0].endswith('access_token')]
        self.assertEqual(len(exchanges), 1)  # jeton stocké réutilisé
        row = store.get_shop('gamma.myshopify.com')
        store.save_shop('gamma.myshopify.com', row['access_token'], row['refresh_token'], -10, 7776000, 'read_products')
        call('/shopify/catalog', shop='gamma.myshopify.com')
        self.assertIn('grant_type=refresh_token', SHOP_CALLS[-2][1])

    def test_11_page_shopify(self):
        query = {'shop': 'alpha.myshopify.com', 'host': 'YWRtaW4', 'embedded': '1', 'timestamp': '1'}
        msg = '&'.join(f'{k}={v}' for k, v in sorted(query.items()))
        query['hmac'] = hmac.new(b'shop-secret', msg.encode(), hashlib.sha256).hexdigest()
        status, page, headers = call('/shopify?' + urlencode(query))
        self.assertEqual(status, 200)
        self.assertIn('app-bridge.js', page)
        self.assertIn('https://alpha.myshopify.com', headers['Content-Security-Policy'])
        query['hmac'] = '0' * 64
        self.assertEqual(call('/shopify?' + urlencode(query))[0], 401)
        status, _, headers = call('/shopify?shop=alpha.myshopify.com')
        self.assertEqual(status, 302)
        self.assertIn('admin.shopify.com/store/alpha/apps/shop-key', headers['Location'])

    def test_12_webhook_desinstallation(self):
        body = json.dumps({'shop_domain': 'alpha.myshopify.com'}).encode()
        sig = base64.b64encode(hmac.new(b'shop-secret', body, hashlib.sha256).digest()).decode()
        base_headers = {'Content-Type': 'application/json', 'X-Shopify-Topic': 'app/uninstalled',
                        'X-Shopify-Shop-Domain': 'alpha.myshopify.com'}
        status, _, _ = call('/webhooks/shopify/app', 'POST', body, headers={**base_headers, 'X-Shopify-Hmac-Sha256': 'faux'})
        self.assertEqual(status, 401)
        status, _, _ = call('/webhooks/shopify/app', 'POST', body, headers={**base_headers, 'X-Shopify-Hmac-Sha256': sig})
        self.assertEqual(status, 200)
        self.assertIsNone(store.get_connection('alpha.myshopify.com', 'google'))
        for topic in ('customers/data_request', 'customers/redact', 'shop/redact'):
            status, _, _ = call('/webhooks/shopify/privacy', 'POST', body,
                                headers={**base_headers, 'X-Shopify-Topic': topic, 'X-Shopify-Hmac-Sha256': sig})
            self.assertEqual(status, 200, topic)

    def test_13_jetons_chiffres(self):
        connect('pinterest', shop='delta.myshopify.com')
        raw = store._db.execute("SELECT access_token FROM connections WHERE shop='delta.myshopify.com'").fetchone()[0]
        self.assertNotIn('pin-access', raw)

    def test_14_healthz_et_index(self):
        self.assertEqual(call('/healthz')[0], 200)
        status, page, _ = call('/')
        self.assertEqual(status, 200)
        self.assertIn('id="connectAll"', page)


    # ---- v52 : outils de connexion automatique ----------------------------------

    def test_15_diagnostic_automatique(self):
        connect('pinterest', shop='epsilon.myshopify.com')
        diagnostics.clear_cache()
        status, body, _ = call('/api/connections/diagnostic', shop='epsilon.myshopify.com')
        self.assertEqual(status, 200, body)
        rows = {r['provider']: {c['key']: c for c in r['checks']} for r in json.loads(body)['providers']}
        self.assertTrue(rows['meta']['credentials']['ok'])
        self.assertIn('Diffuséo', rows['meta']['credentials']['detail'])
        self.assertTrue(rows['google']['credentials']['ok'])
        self.assertFalse(rows['google']['redirect']['ok'])
        self.assertIn(connectors.callback_url('google'), rows['google']['redirect']['fix'])
        self.assertFalse(rows['microsoft']['credentials']['ok'])  # ID client non GUID
        self.assertTrue(rows['tiktok']['credentials']['ok'])
        self.assertTrue(rows['pinterest']['credentials']['ok'])
        self.assertTrue(rows['pinterest']['accounts']['ok'])
        self.assertIsNone(rows['meta']['accounts']['ok'])  # pas encore connecté
        self.assertNotIn('ps', [c.get('detail') for r in rows.values() for c in r.values()])
        # cache : un second GET ne recontacte pas les régies, un POST force le test
        count = len(PROBES)
        call('/api/connections/diagnostic', shop='epsilon.myshopify.com')
        self.assertEqual(len(PROBES), count)
        call('/api/connections/diagnostic?provider=google', 'POST', shop='epsilon.myshopify.com')
        self.assertGreater(len(PROBES), count)

    def test_16_identifiants_refuses(self):
        original = diagnostics.probe

        def refuse(url, data=None, headers=None, method=None):
            if 'oauth2.googleapis.com/token' in url:
                return 401, {}, json.dumps({'error': 'invalid_client'})
            if 'client_credentials' in url:
                return 400, {}, json.dumps({'error': {'message': 'Invalid Client ID', 'code': 101}})
            if 'tiktok' in url:
                return 200, {}, json.dumps({'code': 40002, 'message': 'The app_id does not exist or the secret key provided is incorrect.'})
            if 'pinterest' in url:
                return 401, {}, json.dumps({'code': 2, 'message': 'Authentication failed.'})
            return original(url, data, headers, method)
        diagnostics.probe = refuse
        try:
            for provider in ('google', 'meta', 'tiktok', 'pinterest'):
                check = diagnostics.check_credentials(provider)
                self.assertFalse(check['ok'], provider)
                self.assertTrue(check['fix'])
        finally:
            diagnostics.probe = original

    def test_17_revocation_detectee(self):
        shop = 'zeta.myshopify.com'
        connect('meta', shop=shop)
        self.assertTrue(status_of('meta', shop)['connected'])

        def revoked(url, data=None, headers=None, method=None):
            if 'adaccounts' in url:
                error = HTTPError(url, 400, 'Bad Request', {}, None)
                error.body = {'error': {'code': 190, 'message': 'Error validating access token'}}
                raise error
            return fake_provider(url, data, headers, method)
        connectors.request_json = revoked
        try:
            status, body, _ = call('/api/connections/verify', 'POST', shop=shop)
            self.assertEqual(json.loads(body)['results']['meta'], 'reconnexion')
        finally:
            connectors.request_json = fake_provider
        info = status_of('meta', shop)
        self.assertFalse(info['connected'])
        self.assertEqual(info['status'], 'reconnexion')
        self.assertEqual(info['last_check'], 'reconnexion')
        self.assertNotIn((shop, 'meta'), store.active_connections())
        connect('meta', shop=shop)  # reconnexion : l'état redevient normal
        self.assertTrue(status_of('meta', shop)['connected'])

    def test_18_panne_temporaire_sans_deconnexion(self):
        shop = 'zeta.myshopify.com'

        def down(url, data=None, headers=None, method=None):
            if 'adaccounts' in url:
                raise HTTPError(url, 503, 'Unavailable', {}, None)
            return fake_provider(url, data, headers, method)
        connectors.request_json = down
        try:
            self.assertEqual(connectors.verify_connection(shop, 'meta'), 'erreur')
        finally:
            connectors.request_json = fake_provider
        self.assertTrue(status_of('meta', shop)['connected'])

    def test_19_tiktok_jeton_revoque(self):
        shop = 'zeta.myshopify.com'
        connect('tiktok', shop=shop, code_param='auth_code', code='tk-code')

        def revoked(url, data=None, headers=None, method=None):
            if 'advertiser/get' in url:
                return {'code': 40105, 'message': 'Access token is invalid'}
            return fake_provider(url, data, headers, method)
        connectors.request_json = revoked
        try:
            self.assertEqual(connectors.verify_connection(shop, 'tiktok'), 'reconnexion')
        finally:
            connectors.request_json = fake_provider

    def test_20_pagination_des_comptes(self):
        def paged(url, data=None, headers=None, method=None):
            if 'adaccounts' in url:
                if 'after=' in url:
                    return {'data': [{'id': 'act_2', 'name': 'B'}]}
                return {'data': [{'id': 'act_1', 'name': 'A'}],
                        'paging': {'next': 'https://graph.facebook.com/v24.0/me/adaccounts?after=x'}}
            if 'ad_accounts' in url:
                if 'bookmark=' in url:
                    return {'items': [{'id': 'p2'}]}
                return {'items': [{'id': 'p1'}], 'bookmark': 'b1'}
            return fake_provider(url, data, headers, method)
        connectors.request_json = paged
        try:
            self.assertEqual([a['id'] for a in connectors.list_accounts('meta', 't')], ['act_1', 'act_2'])
            self.assertEqual([a['id'] for a in connectors.list_accounts('pinterest', 't')], ['p1', 'p2'])
        finally:
            connectors.request_json = fake_provider

    def test_21_assistant_fichier_google_et_cle(self):
        callback = 'https://diffuseo.exemple.com/connect/google/callback'
        path = Path(tempfile.mkdtemp()) / 'client_secret.json'
        path.write_text(json.dumps({'web': {'client_id': 'abc.apps.googleusercontent.com', 'client_secret': 'GOCSPX-x',
                                            'redirect_uris': [callback]}}), encoding='utf-8')
        self.assertEqual(setup_connections.load_google_client(str(path), callback),
                         ('abc.apps.googleusercontent.com', 'GOCSPX-x'))
        path.write_text(json.dumps({'installed': {'client_id': 'a', 'client_secret': 'b'}}), encoding='utf-8')
        with self.assertRaises(ValueError):
            setup_connections.load_google_client(str(path), callback)
        values = {}
        self.assertTrue(setup_connections.ensure_encryption_key(values))
        self.assertEqual(len(values['APP_ENCRYPTION_KEY']), 44)
        self.assertFalse(setup_connections.ensure_encryption_key(values))

    def test_22_google_client_introuvable(self):
        original = diagnostics.probe
        diagnostics.probe = lambda url, *a, **k: (302, {'Location': google_error_location('invalid_client')}, '')
        try:
            check = diagnostics.check_redirect('google')
        finally:
            diagnostics.probe = original
        self.assertFalse(check['ok'])
        self.assertIn('invalid_client', check['detail'])
        self.assertIn('Détail', check['detail'])


    def test_23_traductions_connexions(self):
        translations = json.loads((Path(connectors.__file__).parent / 'translations_connexions.json').read_text(encoding='utf-8'))
        index = (Path(connectors.__file__).parent / 'index.html').read_text(encoding='utf-8')
        for text, languages in translations.items():
            self.assertEqual(sorted(languages), ['de', 'en', 'it', 'pt', 'ru', 'zh'], text)
            self.assertIn(json.dumps(text, ensure_ascii=False), index)
        for message in connectors.MESSAGES.values():
            self.assertIn(message, translations)
        for label in ('Adresse publique HTTPS', 'Paramètres du serveur', 'Lecture des comptes publicitaires'):
            self.assertIn(label, translations)
        _, page, _ = call('/connect/google/callback?state=inconnu&code=x')
        for text in list(connectors.MESSAGES.values()) + ['Retour à Diffuséo Ads', 'Diffuséo Ads · Connexion']:
            self.assertTrue(translations[text]['de'].strip(), text)
        class Page:
            def reply(self, status, body, kind, headers):
                self.body = body.decode()
        for result, message in connectors.MESSAGES.items():
            handler = Page()
            connectors.render_callback(handler, 'google', result)
            for text in (message, 'Retour à Diffuséo Ads', 'Diffuséo Ads · Connexion'):
                self.assertIn(json.dumps(translations[text]['de']).replace('<', '\\u003c'), handler.body, result)
        self.assertIn('Authorization cancelled', page.decode() if isinstance(page, bytes) else page)

    def test_80_audience_classification(self):
        own = 'audience.myshopify.com'
        self.assertEqual(analytics.classify('https://x/?utm_source=facebook&utm_medium=cpc&utm_campaign=hiver', '', own)[:3],
                         ('Facebook', 'payant', 'hiver'))
        self.assertEqual(analytics.classify('https://x/?fbclid=abc', 'https://l.facebook.com/', own)[1], 'réseau social')
        self.assertEqual(analytics.classify('https://x/?gclid=abc', '', own)[:2], ('Google Ads', 'payant'))
        self.assertEqual(analytics.classify('https://x/', 'https://www.google.fr/', own)[1], 'recherche')
        self.assertEqual(analytics.classify('https://x/', '', own)[1], 'direct')
        self.assertEqual(analytics.classify('https://x/', 'https://audience.myshopify.com/collections/a', own)[1], 'direct')

    def test_81_audience_collect_security(self):
        shop = 'audience.myshopify.com'
        self.assertEqual(collect(shop, 'mauvaise-cle', [pixel_event('page')])[0], 403)
        self.assertEqual(collect('pas-une-boutique', analytics.pixel_key('pas-une-boutique'), [pixel_event('page')])[0], 403)
        self.assertEqual(collect(shop, analytics.pixel_key(shop), [])[0], 400)
        request = Request(BASE + '/pixel/collect', method='OPTIONS')
        with urlopen(request) as response:
            self.assertEqual(response.status, 204)
            self.assertEqual(response.headers['Access-Control-Allow-Origin'], '*')

    def test_82_audience_journey(self):
        shop = 'audience.myshopify.com'
        analytics.clear(shop)
        key = analytics.pixel_key(shop)
        start = time.time() - 3 * 3600
        geo = {'CF-IPCountry': 'SN', 'CF-IPCity': 'Dakar'}
        status, data = collect(shop, key, [
            pixel_event('page', ts=start, path='/?utm_source=tiktok&utm_medium=paid&utm_campaign=lancement'),
            pixel_event('collection', ts=start + 5, path='/collections/jouets', id='gid://shopify/Collection/9', name='Jouets'),
            pixel_event('page', ts=start + 60, path='/products/balle'),
            pixel_event('product', ts=start + 61, path='/products/balle', id='gid://shopify/Product/1', name='Balle', a=9.5),
            pixel_event('like', ts=start + 70, path='/products/balle', id='gid://shopify/Product/1', name='Balle'),
            pixel_event('cart_add', ts=start + 80, path='/products/balle', id='gid://shopify/Product/1', name='Balle',
                        q=2, a=19, cur='EUR'),
            pixel_event('subscribe', ts=start + 90, s='newsletter'),
            pixel_event('engagement', ts=start + 100, sec=40),
            pixel_event('page', ts=start + 120, path='/cart'),
        ], geo)
        self.assertEqual((status, data['kept']), (200, 9))
        purchase = pixel_event('purchase', client='visiteur-2', ts=start + 200, path='/checkouts/c/thank-you', order='1001',
                               a=25, cur='EUR', items=[{'id': 'gid://shopify/Product/2', 'name': 'Arbre', 'q': 1, 'a': 25}])
        self.assertEqual(collect(shop, key, [purchase])[0], 200)
        self.assertEqual(collect(shop, key, [purchase])[0], 200)  # doublon ignoré
        result = analytics.summary(shop, '7d', 'Europe/Paris')
        totals = result['totals']
        self.assertEqual(totals['visitors'], 2)
        self.assertEqual(totals['product_views'], 1)
        self.assertEqual(totals['collection_views'], 1)
        self.assertEqual((totals['cart_adds'], totals['abandoned']), (2, 1))
        self.assertEqual((totals['orders'], totals['revenue'], totals['items_sold']), (1, 25, 1))
        self.assertEqual((totals['likes'], totals['subscriptions']), (1, 1))
        self.assertEqual(result['sources'][0]['source'], 'TikTok')
        self.assertEqual(result['countries'][0]['code'], 'SN')
        self.assertEqual(result['cities'][0]['city'], 'Dakar')
        self.assertEqual(result['abandoned'][0]['items'][0]['title'], 'Balle')
        self.assertEqual(result['purchased'][0]['title'], 'Arbre')
        self.assertGreaterEqual(totals['avg_duration'], 40)
        # Panier récent : pas encore abandonné.
        analytics.clear(shop)
        collect(shop, key, [pixel_event('cart_add', ts=time.time() - 60, id='gid://shopify/Product/1', name='Balle', q=1, a=9)])
        self.assertEqual(analytics.summary(shop, '24h')['totals']['abandoned'], 0)

    def test_83_audience_out_of_order_and_redact(self):
        shop = 'audience.myshopify.com'
        analytics.clear(shop)
        key = analytics.pixel_key(shop)
        start = time.time() - 2 * 3600
        collect(shop, key, [pixel_event('page', ts=start + 30, path='/b')])
        collect(shop, key, [pixel_event('page', ts=start, path='/a')])
        self.assertEqual(analytics.summary(shop, '24h')['totals']['sessions'], 1)
        self.assertGreater(analytics.seed_demo(shop, count=20), 0)
        store.delete_shop(shop)
        self.assertEqual(analytics.summary(shop, '90d')['totals']['sessions'], 0)

    def test_84_audience_api_demo(self):
        status, body, _ = call('/api/analytics/summary?period=30d&tz=Europe/Paris')
        self.assertEqual(status, 200)
        self.assertIn('totals', json.loads(body))

    def test_85_audience_trend_previous_period(self):
        shop = 'tendance.myshopify.com'
        analytics.clear(shop)
        now = time.time()
        # 3 visiteurs sur les 7 derniers jours, 2 sur les 7 jours d'avant, 1 hors des deux périodes.
        events = [pixel_event('page', client='a', ts=now - 3600), pixel_event('page', client='b', ts=now - 2 * 86400),
                  pixel_event('page', client='c', ts=now - 5 * 86400), pixel_event('page', client='d', ts=now - 8 * 86400),
                  pixel_event('page', client='e', ts=now - 12 * 86400), pixel_event('page', client='f', ts=now - 20 * 86400)]
        for event in events:
            normalized = analytics.normalize(event, now + 1)
            normalized['ts'] = __import__('datetime').datetime.fromisoformat(event['ts']).timestamp()
            analytics.ingest(shop, [normalized], 'FR', 'Paris', now)
        trend = analytics.summary(shop, '7d', 'Europe/Paris', now=now + 1)['trend']
        self.assertEqual(trend['unit'], 'day')
        self.assertEqual(len(trend['points']), 7)
        self.assertEqual((trend['current']['visitors'], trend['previous']['visitors']), (3, 2))
        self.assertEqual(trend['change']['visitors'], 50.0)
        self.assertEqual(sum(p['visitors'] for p in trend['points']), 3)
        self.assertEqual(sum(p['prev_visitors'] for p in trend['points']), 2)
        self.assertTrue(trend['previous_complete'])
        hourly = analytics.trend(shop, '24h', 'UTC', now=now + 1)
        self.assertEqual((hourly['unit'], len(hourly['points']), hourly['current']['visitors']), ('hour', 24, 1))
        self.assertIsNone(analytics.trend('vide.myshopify.com', '30d')['change']['visitors'])
        self.assertFalse(analytics.trend(shop, '90d')['previous_complete'])

    def test_86_audience_drop_alert(self):
        alert = analytics._drop_alert(15, 32, True, [{'source': 'Google', 'current': 0, 'previous': 6, 'change': -100.0},
                                                    {'source': 'Facebook', 'current': 9, 'previous': 8, 'change': 12.5}])
        self.assertTrue(alert['active'])
        self.assertEqual((alert['change'], alert['lost']), (-53.1, 17))
        self.assertEqual([s['source'] for s in alert['sources']], ['Google'])
        self.assertTrue(analytics._drop_alert(80, 100, True, [])['active'])        # −20 % : seuil atteint
        self.assertFalse(analytics._drop_alert(81, 100, True, [])['active'])       # −19 %
        self.assertEqual(analytics._drop_alert(2, 8, True, [])['reason'], 'sample')  # trop peu de visiteurs
        self.assertEqual(analytics._drop_alert(0, 50, False, [])['reason'], 'incomplete')
        shop = 'baisse.myshopify.com'
        analytics.clear(shop)
        now = time.time()
        analytics.seed_demo(shop, now=now, drop=True)
        trend = analytics.summary(shop, '7d', 'Europe/Paris', now=now + 1)['trend']
        self.assertTrue(trend['alert']['active'])
        self.assertLessEqual(trend['alert']['change'], -20)
        analytics.clear(shop)
        analytics.seed_demo(shop, now=now)
        self.assertFalse(analytics.summary(shop, '7d', 'Europe/Paris', now=now + 1)['trend']['alert']['active'])

    def test_90_forfaits_et_remise_annuelle(self):
        import billing
        self.assertEqual([billing.PLANS[k]['monthly'] for k in billing.ORDER], [0, 19, 49, 99])
        self.assertEqual([billing.annual_price(k) for k in billing.ORDER[1:]], [189, 488, 986])
        for key in billing.ORDER[1:]:
            discount = 1 - billing.annual_price(key) / (billing.PLANS[key]['monthly'] * 12)
            self.assertAlmostEqual(discount, 0.17, delta=0.005)
        self.assertEqual(billing.parse_name(billing.subscription_name('pro', 'annual')), ('pro', 'annual'))
        self.assertEqual(billing.parse_name('Autre app'), (None, None))
        self.assertFalse((ROOT / 'payment_links.py').exists())
        index = (ROOT / 'index.html').read_text(encoding='utf-8')
        for word in ('buy.stripe.com', 'paypal.com', 'paymentDialog', '/payment-links'):
            self.assertNotIn(word, index)
        translations = json.loads((ROOT / 'translations_facturation.json').read_text(encoding='utf-8'))
        texts = [f for k in billing.ORDER for f in billing.PLANS[k]['features']] + [
                 'Votre forfait permet {count} régie(s). Passez au forfait {plan} pour en connecter davantage.',
                 'Période disponible à partir du forfait {plan}.', 'L’export CSV est inclus dans le forfait Business.',
                 'Facturation Shopify indisponible. Réessayez dans un instant.']
        for text in texts:
            self.assertEqual(sorted(translations[text]), ['de', 'en', 'it', 'pt', 'ru', 'zh'], text)
        for text, languages in translations.items():
            self.assertIn(json.dumps(text, ensure_ascii=False), index)
            self.assertTrue(all(value.strip() for value in languages.values()), text)

    def test_91_abonnement_shopify_essai_et_annuel(self):
        import billing
        shop = 'factu.myshopify.com'
        BILLING.update(active=[], created=[], cancelled=[])
        status, body, _ = call('/api/billing', shop=shop)
        data = json.loads(body)
        self.assertEqual((status, data['plan'], data['trial_days_left']), (200, 'free', 0))
        status, body, _ = call('/api/billing/subscribe', 'POST', {'plan': 'pro', 'interval': 'annual'}, shop=shop)
        self.assertEqual(status, 200, body)
        self.assertTrue(json.loads(body)['confirmation_url'].startswith('https://admin.shopify.com/'))
        sent = BILLING['created'][-1]
        pricing = sent['lineItems'][0]['plan']['appRecurringPricingDetails']
        self.assertEqual((pricing['price']['amount'], pricing['interval']), (488.0, 'ANNUAL'))
        self.assertEqual((sent['trialDays'], sent['test'], sent['name']), (0, True, 'Diffuséo Ads Pro (annuel)'))
        self.assertIn('/apps/shop-key', sent['returnUrl'])
        # Le marchand approuve : l'abonnement est actif depuis 3 jours.
        created = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 3 * 86400))
        BILLING['active'] = [{'id': 'gid://shopify/AppSubscription/9', 'name': 'Diffuséo Ads Pro (annuel)', 'status': 'ACTIVE',
                              'test': True, 'trialDays': 7, 'createdAt': created, 'currentPeriodEnd': None,
                              'lineItems': [{'plan': {'pricingDetails': {'__typename': 'AppRecurringPricing', 'interval': 'ANNUAL',
                                                                         'price': {'amount': '488.0', 'currencyCode': 'USD'}}}}]}]
        data = json.loads(call('/api/billing?refresh=1', shop=shop)[1])
        self.assertEqual((data['plan'], data['interval'], data['in_trial'], data['trial_days_left']), ('pro', 'annual', True, 0))
        self.assertTrue(billing.limits(shop)['voice'])
        # Passage au forfait Business mensuel : l'essai restant (4 jours) est repris, pas 7.
        call('/api/billing/subscribe', 'POST', {'plan': 'business', 'interval': 'monthly'}, shop=shop)
        self.assertEqual((BILLING['created'][-1]['trialDays'], BILLING['created'][-1]['lineItems'][0]['plan']
                          ['appRecurringPricingDetails']['price']['amount']), (0, 99.0))
        # Retour au forfait Gratuit sans contacter le support.
        status, body, _ = call('/api/billing/subscribe', 'POST', {'plan': 'free'}, shop=shop)
        self.assertEqual((status, json.loads(body)['plan']), (200, 'free'))
        self.assertEqual(BILLING['cancelled'], ['gid://shopify/AppSubscription/9'])
        # Réinstallation : l'essai déjà consommé n'est pas redonné ; shop/redact l'efface.
        store.delete_shop(shop, keep_trial=True)
        self.assertEqual(billing.trial_days_left(shop), 0)
        store.delete_shop(shop)
        self.assertEqual(billing.trial_days_left(shop), 0)
        self.assertEqual(call('/api/billing/subscribe', 'POST', {'plan': 'or'}, shop=shop)[0], 400)

    def test_free_access_unlocks_three_days_without_a_subscription(self):
        import billing

        shop = 'essai-gratuit.myshopify.com'
        store.delete_shop(shop)
        BILLING.update(active=[], created=[], cancelled=[])
        try:
            self.assertEqual(call('/api/analytics/summary?period=7d', shop=shop)[0], 402)
            status, body, _ = call('/api/billing/free-access', 'POST', {}, shop=shop)
            self.assertEqual(status, 200, body)
            trial = json.loads(body)['free_access']
            self.assertTrue(trial['active'])
            self.assertFalse(trial['available'])
            self.assertEqual(trial['days'], 3)
            self.assertEqual(trial['ends_at'] - store.free_access_started(shop), 3 * 86400)

            repeated = json.loads(call('/api/billing/free-access', 'POST', {}, shop=shop)[1])
            self.assertEqual(repeated['free_access'], trial)
            self.assertEqual(BILLING['created'], [])
            self.assertEqual(call('/api/analytics/summary?period=7d', shop=shop)[0], 200)

            store.delete_shop(shop, keep_trial=True)
            self.assertEqual(store.free_access_started(shop), trial['ends_at'] - 3 * 86400)
            self.assertFalse(billing.free_access(shop, now=trial['ends_at'])['active'])
            self.assertFalse(billing.free_access(shop, now=trial['ends_at'])['available'])
        finally:
            store.delete_shop(shop)

    def test_92_limites_des_forfaits(self):
        import billing
        shop = 'limite.myshopify.com'
        store.delete_shop(shop)
        # Sans abonnement : toute utilisation est bloquée (402).
        self.assertEqual(call('/api/analytics/summary?period=30d', shop=shop)[0], 402)
        self.assertEqual(call('/api/analytics/export.csv?period=7d', shop=shop)[0], 402)
        store.save_billing(shop, 'free', None, 'NONE', None, False, None, None, time.time())
        self.assertEqual(call('/api/connect/meta/start', 'POST', shop=shop)[0], 402)
        # Starter : 2 régies, la 3e est refusée.
        store.save_billing(shop, 'starter', 'monthly', 'ACTIVE', 'gid://s', True, None, None, time.time())
        self.assertEqual(call('/api/analytics/summary?period=30d', shop=shop)[0], 200)
        self.assertEqual(call('/api/analytics/summary?period=90d', shop=shop)[0], 403)
        store.save_connection(shop, 'google', 'tok', None, None, [{'id': '1', 'name': 'A'}])
        store.save_connection(shop, 'tiktok', 'tok', None, None, [{'id': '2', 'name': 'B'}])
        status, body, _ = call('/api/connect/meta/start', 'POST', shop=shop)
        self.assertEqual((status, json.loads(body)['upgrade']), (403, 'pro'))
        store.save_billing(shop, 'business', 'monthly', 'ACTIVE', 'gid://x', True, None, None, time.time())
        self.assertEqual(call('/api/connect/meta/start', 'POST', shop=shop)[0], 200)
        analytics.seed_demo(shop, count=20)
        status, body, headers = call('/api/analytics/export.csv?period=90d', shop=shop)
        self.assertEqual(status, 200)
        self.assertIn('text/csv', headers['Content-Type'])
        self.assertTrue(body.lstrip('\ufeff').startswith('debut;fin;'))
        # Webhook app_subscriptions/update : annulation côté Shopify -> forfait Gratuit.
        billing.handle_webhook(shop, {'app_subscription': {'admin_graphql_api_id': 'gid://x', 'name': 'Diffuséo Ads Business (mensuel)',
                                                           'status': 'CANCELLED'}})
        self.assertEqual(billing.current(shop)['plan'], 'free')
        self.assertEqual(billing.required_plan('history_days', 90), 'pro')
        self.assertEqual(billing.current('local')['plan'], billing.default_plan('local'))

    def test_94_routes_campagnes_meta_securisees(self):
        shop = 'campagnes.myshopify.com'
        store.save_billing(shop, 'starter', 'monthly', 'ACTIVE', 'gid://shopify/AppSubscription/4', True, None, None, time.time())
        self.assertEqual(call('/api/campaigns', headers={'Authorization': 'Bearer faux'})[0], 401)
        self.assertEqual(call('/api/campaigns/meta', 'POST', {}, shop=shop, headers={'Origin': 'https://evil.example'})[0], 403)
        status, body, _ = call('/api/campaigns', shop=shop)
        self.assertEqual((status, json.loads(body)['campaigns']), (200, []))
        status, body, _ = call('/api/campaigns/meta/pages', shop=shop)
        self.assertEqual(status, 409, body)
        self.assertIn('Connectez Meta', json.loads(body)['error'])
        self.assertEqual(call('/api/campaigns/meta/999/activate', 'POST', {}, shop=shop)[0], 404)
        self.assertEqual(call('/api/campaigns/meta/999/insights', 'POST', {}, shop=shop)[0], 404)
        self.assertEqual(call('/api/campaigns/meta', 'POST', b'x' * 10, shop=shop)[0], 413)

    def test_95_blocage_sans_abonnement(self):
        shop = 'bloque.myshopify.com'
        store.delete_shop(shop)
        for path, method in (('/api/connections', 'GET'), ('/api/campaigns', 'GET'), ('/api/analytics/summary?period=7d', 'GET'),
                             ('/api/connect/meta/start', 'POST'), ('/voice', 'POST')):
            status, body, _ = call(path, method, shop=shop)
            self.assertEqual(status, 402, path)
            self.assertTrue(json.loads(body)['subscription_required'], path)
        self.assertEqual(call('/api/billing', shop=shop)[0], 200)  # le choix du forfait reste accessible
        self.assertEqual(call('/healthz')[0], 200)
        store.save_billing(shop, 'pro', 'monthly', 'ACTIVE', 'gid://p', True, None, None, time.time())
        self.assertEqual(call('/api/connections', shop=shop)[0], 200)

    def test_93_pages_publiques_voix_et_langue(self):
        status, body, headers = call('/privacy?lang=en')
        self.assertEqual(status, 200)
        self.assertIn('text/html', headers['Content-Type'])
        self.assertIn('Privacy policy', body)
        self.assertIn('IP address', body)
        status, body, _ = call('/confidentialite', headers={'Accept-Language': 'fr-FR'})
        self.assertIn('Politique de confidentialité', body)
        self.assertIn(str(analytics.RETENTION_DAYS) + ' jours', body)
        self.assertIn('Support', call('/support')[1])
        # Voix off : forfait de la boutique, pas celui de la démo locale.
        shop = 'voix.myshopify.com'
        store.save_billing(shop, 'starter', 'monthly', 'ACTIVE', 'gid://v', True, None, None, time.time())
        self.assertEqual(call('/voice', 'POST', {'text': 'Bonjour', 'language': 'fr'}, shop=shop)[0], 403)
        status = call('/voice', 'POST', {'text': 'Bonjour', 'language': 'fr'}, headers={'Authorization': 'Bearer faux'})[0]
        self.assertEqual(status, 401)
        self.assertTrue(all(server.voice_rate_ok('rafale', now=120) for _ in range(server.VOICE_PER_MINUTE)))
        self.assertFalse(server.voice_rate_ok('rafale', now=120))
        self.assertTrue(server.voice_rate_ok('rafale', now=200))
        page = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn("get('locale')", page)
        self.assertIn('rel="icon"', page)
        self.assertNotIn("location.origin==='http://127.0.0.1:8765'", page)

if __name__ == '__main__':
    unittest.main(verbosity=2)
