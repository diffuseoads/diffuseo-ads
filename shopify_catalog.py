"""Shopify : authentification multi-boutique (jetons de session + jetons hors ligne expirants) et catalogue.

Les jetons d'accès Shopify ne quittent jamais le serveur. Ils sont chiffrés dans le stockage local.
"""
import base64
import hashlib
import hmac
import html
import json
import logging
import threading
import time
from urllib.error import HTTPError
from urllib.parse import parse_qsl, quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import app_config as cfg
import suite_discovery
import store

logger = logging.getLogger(__name__)
LOCAL_SHOP = 'local'
_refresh_locks = {}
_refresh_guard = threading.Lock()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def decode(value):
    return base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)


def verify_id_token(token, client_id, secret, now=None, *, log_rejection=False):
    """Retourne le domaine de la boutique si le jeton de session App Bridge est valide, sinon None."""
    def reject(reason):
        if log_rejection:
            logger.warning('Lancement Shopify refusé : %s', reason)
        return None

    try:
        if not token or len(token) > 8192:
            return reject('jeton absent ou trop long')
        header, payload, signature = token.split('.')
        if json.loads(decode(header)).get('alg') != 'HS256':
            return reject('algorithme non accepté')
        expected = hmac.new(secret.encode(), (header + '.' + payload).encode('ascii'), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, decode(signature)):
            return reject('signature HS256 non concordante')
        claims = json.loads(decode(payload))
        now = time.time() if now is None else now
        if any(type(claims.get(key)) is not int for key in ('iat', 'nbf', 'exp')):
            return reject('horodatages invalides')
        dest = urlsplit(str(claims.get('dest', '')))
        shop = (dest.hostname or '').lower()
        if dest.scheme != 'https' or not cfg.SHOP_HOST.fullmatch(shop):
            return reject('destination invalide')
        origin = 'https://' + shop
        valid = (claims.get('aud') == client_id and claims.get('iss') == origin + '/admin'
                 and claims['iat'] <= now + 5 and claims['nbf'] <= now + 5 and now < claims['exp']
                 and claims['iat'] <= claims['exp'] <= claims['iat'] + 120
                 and isinstance(claims.get('sub'), str) and bool(claims['sub']))
        if not valid or (cfg.SHOPIFY_ALLOWED_SHOPS and shop not in cfg.SHOPIFY_ALLOWED_SHOPS):
            return reject('claims invalides ou boutique non autorisée')
        return shop
    except (ValueError, UnicodeError, KeyError, TypeError, AttributeError):
        return reject('format du jeton invalide')


def verify_launch_hmac(query, secret):
    """Contrôle HMAC obligatoire pour une URL de lancement déclarée signée.

    Un HMAC absent, vide, en double, ou une clé de contexte en double ne
    constitue jamais une preuve d'authenticité. Le chargement de l'interface
    publique intégrée peut ensuite suivre un repli distinct et non authentifié ;
    les API privées vérifient toujours le jeton ID Shopify signé.
    """
    pairs = parse_qsl(query, keep_blank_values=True)
    signatures = [v for k, v in pairs if k == 'hmac']
    if not secret or len(signatures) != 1 or len(signatures[0]) != 64:
        return False
    if any(c not in '0123456789abcdefABCDEF' for c in signatures[0]):
        return False
    # Une clé dupliquée pourrait être interprétée différemment par un proxy,
    # le routeur et le vérificateur de signature.
    keys = [k for k, _ in pairs if k != 'signature']
    if len(keys) != len(set(keys)):
        return False
    kept = sorted((k, v) for k, v in pairs if k not in ('hmac', 'signature'))
    for message in ('&'.join(f'{k}={v}' for k, v in kept), urlencode(kept)):
        digest = hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(digest, signatures[0].lower()):
            return True
    return False


def request_json(url, data, headers):
    opener = build_opener(NoRedirect)
    with opener.open(Request(url, data=data, headers=headers), timeout=15) as response:
        return json.load(response)


def _token_request(shop, fields):
    fields = {'client_id': cfg.SHOPIFY_API_KEY, 'client_secret': cfg.SHOPIFY_API_SECRET, **fields}
    result = request_json(f'https://{shop}/admin/oauth/access_token', urlencode(fields).encode(),
                          {'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'})
    store.save_shop(shop, result['access_token'], result.get('refresh_token'), result.get('expires_in'),
                    result.get('refresh_token_expires_in'), result.get('scope'))
    return result['access_token']


def exchange_id_token(shop, id_token):
    """Token exchange : jeton hors ligne expirant (obligatoire pour les apps publiques)."""
    return _token_request(shop, {
        'grant_type': 'urn:ietf:params:oauth:grant-type:token-exchange',
        'subject_token': id_token, 'subject_token_type': 'urn:ietf:params:oauth:token-type:id_token',
        'requested_token_type': 'urn:shopify:params:oauth:token-type:offline-access-token',
        'expiring': '1'})


def refresh_shop(shop, refresh_token):
    return _token_request(shop, {'grant_type': 'refresh_token', 'refresh_token': refresh_token})


def admin_token(shop, id_token=None):
    """Jeton Admin API valide pour la boutique : stocké, rafraîchi ou renégocié automatiquement."""
    with _refresh_guard:
        lock = _refresh_locks.setdefault(shop, threading.Lock())
    with lock:  # un seul rafraîchissement simultané par boutique
        row = store.get_shop(shop)
        now = time.time()
        if row and row['access_token'] and (row['expires_at'] or 0) > now + 300:
            return row['access_token']
        if row and row['refresh_token'] and (row['refresh_expires_at'] or now + 1) > now:
            try:
                return refresh_shop(shop, row['refresh_token'])
            except HTTPError as error:
                if error.code != 401 or not id_token:
                    raise
        if id_token:
            return exchange_id_token(shop, id_token)
        raise PermissionError('Réouvrez l’application dans Shopify Admin pour renouveler l’accès.')


def graphql(shop, query, variables=None, id_token=None):
    token = admin_token(shop, id_token)
    result = request_json(f'https://{shop}/admin/api/{cfg.SHOPIFY_API_VERSION}/graphql.json',
                          json.dumps({'query': query, 'variables': variables or {}}).encode(),
                          {'Content-Type': 'application/json', 'X-Shopify-Access-Token': token})
    if result.get('errors'):
        raise ValueError('Shopify a refusé la requête.')
    return result['data']


def authenticate(handler):
    """Identifie la boutique à partir du jeton de session. Retourne (shop, id_token) ou (None, None)."""
    auth = handler.headers.get('Authorization', '')
    if auth.startswith('Bearer ') and cfg.SHOPIFY_API_KEY and cfg.SHOPIFY_API_SECRET:
        token = auth[7:].strip()
        shop = verify_id_token(token, cfg.SHOPIFY_API_KEY, cfg.SHOPIFY_API_SECRET)
        if shop:
            return shop, token
        return None, None
    if not auth:
        from saas_auth import authenticated as saas_authenticated
        tenant = saas_authenticated(handler)
        if tenant:
            return tenant, None
    if not auth and cfg.STANDALONE:
        return LOCAL_SHOP, None
    return None, None


PRODUCTS_QUERY = ('{ shop { myshopifyDomain primaryDomain { url } } '
                  'products(first: 100, sortKey: TITLE, query: "status:active") { nodes { title handle description '
                  'onlineStoreUrl images(first: 6) { nodes { url } } } } }')


def shop_products(data, shop):
    """Produits actifs avec une adresse de fiche : onlineStoreUrl, sinon domaine principal + handle."""
    info = data.get('shop') or {}
    base = ((info.get('primaryDomain') or {}).get('url') or 'https://' + (info.get('myshopifyDomain') or shop)).rstrip('/')
    products = []
    for item in data['products']['nodes']:
        url = item.get('onlineStoreUrl') or (f"{base}/products/{quote(item['handle'])}" if item.get('handle') else None)
        if url:
            products.append({**item, 'onlineStoreUrl': url})
    hosts = sorted({urlsplit(p['onlineStoreUrl']).hostname for p in products} | {urlsplit(base).hostname, shop})
    return products, hosts


def valid_embedded_host(host):
    """Shopify admin host (base64url). A host hint is NOT authentication.

    Used only to serve the public App Bridge bootstrap when an incoming
    launcher HMAC is malformed. Every private API still requires a verified
    Shopify ID token; no authenticated shop data is embedded in the HTML.
    """
    if not host or len(host) > 1024:
        return False
    try:
        decoded = decode(host).decode('utf-8')
        if any(c in decoded for c in ('?', '#', '@', '\\\\')):
            return False
        url = urlsplit('https://' + decoded)
        if url.port is not None or url.username or url.password:
            return False
        if url.hostname == 'admin.shopify.com':
            return url.path.startswith('/store/') and len(url.path.split('/')[2]) > 0
        # Older Shopify admin embed host format.
        if cfg.SHOP_HOST.fullmatch(url.hostname or ''):
            return url.path == '/admin' or url.path.startswith('/admin/')
    except (ValueError, UnicodeError, AttributeError):
        return False
    return False


def handle_catalog(handler):
    path = urlsplit(handler.path)
    if path.path not in ('/shopify', '/shopify/catalog'):
        return False
    if not cfg.SHOPIFY_API_KEY or not cfg.SHOPIFY_API_SECRET:
        handler.error_json(503, 'Définissez SHOPIFY_API_KEY et SHOPIFY_API_SECRET.')
        return True
    if path.path == '/shopify':
        params = dict(parse_qsl(path.query))
        shop = params.get('shop', '').lower()
        if not cfg.SHOP_HOST.fullmatch(shop) or (cfg.SHOPIFY_ALLOWED_SHOPS and shop not in cfg.SHOPIFY_ALLOWED_SHOPS):
            handler.error_json(403, 'Boutique non autorisée.')
            return True
        embedded = params.get('embedded') == '1'
        # Une URL directe sans signature peut UNIQUEMENT rediriger vers
        # Shopify Admin (pas d'interface ni de session délivrée par ce chemin).
        if not embedded and 'host' not in params and not params.get('hmac'):
            store_name = shop.split('.', 1)[0]
            handler.send_response(302)
            handler.send_header('Location', f'https://admin.shopify.com/store/{quote(store_name)}/apps/{quote(cfg.SHOPIFY_API_KEY)}')
            handler.send_header('Content-Length', '0')
            handler.end_headers()
            return True
        launch_shop = None
        if embedded and params.get('id_token'):
            launch_shop = verify_id_token(params['id_token'], cfg.SHOPIFY_API_KEY,
                                          cfg.SHOPIFY_API_SECRET, log_rejection=True)
        launch_signed = launch_shop == shop or verify_launch_hmac(path.query, cfg.SHOPIFY_API_SECRET)
        if not launch_signed:
            # L'URL d'entrée Shopify peut être réécrite après sa signature.
            # Ne jamais traiter le host comme une preuve de session, mais on
            # peut servir l'interface PUBLIQUE dans un iframe Shopify reconnu :
            # les appels aux données exigent ensuite un ID token signé.
            if not (embedded and valid_embedded_host(params.get('host'))):
                handler.error_json(401, 'Signature Shopify invalide.')
                return True
            logger.warning('Lancement Shopify : URL HMAC invalide, interface publique App Bridge uniquement.')
        page = (cfg.ROOT / 'index.html').read_text(encoding='utf-8')
        page = page.replace('<!-- SHOPIFY_APP_BRIDGE -->',
                            '<meta name="shopify-api-key" content="' + html.escape(cfg.SHOPIFY_API_KEY, quote=True) + '">'
                            '<script src="https://cdn.shopify.com/shopifycloud/app-bridge.js"></script>', 1)
        export_mode = ' data-shopify-export-only="true"' if cfg.shopify_export_only(shop) else ''
        page = page.replace('<body>', f'<body data-shopify-embedded="true"{export_mode}>', 1)
        # Global opt-in only after written Shopify App Review clearance.
        page = suite_discovery.render(page, approved=cfg.env('ADS_SUITE_DISCOVERY_SHOPIFY_APPROVED') == '1')
        handler.reply(200, page.encode(), 'text/html; charset=utf-8',
                      {'Content-Security-Policy': f'frame-ancestors https://{shop} https://admin.shopify.com'})
        return True
    shop, id_token = authenticate(handler)
    if not shop or shop == LOCAL_SHOP or not cfg.SHOP_HOST.fullmatch(shop):
        handler.error_json(401, 'Session Shopify invalide ou expirée.')
        return True
    try:
        products, hosts = shop_products(graphql(shop, PRODUCTS_QUERY, id_token=id_token), shop)
        handler.reply(200, json.dumps({'products': products, 'hosts': hosts}).encode(), 'application/json')
    except PermissionError as error:
        handler.error_json(401, str(error))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        handler.error_json(502, 'Catalogue indisponible. Vérifiez l’installation et l’autorisation read_products.')
    return True
