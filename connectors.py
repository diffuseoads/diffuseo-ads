"""Connexion automatique des régies publicitaires (Meta, Google Ads, TikTok, Microsoft Ads, Pinterest).

- OAuth 2.0 avec state à usage unique, PKCE quand la régie l'accepte.
- Jetons chiffrés et isolés par boutique Shopify, conservés après redémarrage.
- Rafraîchissement automatique en arrière-plan (refresh_token, ou extension du jeton long Meta).
- Lecture automatique des comptes publicitaires et sélection automatique s'il n'y en a qu'un.
- Fonctionne dans l'iframe Shopify Admin : l'autorisation s'ouvre dans une fenêtre dédiée,
  qui notifie l'application par postMessage puis se ferme.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

import app_config as cfg
import store
from standalone_auth import authenticate_connections

MS_CM = 'https://clientcenter.api.bingads.microsoft.com/CustomerManagement/v13'

# Canaux distincts dans l'interface, autorisations OAuth partagées quand la régie l'impose.
CHANNEL_PROVIDERS = {
    'facebook': 'meta',
    'instagram': 'meta',
    'google_search': 'google',
    'youtube': 'google',
    'tiktok': 'tiktok',
    'microsoft_ads': 'microsoft',
    'pinterest_ads': 'pinterest',
}

PROVIDERS = {
    'meta': {'label': 'Meta · Facebook et Instagram', 'callback': '/meta/callback',
             'params': ['client_id', 'version'], 'secrets': ['META_APP_SECRET'],
             'scope': 'ads_read,ads_management,pages_show_list,pages_read_engagement'},
    'google': {'label': 'Google Ads · Search et YouTube', 'callback': '/connect/google/callback',
               'params': ['client_id', 'version'], 'secrets': ['GOOGLE_APP_SECRET'],
               'auth': 'https://accounts.google.com/o/oauth2/v2/auth', 'token': 'https://oauth2.googleapis.com/token',
               'scope': 'https://www.googleapis.com/auth/adwords', 'pkce': True},
    'tiktok': {'label': 'TikTok Ads', 'callback': '/connect/tiktok/callback',
               'params': ['client_id'], 'secrets': ['TIKTOK_APP_SECRET'],
               'auth': 'https://business-api.tiktok.com/portal/auth',
               'token': 'https://business-api.tiktok.com/open_api/v1.3/oauth2/access_token/'},
    'microsoft': {'label': 'Microsoft Ads', 'callback': '/connect/microsoft/callback',
                  'params': ['client_id'], 'secrets': ['MICROSOFT_APP_SECRET', 'MICROSOFT_DEVELOPER_TOKEN'],
                  'scope': 'https://ads.microsoft.com/msads.manage offline_access', 'pkce': True},
    'pinterest': {'label': 'Pinterest Ads', 'callback': '/connect/pinterest/callback',
                  'params': ['client_id'], 'secrets': ['PINTEREST_APP_SECRET'],
                  'auth': 'https://www.pinterest.com/oauth/', 'token': 'https://api.pinterest.com/v5/oauth/token',
                  'scope': 'ads:read,user_accounts:read'},
}
# Autorisations demandées, affichées au client avant l'ouverture de la fenêtre officielle de la régie.
PERMISSIONS = {
    'meta': ['Lire vos comptes publicitaires et leurs résultats',
             'Créer et gérer des campagnes sur vos comptes publicitaires (créées en pause)',
             'Lister vos Pages Facebook pour signer les annonces'],
    'google': ['Lire et gérer vos campagnes Google Ads'],
    'tiktok': ['Lire vos comptes publicitaires TikTok et leurs résultats'],
    'microsoft': ['Lire et gérer vos campagnes Microsoft Ads'],
    'pinterest': ['Lire vos comptes publicitaires Pinterest', 'Lire les informations de base de votre compte Pinterest'],
}
DEFAULT_VERSIONS = {'google': 'v26', 'meta': 'v24.0'}
TIKTOK_HOSTS = ('ads.tiktok.com', 'business-api.tiktok.com')
TIKTOK_TOKEN_ERRORS = (40100, 40104, 40105)  # jeton absent, invalide ou révoqué
MAX_PAGES = 20
HEALTH_INTERVAL = 6 * 3600  # vérification automatique des connexions toutes les 6 heures


def callback_url(provider):
    return cfg.BASE_URL + PROVIDERS[provider]['callback']


def callback_for_display(provider):
    return callback_url(provider)


def param(provider, key):
    return cfg.provider_value(provider, key) or (DEFAULT_VERSIONS.get(provider, '') if key == 'version' else '')


def microsoft_endpoints():
    tenant = cfg.env('MICROSOFT_TENANT') or 'common'
    base = f'https://login.microsoftonline.com/{tenant}/oauth2/v2.0'
    return base + '/authorize', base + '/token'


def tiktok_auth_url():
    return cfg.provider_value('tiktok', 'authorization_url') or PROVIDERS['tiktok']['auth']


def missing_settings(provider):
    spec = PROVIDERS[provider]
    missing = []
    for key in spec['params']:
        value = param(provider, key)
        env_name = f'{provider.upper()}_{key.upper()}'
        if not value:
            missing.append(env_name)
        elif provider == 'meta' and key == 'client_id' and not value.isdigit():
            missing.append(env_name + ' (chiffres uniquement)')
        elif key == 'version' and not re.fullmatch(r'v\d+\.\d+' if provider == 'meta' else r'v\d+', value):
            missing.append(env_name + (' (ex. v24.0)' if provider == 'meta' else ' (ex. v26)'))
    missing += [name for name in spec['secrets'] if not cfg.secret(name)]
    if provider == 'tiktok':
        uri = urlsplit(tiktok_auth_url())
        if uri.scheme != 'https' or uri.hostname not in TIKTOK_HOSTS or uri.fragment or uri.username:
            missing.append('TIKTOK_AUTHORIZATION_URL')
    return missing


def configured(provider):
    return not missing_settings(provider)


# ---- HTTP -----------------------------------------------------------------

class _MetaNoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(url, data=None, headers=None, method=None):
    request = Request(url, data=data, headers={'Accept': 'application/json', **(headers or {})}, method=method)
    try:
        # Ne jamais transmettre un jeton Graph ou un secret OAuth à une cible de redirection.
        opener = build_opener(_MetaNoRedirect()).open if urlsplit(url).hostname == 'graph.facebook.com' else urlopen
        with opener(request, timeout=15) as response:
            return json.load(response)
    except HTTPError as error:
        try:  # conserve le corps d'erreur pour reconnaître un jeton révoqué
            error.body = json.loads(error.read(65536) or b'{}')
        except (ValueError, OSError):
            error.body = {}
        finally:
            error.close()  # libère la connexion : le corps utile est conservé dans error.body
        raise


def is_auth_error(provider, error):
    """Vrai si l'erreur signifie que l'accès a été révoqué ou a expiré (reconnexion nécessaire)."""
    if isinstance(error, PermissionError):
        return True
    if not isinstance(error, HTTPError):
        return False
    body = getattr(error, 'body', None) or {}
    if error.code == 401:
        return True
    if provider == 'meta' and error.code in (400, 403):
        detail = body.get('error') if isinstance(body, dict) else None
        return isinstance(detail, dict) and detail.get('code') in (102, 190)
    return False


def form(fields):
    return urlencode(fields).encode()


def _expiry(seconds):
    try:
        return time.time() + float(seconds) if seconds else None
    except (TypeError, ValueError):
        return None


# ---- OAuth ----------------------------------------------------------------

def authorization_url(provider, state, verifier):
    spec, client_id, callback = PROVIDERS[provider], param(provider, 'client_id'), callback_url(provider)
    if provider == 'meta':
        return (f'https://www.facebook.com/{param("meta", "version")}/dialog/oauth?' +
                urlencode({'client_id': client_id, 'redirect_uri': callback, 'state': state,
                           'response_type': 'code', 'scope': spec['scope'], 'auth_type': 'rerequest'}))
    if provider == 'tiktok':
        parsed = urlsplit(tiktok_auth_url())
        query = {k: v[-1] for k, v in parse_qs(parsed.query).items()}
        query.update(app_id=client_id, state=state)
        query.setdefault('redirect_uri', callback)  # conserve l'URL enregistrée dans le portail TikTok
        return parsed._replace(query='').geturl() + '?' + urlencode(query)
    auth = microsoft_endpoints()[0] if provider == 'microsoft' else spec['auth']
    params = {'client_id': client_id, 'redirect_uri': callback, 'state': state,
              'response_type': 'code', 'scope': spec['scope']}
    if provider == 'google':
        params.update(access_type='offline', prompt='consent', include_granted_scopes='true')
    if provider == 'microsoft':
        params.update(prompt='select_account')
    if spec.get('pkce'):
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        params.update(code_challenge=challenge, code_challenge_method='S256')
    return auth + '?' + urlencode(params)


def exchange_code(provider, code, verifier):
    """Retourne (access_token, refresh_token, expires_at)."""
    client_id, secret = param(provider, 'client_id'), cfg.secret(provider.upper() + '_APP_SECRET')
    callback = callback_url(provider)
    if provider == 'meta':
        version = param('meta', 'version')
        short = request_json(f'https://graph.facebook.com/{version}/oauth/access_token?' + urlencode(
            {'client_id': client_id, 'client_secret': secret, 'redirect_uri': callback, 'code': code}))
        return meta_extend(short['access_token'])
    if provider == 'tiktok':
        result = request_json(PROVIDERS['tiktok']['token'],
                              json.dumps({'app_id': client_id, 'secret': secret, 'auth_code': code}).encode(),
                              {'Content-Type': 'application/json'})
        if result.get('code') != 0:
            raise ValueError('TikTok a refusé la demande.')
        return result['data']['access_token'], None, None  # jeton TikTok Marketing API sans expiration
    fields = {'grant_type': 'authorization_code', 'code': code, 'redirect_uri': callback}
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    if provider == 'pinterest':
        headers['Authorization'] = 'Basic ' + base64.b64encode(f'{client_id}:{secret}'.encode()).decode()
        endpoint = PROVIDERS['pinterest']['token']
    else:
        fields.update(client_id=client_id, client_secret=secret, code_verifier=verifier)
        endpoint = microsoft_endpoints()[1] if provider == 'microsoft' else PROVIDERS[provider]['token']
        if provider == 'microsoft':
            fields['scope'] = PROVIDERS['microsoft']['scope']
    result = request_json(endpoint, form(fields), headers)
    return result['access_token'], result.get('refresh_token'), _expiry(result.get('expires_in'))


def meta_extend(token):
    """Échange (ou prolonge) un jeton Meta en jeton longue durée (~60 jours)."""
    result = request_json(f'https://graph.facebook.com/{param("meta", "version")}/oauth/access_token?' + urlencode({
        'grant_type': 'fb_exchange_token', 'client_id': param('meta', 'client_id'),
        'client_secret': cfg.secret('META_APP_SECRET'), 'fb_exchange_token': token}))
    return result['access_token'], None, _expiry(result.get('expires_in') or 5184000)


def refresh_tokens(provider, connection):
    """Renouvelle les jetons sans intervention du marchand."""
    if provider == 'meta':
        return meta_extend(connection['access_token'])
    refresh = connection.get('refresh_token')
    if not refresh:
        raise PermissionError('Aucun jeton de renouvellement.')
    client_id, secret = param(provider, 'client_id'), cfg.secret(provider.upper() + '_APP_SECRET')
    fields = {'grant_type': 'refresh_token', 'refresh_token': refresh}
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    if provider == 'pinterest':
        headers['Authorization'] = 'Basic ' + base64.b64encode(f'{client_id}:{secret}'.encode()).decode()
        endpoint = PROVIDERS['pinterest']['token']
    else:
        fields.update(client_id=client_id, client_secret=secret)
        endpoint = microsoft_endpoints()[1] if provider == 'microsoft' else PROVIDERS[provider]['token']
        if provider == 'microsoft':
            fields['scope'] = PROVIDERS['microsoft']['scope']
    result = request_json(endpoint, form(fields), headers)
    return result['access_token'], result.get('refresh_token'), _expiry(result.get('expires_in'))


def list_accounts(provider, token):
    if provider == 'meta':
        base = f'https://graph.facebook.com/{param("meta", "version")}/me/adaccounts?'
        params = {'fields': 'id,name,account_status,currency', 'limit': 100}
        accounts, seen = [], set()
        for _ in range(MAX_PAGES):
            data = request_json(base + urlencode(params), headers={'Authorization': 'Bearer ' + token})
            rows = data.get('data')
            if not isinstance(rows, list):
                raise ValueError('Liste Meta incomplète.')
            accounts += [{'id': a['id'], 'name': a.get('name') or a['id'], 'currency': a.get('currency')}
                         for a in rows if re.fullmatch(r'act_\d{1,30}', str(a.get('id', '')))]
            paging = data.get('paging') or {}
            after = (paging.get('cursors') or {}).get('after')
            if not paging.get('next'):
                return accounts
            if not isinstance(after, str) or not after or after in seen or len(after) > 4096:
                raise ValueError('Pagination Meta invalide.')
            seen.add(after)
            params['after'] = after
        raise ValueError('Trop de comptes Meta.')
    if provider == 'google':
        headers = {'Authorization': 'Bearer ' + token}
        if cfg.secret('GOOGLE_DEVELOPER_TOKEN'):  # facultatif depuis le 9 septembre 2026
            headers['developer-token'] = cfg.secret('GOOGLE_DEVELOPER_TOKEN')
        data = request_json(f'https://googleads.googleapis.com/{param("google", "version")}/customers:listAccessibleCustomers',
                            headers=headers)
        ids = [name.split('/')[-1] for name in data.get('resourceNames', [])]
        return [{'id': i, 'name': f'{i[:3]}-{i[3:6]}-{i[6:]}' if len(i) == 10 else i} for i in ids]
    if provider == 'pinterest':
        accounts, bookmark = [], None
        for _ in range(MAX_PAGES):
            query = {'page_size': 100, **({'bookmark': bookmark} if bookmark else {})}
            data = request_json('https://api.pinterest.com/v5/ad_accounts?' + urlencode(query),
                                headers={'Authorization': 'Bearer ' + token})
            accounts += [{'id': a['id'], 'name': a.get('name') or a['id'], 'currency': a.get('currency')}
                         for a in data.get('items', [])]
            bookmark = data.get('bookmark')
            if not bookmark:
                break
        return accounts
    if provider == 'tiktok':
        query = urlencode({'app_id': param('tiktok', 'client_id'), 'secret': cfg.secret('TIKTOK_APP_SECRET')})
        data = request_json('https://business-api.tiktok.com/open_api/v1.3/oauth2/advertiser/get/?' + query,
                            headers={'Access-Token': token})
        if data.get('code') in TIKTOK_TOKEN_ERRORS:
            raise PermissionError('Jeton TikTok invalide ou révoqué.')
        if data.get('code') != 0:
            raise ValueError('Liste TikTok indisponible.')
        return [{'id': str(a['advertiser_id']), 'name': a.get('advertiser_name') or str(a['advertiser_id'])}
                for a in data['data'].get('list', [])]
    if provider == 'microsoft':
        headers = {'Authorization': 'Bearer ' + token, 'DeveloperToken': cfg.secret('MICROSOFT_DEVELOPER_TOKEN'),
                   'Content-Type': 'application/json'}
        user = request_json(MS_CM + '/User/Query', json.dumps({'UserId': None}).encode(), headers, 'POST')
        user_id = str(user['User']['Id'])
        data = request_json(MS_CM + '/Accounts/Search', json.dumps({
            'Predicates': [{'Field': 'UserId', 'Operator': 'Equals', 'Value': user_id}],
            'Ordering': None, 'PageInfo': {'Index': 0, 'Size': 100}}).encode(), headers, 'POST')
        return [{'id': str(a['Id']), 'name': a.get('Name') or str(a['Id']),
                 'customer_id': str(a.get('ParentCustomerId') or ''), 'currency': a.get('CurrencyCode')}
                for a in data.get('Accounts') or []]
    return []


# ---- Jetons valides et renouvellement automatique ---------------------------

_locks = {}
_locks_guard = threading.Lock()


def _lock_for(shop, provider):
    with _locks_guard:
        return _locks.setdefault((shop, provider), threading.Lock())


def needs_refresh(provider, connection, now=None):
    now = now or time.time()
    expires = connection.get('expires_at')
    if not expires:
        return False
    margin = 7 * 86400 if provider == 'meta' else 600
    return expires < now + margin


def valid_token(shop, provider):
    with _lock_for(shop, provider):
        connection = store.get_connection(shop, provider)
        if not connection or not connection['access_token']:
            return None
        if provider == 'meta' and not connection.get('meta_owner'):
            store.set_status(shop, provider, 'reconnexion')
            return None
        if needs_refresh(provider, connection):
            try:
                access, refresh, expires = refresh_tokens(provider, connection)
                store.update_tokens(shop, provider, access, refresh, expires)
                return access
            except (OSError, ValueError, KeyError, TypeError, PermissionError) as error:
                still_valid = (connection['expires_at'] or 0) > time.time()
                if not still_valid:
                    store.set_status(shop, provider, 'reconnexion')
                    log(provider, 'renouvellement', error)
                    return None
        return connection['access_token']


def refresh_loop(interval=600):
    while True:
        time.sleep(interval)
        try:
            for shop, provider in store.expiring_connections(time.time() + 8 * 86400):
                if not cfg.shopify_export_only(shop) and provider in PROVIDERS and configured(provider):
                    valid_token(shop, provider)
        except Exception as error:  # la boucle de fond ne doit jamais s'arrêter
            print('Renouvellement automatique : ' + type(error).__name__, flush=True)


_last_checks = {}


def verify_connection(shop, provider):
    """Vérifie une connexion existante : renouvelle le jeton, relit les comptes, détecte une révocation.

    Retourne 'ok', 'reconnexion' ou 'erreur' (régie momentanément indisponible, état conservé).
    """
    token = valid_token(shop, provider)
    if not token:
        result = 'reconnexion'
    else:
        try:
            store.set_accounts(shop, provider, list_accounts(provider, token))
            store.set_status(shop, provider, 'ok')
            result = 'ok'
        except (OSError, ValueError, KeyError, TypeError, PermissionError) as error:
            if is_auth_error(provider, error):
                store.set_status(shop, provider, 'reconnexion')
                result = 'reconnexion'
            else:
                result = 'erreur'
            log(provider, 'vérification automatique', error)
    _last_checks[(shop, provider)] = (result, time.time())
    return result


def health_loop(interval=HEALTH_INTERVAL, first_delay=120):
    time.sleep(first_delay)
    while True:
        try:
            for shop, provider in store.active_connections():
                if not cfg.shopify_export_only(shop) and provider in PROVIDERS and configured(provider):
                    verify_connection(shop, provider)
        except Exception as error:  # la surveillance ne doit jamais s'arrêter
            print('Vérification automatique : ' + type(error).__name__, flush=True)
        time.sleep(interval)


def start_background_refresh():
    threading.Thread(target=refresh_loop, name='token-refresh', daemon=True).start()
    threading.Thread(target=health_loop, name='connection-health', daemon=True).start()


def log(provider, step, error):
    detail = type(error).__name__
    if isinstance(error, HTTPError):
        detail = f'HTTP {error.code}'
    print(f'{provider} : {step} - {detail}', flush=True)


# ---- Routes -----------------------------------------------------------------

def shop_providers(shop):
    if cfg.shopify_export_only(shop) or cfg.google_review_shop(shop):
        return ('google', 'tiktok')
    return tuple(PROVIDERS)


def status_payload(shop):
    export_only = cfg.shopify_export_only(shop)
    rows = []
    for provider in shop_providers(shop):
        spec = PROVIDERS[provider]
        connection = None if export_only else store.get_connection(shop, provider)
        if provider == 'meta' and connection and not connection.get('meta_owner'):
            connection = {**connection, 'access_token': None, 'selected': None, 'accounts': [], 'status': 'reconnexion'}
        last = (None, 0) if export_only else _last_results.get((shop, provider), (None, 0))
        check = (None, 0) if export_only else _last_checks.get((shop, provider), (None, 0))
        rows.append({
            'last_check': check[0], 'checked_at': check[1],
            'last_result': last[0], 'last_result_at': last[1],
            'id': provider, 'label': spec['label'], 'configured': not export_only and configured(provider),
            'permissions': [] if export_only else PERMISSIONS.get(provider, []),
            'missing': [] if export_only else missing_settings(provider), 'callback': callback_url(provider),
            'connected': bool(connection and connection['access_token'] and connection['status'] != 'reconnexion'),
            'status': connection['status'] if connection else None,
            'accounts': connection['accounts'] if connection else [],
            'selected': connection['selected'] if connection else None,
            'expires_at': connection['expires_at'] if connection else None,
        })
    return {'shop': shop, 'base_url': cfg.BASE_URL, 'providers': rows,
            'export_only': export_only, 'google_review': not export_only and cfg.google_review_shop(shop)}


CALLBACK_PAGE = '''<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Diffuséo Ads · Connexion</title><style>body{font:16px system-ui,sans-serif;margin:40px;color:#1d2433}p{max-width:36em}</style>
<p id="m">__MESSAGE__</p><p id="back" hidden><a id="backlink" href="/#connections">Retour à Diffuséo Ads</a></p>
<script>const r=__DATA__,standalone=__STANDALONE__,t=__I18N__;
try{let l="";try{l=localStorage.getItem("diffuseo-language")||localStorage.getItem("autopilote-language")||"";}catch(e){}
l=(l||navigator.language||"fr").slice(0,2).toLowerCase();if(t.message[l]){document.documentElement.lang=l;
document.getElementById("m").textContent=t.message[l];document.getElementById("backlink").textContent=t.back[l]||t.back.fr;if(t.title[l])document.title=t.title[l];}}catch(e){}
try{if(window.opener)window.opener.postMessage(Object.assign({type:"diffuseo-oauth"},r),__ORIGIN__);}catch(e){}
setTimeout(()=>{try{window.close();}catch(e){}setTimeout(()=>{document.getElementById("back").hidden=false;
if(!window.opener&&standalone)location.replace("/?provider="+r.provider+"&result="+r.result+"#connections");},400);},window.opener?4000:1500);</script>'''

MESSAGES = {
    'ok': 'Compte connecté. Cette fenêtre va se fermer.',
    'vide': 'Autorisation obtenue, mais aucun compte publicitaire n’est accessible.',
    'refus': 'Autorisation annulée ou expirée. Relancez la connexion.',
    'jeton': 'La régie a refusé l’échange du jeton. Vérifiez les identifiants et l’URL de retour.',
    'comptes': 'Autorisation reçue, mais la lecture des comptes a été refusée.',
    'configuration': 'Cette régie n’est pas encore configurée sur le serveur.',
}


def _json_script(value):
    return json.dumps(value).replace('<', '\\u003c')


_TRANSLATIONS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'translations_connexions.json')
_translations = None


def callback_translation(text):
    """Traductions d'un texte de la fenêtre de retour (en, it, de, pt, ru)."""
    global _translations
    if _translations is None:
        try:
            with open(_TRANSLATIONS_FILE, encoding='utf-8') as source:
                _translations = json.load(source)
        except (OSError, ValueError):
            _translations = {}
    return _translations.get(text, {})


_last_results = {}


def render_callback(handler, provider, result, shop=None):
    if shop:
        _last_results[(shop, provider)] = (result, time.time())
    page = (CALLBACK_PAGE.replace('__MESSAGE__', MESSAGES[result])
            .replace('__I18N__', _json_script({'message': callback_translation(MESSAGES[result]),
                                               'back': callback_translation('Retour à Diffuséo Ads'),
                                               'title': callback_translation('Diffuséo Ads · Connexion')}))
            .replace('__DATA__', _json_script({'provider': provider, 'result': result}))
            .replace('__ORIGIN__', _json_script(cfg.BASE_URL))
            .replace('__STANDALONE__', 'true' if cfg.STANDALONE else 'false'))
    handler.reply(200, page.encode(), 'text/html; charset=utf-8',
                  {'Content-Security-Policy': "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'",
                   'Referrer-Policy': 'no-referrer'})
    return True


def handle_callback(handler, provider):
    if not configured(provider):
        return render_callback(handler, provider, 'configuration')
    query = parse_qs(urlsplit(handler.path).query)
    if provider == 'meta' and (len(query.get('state', [])) != 1 or len(query.get('code', [])) > 1 or 'auth_code' in query):
        return render_callback(handler, provider, 'refus')
    state = query.get('state', [''])[0]
    code = (query.get('auth_code') or query.get('code') or [''])[0]
    pending = store.pop_pending(state, provider) if state and state.isascii() and len(state) < 200 else None
    if not pending:
        return render_callback(handler, provider, 'refus')
    shop, verifier = pending
    if cfg.shopify_export_only(shop) or provider not in shop_providers(shop):
        return render_callback(handler, provider, 'configuration', shop)
    if not code:
        return render_callback(handler, provider, 'refus', shop)
    try:
        access, refresh, expires = exchange_code(provider, code, verifier)
    except (OSError, ValueError, KeyError, TypeError) as error:
        log(provider, 'échange du jeton', error)
        return render_callback(handler, provider, 'jeton', shop)
    if provider == 'meta':
        from meta_privacy import complete_oauth
        return complete_oauth(handler, shop, access, refresh, expires)
    try:
        accounts = list_accounts(provider, access)
    except (OSError, ValueError, KeyError, TypeError) as error:
        log(provider, 'lecture des comptes', error)
        store.save_connection(shop, provider, access, refresh, expires, [], status='comptes')
        return render_callback(handler, provider, 'comptes', shop)
    store.save_connection(shop, provider, access, refresh, expires, accounts)
    return render_callback(handler, provider, 'ok' if accounts else 'vide', shop)


def read_json(handler, limit=4096):
    try:
        size = int(handler.headers.get('Content-Length', '0'))
        if not 0 <= size <= limit:
            return None
        return json.loads(handler.rfile.read(size) or b'{}')
    except (ValueError, UnicodeError):
        return None


def route(handler, method):
    path = urlsplit(handler.path).path
    match = re.fullmatch(r'/(?:meta/callback|connect/(google|tiktok|microsoft|pinterest)/callback)/?', path)
    if match and method == 'GET':
        return handle_callback(handler, match.group(1) or 'meta')
    if not path.startswith('/api/conn'):
        return False
    if method == 'POST' and not cfg.origin_ok(handler.headers):
        handler.error_json(403, 'Origine non autorisée.')
        return True
    shop, id_token = authenticate_connections(handler)
    if not shop:
        handler.error_json(401, 'Authentification nécessaire : Shopify Admin ou accès direct sécurisé.')
        return True
    if method == 'POST' and id_token is None and not cfg.LOCAL:
        # Cookies administrateur : origine explicite obligatoire pour éviter les CSRF.
        if handler.headers.get('Origin') != cfg.BASE_URL:
            handler.error_json(403, 'Origine non autorisée.')
            return True
    if id_token is None and not cfg.LOCAL:
        import billing
        if billing.gate(handler, shop):
            return True
    if path == '/api/connections' and method == 'GET':
        handler.reply(200, json.dumps(status_payload(shop)).encode(), 'application/json')
        return True
    if cfg.shopify_export_only(shop):
        handler.error_json(404, 'Cette version prépare et exporte les annonces sans connexion publicitaire.')
        return True
    if path == '/api/connections/diagnostic' and method in ('GET', 'POST'):
        import diagnostics  # import tardif : diagnostics dépend de ce module
        query = parse_qs(urlsplit(handler.path).query)
        allowed = shop_providers(shop)
        wanted = [p for p in query.get('provider', []) if p in allowed] or list(allowed)
        fresh = method == 'POST'  # POST = nouveau test sans cache
        handler.reply(200, json.dumps(diagnostics.diagnose_all(shop, wanted, use_cache=not fresh)).encode(), 'application/json')
        return True
    if path == '/api/connections/verify' and method == 'POST':
        results = {p: verify_connection(shop, p) for p in shop_providers(shop)
                   if configured(p) and (store.get_connection(shop, p) or {}).get('access_token')}
        handler.reply(200, json.dumps({'results': results, **status_payload(shop)}).encode(), 'application/json')
        return True
    match = re.fullmatch(r'/api/(?:connect|connections)/(meta|google|tiktok|microsoft|pinterest)/(start|account|disconnect|sync)', path)
    if not match or method != 'POST':
        handler.error_json(404, 'Route inconnue.')
        return True
    provider, action = match.groups()
    if provider not in shop_providers(shop):
        handler.error_json(404, 'Cette régie est indisponible pour cette boutique.')
        return True
    if action == 'start':
        payload = read_json(handler)
        if not isinstance(payload, dict):
            handler.error_json(400, 'Requête de connexion invalide.')
            return True
        channel = payload.get('channel')
        if channel is not None and (not isinstance(channel, str) or CHANNEL_PROVIDERS.get(channel) != provider):
            handler.error_json(400, 'Canal et fournisseur OAuth incompatibles.')
            return True
        if not configured(provider):
            handler.error_json(409, 'Régie non configurée : ' + ', '.join(missing_settings(provider)))
            return True
        import billing
        allowed = billing.limits(shop)['providers']
        others = [p for p in store.active_providers(shop) if p != provider and p in shop_providers(shop)]
        if len(others) >= allowed:
            need = billing.required_plan('providers', len(others) + 1)
            handler.reply(403, json.dumps({'error': 'Votre forfait permet {count} régie(s). Passez au forfait {plan} pour en connecter davantage.',
                                           'params': {'count': allowed, 'plan': billing.PLANS[need]['name']},
                                           'upgrade': need}, ensure_ascii=False).encode(), 'application/json')
            return True
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        store.add_pending(state, shop, provider, verifier)
        handler.reply(200, json.dumps({
            'url': authorization_url(provider, state, verifier),
            'provider': provider, 'channel': channel,
        }).encode(), 'application/json')
        return True
    if action == 'account':
        body = read_json(handler) or {}
        ok = isinstance(body.get('id'), str) and store.select_account(shop, provider, body['id'])
        handler.reply(200 if ok else 400, json.dumps({'ok': bool(ok)}).encode(), 'application/json')
        return True
    if action == 'disconnect':
        store.delete_connection(shop, provider)
        handler.reply(200, b'{"ok":true}', 'application/json')
        return True
    token = valid_token(shop, provider)  # sync
    if not token:
        handler.error_json(409, 'Reconnexion requise.')
        return True
    result = verify_connection(shop, provider)
    if result == 'reconnexion':
        handler.error_json(409, 'Accès révoqué ou expiré : reconnexion requise.')
        return True
    if result != 'ok':
        handler.error_json(502, 'La régie n’a pas renvoyé la liste des comptes.')
        return True
    handler.reply(200, json.dumps(status_payload(shop)).encode(), 'application/json')
    return True
