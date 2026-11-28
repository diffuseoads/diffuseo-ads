"""Diagnostic automatique des connexions aux régies, sans intervention du marchand.

Pour chaque régie, le serveur vérifie lui-même :
  1. que la configuration est complète et bien formée ;
  2. que l'adresse publique (APP_URL) répond en HTTPS ;
  3. que la régie reconnaît l'ID client et le secret (requête d'essai avec un code factice :
     la régie distingue « client inconnu / secret faux » de « code invalide ») ;
  4. que l'URL de retour est bien enregistrée chez la régie (Google le signale avant toute connexion) ;
  5. si un compte est déjà connecté : que le jeton et le jeton développeur permettent de lire les comptes.

Chaque contrôle renvoie ok=True (validé), ok=False (bloquant, avec la correction à faire) ou
ok=None (non vérifiable automatiquement pour cette régie). Aucun secret n'est renvoyé.
"""
import base64
import json
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import app_config as cfg
import connectors
import store

FAKE_CODE = 'diffuseo-diagnostic-code-invalide'
CACHE_SECONDS = 300
CONSOLES = {
    'meta': 'https://developers.facebook.com/apps/',
    'google': 'https://console.cloud.google.com/apis/credentials',
    'tiktok': 'https://business-api.tiktok.com/portal/apps',
    'microsoft': 'https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade',
    'pinterest': 'https://developers.pinterest.com/apps/',
}
_cache = {}
_cache_lock = threading.Lock()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = build_opener(_NoRedirect)


def probe(url, data=None, headers=None, method=None):
    """Requête HTTP sans suivre les redirections. Retourne (statut, en-têtes, corps texte)."""
    request = Request(url, data=data, headers={'Accept': 'application/json', 'User-Agent': 'DiffuseoAds-diagnostic',
                                               **(headers or {})}, method=method)
    try:
        with _opener.open(request, timeout=12) as response:
            return response.status, dict(response.headers), response.read(65536).decode('utf-8', 'replace')
    except HTTPError as error:
        with error:
            return error.code, dict(error.headers or {}), error.read(65536).decode('utf-8', 'replace')


def _check(key, label, ok, detail='', fix='', **params):
    """Les textes sont des modèles en français ({param}) : le CLI affiche detail/fix, l'interface
    traduit detail_t/fix_t avec params dans la langue choisie."""
    params = {k: str(v) for k, v in params.items()}
    return {'key': key, 'label': label, 'ok': ok, 'detail': detail.format(**params), 'fix': fix.format(**params),
            'detail_t': detail, 'fix_t': fix, 'params': params}


def _json(text):
    try:
        return json.loads(text)
    except ValueError:
        return {}


# ---- Contrôles communs -------------------------------------------------------

def check_public_url():
    if cfg.LOCAL:
        return _check('public', 'Adresse publique HTTPS', None,
                      'Adresse locale : les régies ne pourront pas revenir sur {url}',
                      'Utilisez un tunnel HTTPS ou déployez le serveur, puis définissez APP_URL.', url=cfg.BASE_URL)
    try:
        status, _, body = probe(cfg.BASE_URL + '/healthz')
    except (URLError, OSError) as error:
        return _check('public', 'Adresse publique HTTPS', False, '{url} injoignable ({error}).',
                      'Vérifiez le déploiement, le DNS et le certificat HTTPS de APP_URL.',
                      url=cfg.BASE_URL, error=type(error).__name__)
    if status == 200 and _json(body).get('ok') is True:
        return _check('public', 'Adresse publique HTTPS', True, '{url} répond.', url=cfg.BASE_URL)
    return _check('public', 'Adresse publique HTTPS', False, '{url}/healthz a répondu HTTP {status}.',
                  'APP_URL doit pointer vers ce serveur Diffuséo Ads.', url=cfg.BASE_URL, status=status)


def check_settings(provider):
    missing = connectors.missing_settings(provider)
    if missing:
        return _check('settings', 'Paramètres du serveur', False, 'Manquants ou invalides : {missing}',
                      'Lancez Configurer-Connexions (setup_connections.py) ou complétez les variables de l’hébergeur.',
                      missing=', '.join(missing))
    return _check('settings', 'Paramètres du serveur', True, 'Complets.')


# ---- Identifiants client, par régie ------------------------------------------

def check_credentials(provider):
    client_id = connectors.param(provider, 'client_id')
    secret = cfg.secret(provider.upper() + '_APP_SECRET')
    callback = connectors.callback_url(provider)
    label = 'ID client et secret reconnus par la régie'
    refused = 'La régie refuse l’ID client ou le secret ({message}).'
    fix = 'Recopiez l’ID client et le secret depuis {console}'
    console = CONSOLES[provider]
    unexpected = 'Réponse inattendue de la régie (HTTP {status}).'
    try:
        if provider == 'meta':
            status, _, body = probe(f'https://graph.facebook.com/{connectors.param("meta", "version")}/oauth/access_token?' +
                                    urlencode({'client_id': client_id, 'client_secret': secret, 'grant_type': 'client_credentials'}))
            data = _json(body)
            if status == 200 and data.get('access_token'):
                name = ''
                try:
                    _, _, app = probe(f'https://graph.facebook.com/{connectors.param("meta", "version")}/{client_id}?' +
                                      urlencode({'fields': 'name', 'access_token': data['access_token']}))
                    name = _json(app).get('name') or ''
                except (URLError, OSError):
                    pass
                if name:
                    return _check('credentials', label, True, 'Application Meta « {name} » reconnue.', name=name)
                return _check('credentials', label, True, 'Application Meta reconnue.')
            message = (data.get('error') or {}).get('message') or f'HTTP {status}'
            return _check('credentials', label, False, refused, fix, message=message, console=console)

        if provider == 'google':
            status, _, body = probe(connectors.PROVIDERS['google']['token'], urlencode({
                'grant_type': 'authorization_code', 'code': FAKE_CODE, 'client_id': client_id,
                'client_secret': secret, 'redirect_uri': callback}).encode(),
                {'Content-Type': 'application/x-www-form-urlencoded'})
            error = _json(body).get('error')
            if error == 'invalid_grant':
                return _check('credentials', label, True, 'Client OAuth Google reconnu.')
            if error in ('invalid_client', 'unauthorized_client'):
                return _check('credentials', label, False, refused, fix, message=error, console=console)
            if error == 'redirect_uri_mismatch':
                return _check('credentials', label, True, 'Client reconnu (URL de retour à vérifier).')
            return _check('credentials', label, None, unexpected, status=status)

        if provider == 'pinterest':
            basic = base64.b64encode(f'{client_id}:{secret}'.encode()).decode()
            status, _, body = probe(connectors.PROVIDERS['pinterest']['token'], urlencode({
                'grant_type': 'authorization_code', 'code': FAKE_CODE, 'redirect_uri': callback}).encode(),
                {'Content-Type': 'application/x-www-form-urlencoded', 'Authorization': 'Basic ' + basic})
            if status == 401:
                return _check('credentials', label, False, refused, fix,
                              message=_json(body).get('message') or 'HTTP 401', console=console)
            if 400 <= status < 500:
                return _check('credentials', label, True, 'Application Pinterest reconnue.')
            return _check('credentials', label, None, unexpected, status=status)

        if provider == 'tiktok':
            status, _, body = probe(connectors.PROVIDERS['tiktok']['token'],
                                    json.dumps({'app_id': client_id, 'secret': secret, 'auth_code': FAKE_CODE}).encode(),
                                    {'Content-Type': 'application/json'})
            data = _json(body)
            message = str(data.get('message') or '')
            if data.get('code') == 40002 or re.search(r'app_id|secret', message, re.I):
                return _check('credentials', label, False, refused, fix, message=message[:160], console=console)
            if data.get('code') not in (None, 0):
                return _check('credentials', label, True, 'Application TikTok reconnue (code d’essai refusé comme prévu).')
            return _check('credentials', label, None, unexpected, status=status)

        if provider == 'microsoft':
            ok = bool(re.fullmatch(r'[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}', client_id))
            if not ok:
                return _check('credentials', label, False, 'MICROSOFT_CLIENT_ID doit être un identifiant d’application (GUID).',
                              'Azure > Inscriptions d’applications > ID d’application (client).')
            return _check('credentials', label, None, 'Format valide. Microsoft ne permet de tester le secret '
                          'qu’au moment de la première connexion.')
    except (URLError, OSError) as error:
        return _check('credentials', label, None, 'Régie injoignable ({error}). Nouvel essai plus tard.',
                      error=type(error).__name__)
    return _check('credentials', label, None)


def _google_auth_error(location):
    """Décode le paramètre authError de Google (protobuf : 1 = code, 2 = message). Retourne (code, message)."""
    query = parse_qs(urlsplit(location).query)
    raw = (query.get('authError') or [''])[0]
    try:
        data = base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4))
    except ValueError:
        return 'erreur', ''
    fields, i = {}, 0
    while i + 1 < len(data) and data[i] in (0x0a, 0x12):
        tag, size = data[i], data[i + 1]
        fields[tag] = data[i + 2:i + 2 + size].decode('utf-8', 'replace')
        i += 2 + size
    return fields.get(0x0a) or 'erreur', fields.get(0x12, '')[:200]


def check_redirect(provider):
    label = 'URL de retour enregistrée chez la régie'
    callback = connectors.callback_url(provider)
    if provider != 'google':
        return _check('redirect', label, None, 'Vérification automatique impossible pour cette régie. Adresse attendue : {callback}',
                      'Enregistrez exactement cette adresse dans {console}', callback=callback, console=CONSOLES[provider])
    url = connectors.authorization_url('google', 'diagnostic', 'diagnostic-verifier-' + 'x' * 30)
    try:
        status, headers, _ = probe(url)
    except (URLError, OSError) as error:
        return _check('redirect', label, None, 'Régie injoignable ({error}). Nouvel essai plus tard.',
                      error=type(error).__name__)
    location = next((v for k, v in headers.items() if k.lower() == 'location'), '')
    if status in (301, 302, 303) and '/oauth/error' in location:
        error, message = _google_auth_error(location)
        if error == 'redirect_uri_mismatch':
            return _check('redirect', label, False, 'Google ne connaît pas {callback}',
                          'Console Google Cloud > Identifiants > votre client OAuth Web > URI de redirection autorisés : ajoutez {callback}',
                          callback=callback)
        return _check('redirect', label, False, 'Google refuse l’autorisation ({error}).',
                      'Vérifiez le client OAuth (type « Application Web »), l’écran de consentement et l’activation de Google Ads API.',
                      error=error + (' : ' + message if message else ''))
    if status in (200, 301, 302, 303):
        return _check('redirect', label, True, '{callback}', callback=callback)
    return _check('redirect', label, None, 'Réponse inattendue de la régie (HTTP {status}).', status=status)


def check_account_access(shop, provider):
    label = 'Lecture des comptes publicitaires'
    connection = store.get_connection(shop, provider) if shop else None
    if not connection or not connection.get('access_token'):
        hint = {'google': ' Le jeton développeur Google Ads sera testé à ce moment-là.',
                'microsoft': ' Le secret et le developer token Microsoft seront testés à ce moment-là.'}.get(provider, '')
        return _check('accounts', label, None, 'Pas encore connecté.' + hint)
    token = connectors.valid_token(shop, provider)
    if not token:
        return _check('accounts', label, False, 'Accès expiré ou révoqué.', 'Cliquez sur Reconnecter.')
    try:
        accounts = connectors.list_accounts(provider, token)
    except HTTPError as error:
        fix = {'google': 'Vérifiez GOOGLE_DEVELOPER_TOKEN (niveau d’accès Basic ou Standard).',
               'microsoft': 'Vérifiez MICROSOFT_DEVELOPER_TOKEN et l’accès du compte Microsoft Advertising.'}.get(
            provider, 'Reconnectez la régie et acceptez toutes les autorisations demandées.')
        return _check('accounts', label, False, 'La régie a refusé la lecture (HTTP {status}).', fix, status=error.code)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return _check('accounts', label, False, 'Lecture impossible ({error}).', 'Reconnectez la régie.',
                      error=type(error).__name__)
    store.set_accounts(shop, provider, accounts)
    store.set_status(shop, provider, 'ok')
    if accounts:
        return _check('accounts', label, True, '{count} compte(s) accessible(s).', count=len(accounts))
    return _check('accounts', label, False, 'Aucun compte publicitaire accessible.',
                  'Créez un compte publicitaire ou demandez l’accès à l’administrateur du compte.')


# ---- Synthèse ----------------------------------------------------------------

def diagnose_provider(provider, shop=None, public=None, use_cache=True):
    key = (provider, shop)
    with _cache_lock:
        cached = _cache.get(key)
    if use_cache and cached and cached['checked_at'] > time.time() - CACHE_SECONDS:
        return cached
    checks = [check_settings(provider)]
    if public:
        checks.append(public)
    if checks[0]['ok']:
        credentials = check_credentials(provider)
        redirect = check_redirect(provider) if credentials['ok'] is not False else _check(
            'redirect', 'URL de retour enregistrée chez la régie', None,
            'Corrigez d’abord l’ID client et le secret. Adresse attendue : {callback}', callback=connectors.callback_url(provider))
        checks += [credentials, redirect, check_account_access(shop, provider)]
    blocking = [c for c in checks if c['ok'] is False]
    result = {'provider': provider, 'label': connectors.PROVIDERS[provider]['label'],
              'callback': connectors.callback_url(provider), 'console': CONSOLES[provider],
              'ready': not blocking, 'checks': checks, 'checked_at': time.time()}
    with _cache_lock:
        _cache[key] = result
    return result


def diagnose_all(shop=None, providers=None, use_cache=True):
    public = check_public_url()
    rows = []
    threads = []
    names = [p for p in (providers or connectors.PROVIDERS) if p in connectors.PROVIDERS]
    results = {}

    def run(name):
        results[name] = diagnose_provider(name, shop, public, use_cache)

    for name in names:  # en parallèle : une régie lente ne bloque pas les autres
        thread = threading.Thread(target=run, args=(name,), daemon=True)
        thread.start()
        threads.append(thread)
    for thread in threads:
        thread.join(40)
    for name in names:
        rows.append(results.get(name) or {'provider': name, 'label': connectors.PROVIDERS[name]['label'], 'ready': False,
                                          'checks': [_check('timeout', 'Diagnostic', None, 'Délai dépassé.')],
                                          'callback': connectors.callback_url(name), 'console': CONSOLES[name]})
    return {'base_url': cfg.BASE_URL, 'public': public, 'providers': rows, 'checked_at': time.time()}


def clear_cache():
    with _cache_lock:
        _cache.clear()
