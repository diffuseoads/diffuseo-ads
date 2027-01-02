"""Callbacks officiels Meta : désautorisation et effacement, sans accès aux autres régies."""
import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import time
from urllib.parse import parse_qs, urlsplit

import app_config as cfg
import store

MAX_FORM = 8192
MAX_AGE = 7 * 86400
RECEIPT = re.compile(r'[A-Za-z0-9_-]{32,64}')
META_ID = re.compile(r'[0-9]{1,30}')


def key():
    secret = cfg.secret('META_APP_SECRET')
    if not secret:
        raise ValueError('Meta non configuré.')
    return secret.encode()


def owner_digest(user_id):
    if not isinstance(user_id, str) or not META_ID.fullmatch(user_id):
        raise ValueError('Identité Meta invalide.')
    return hmac.new(store.secret_key(), b'meta-owner-v1:' + user_id.encode(), hashlib.sha256).hexdigest()


def b64url(value):
    if not value or not re.fullmatch(r'[A-Za-z0-9_-]+', value):
        raise ValueError('Signature invalide.')
    return base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))


def signed_request(raw, now=None):
    if not isinstance(raw, str) or len(raw)>MAX_FORM or raw.count('.') != 1:
        raise ValueError('Demande invalide.')
    sig, payload = raw.split('.')
    expected = hmac.new(key(), payload.encode('ascii'), hashlib.sha256).digest()
    if not hmac.compare_digest(b64url(sig), expected):
        raise ValueError('Signature invalide.')
    try:
        data = json.loads(b64url(payload))
    except (UnicodeError, ValueError, binascii.Error):
        raise ValueError('Demande invalide.') from None
    if not isinstance(data, dict) or data.get('algorithm') != 'HMAC-SHA256':
        raise ValueError('Algorithme invalide.')
    issued = data.get('issued_at')
    now = time.time() if now is None else now
    if type(issued) is not int or not now-MAX_AGE <= issued <= now+300:
        raise ValueError('Demande expirée ou date invalide.')
    return owner_digest(data.get('user_id')), issued


def reply(h, status, result):
    h.reply(status,json.dumps(result,ensure_ascii=False).encode(), 'application/json; charset=utf-8',
            {'Referrer-Policy':'no-referrer'})
    return True


def route(h, method):
    parsed = urlsplit(h.path)
    if method == 'GET' and parsed.path == '/meta/deletion-status':
        code = parse_qs(parsed.query).get('code',[''])[0]
        if not RECEIPT.fullmatch(code):
            return reply(h,404,{'error':'Référence inconnue.'})
        status = store.meta_deletion_status(code)
        if not status:
            return reply(h,404,{'error':'Référence inconnue.'})
        return reply(h,200,{'status':status})
    if method != 'POST' or parsed.path not in ('/meta/deauthorize','/meta/data-deletion'):
        return False
    try:
        if h.headers.get('Content-Type','').split(';',1)[0].strip().lower() != 'application/x-www-form-urlencoded':
            raise ValueError('Format invalide.')
        size = int(h.headers.get('Content-Length','0'))
        if not 0 < size <= MAX_FORM:
            raise ValueError('Demande invalide.')
        form = parse_qs(h.rfile.read(size).decode('ascii'), strict_parsing=True, max_num_fields=4)
        if len(form.get('signed_request',[])) != 1:
            raise ValueError('Demande invalide.')
        raw = form['signed_request'][0]
        owner, issued = signed_request(raw)
    except (ValueError,TypeError,UnicodeError,binascii.Error):
        return reply(h,400,{'error':'Demande Meta invalide ou expirée.'})
    try:
        if parsed.path == '/meta/deauthorize':
            store.apply_meta_privacy(owner, issued)
            return reply(h,200,{'success':True})
        # Rejeu du même événement : le même reçu, sans effacer des données autorisées ultérieurement.
        fingerprint = hashlib.sha256(raw.encode()).hexdigest()
        code, _ = store.apply_meta_privacy(owner, issued, fingerprint, secrets.token_urlsafe(24))
        return reply(h,200,{'url':cfg.BASE_URL+'/meta/deletion-status?code='+code,'confirmation_code':code})
    except Exception:
        # Meta peut réessayer ; ne jamais annoncer un effacement qui a échoué.
        return reply(h,503,{'error':'Traitement temporairement indisponible.'})


def complete_oauth(handler, shop, access, refresh, expires):
    """Exclusivement appelé pour Meta. Les autres fournisseurs gardent leur callback antérieur."""
    import connectors
    try:
        identity = connectors.request_json(f'https://graph.facebook.com/{connectors.param("meta", "version")}/me?fields=id',
                                           headers={'Authorization': 'Bearer ' + access})
        owner = owner_digest(identity.get('id'))
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as error:
        connectors.log('meta','identité Meta',error)
        return connectors.render_callback(handler,'meta','jeton',shop)
    try:
        accounts = connectors.list_accounts('meta',access)
    except (OSError,ValueError,TypeError,KeyError) as error:
        connectors.log('meta','lecture des comptes',error)
        store.save_connection(shop,'meta',access,refresh,expires,[],status='comptes',meta_owner=owner)
        return connectors.render_callback(handler,'meta','comptes',shop)
    store.save_connection(shop,'meta',access,refresh,expires,accounts,meta_owner=owner)
    return connectors.render_callback(handler,'meta','ok' if accounts else 'vide',shop)
