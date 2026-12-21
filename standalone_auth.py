"""Authentification administrateur autonome réservée aux connexions publicitaires.

Ne remplace pas l'authentification Shopify. Aucun secret ou mot de passe n'est livré avec le code.
"""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlsplit

import app_config as cfg

COOKIE_NAME = 'diffuseo_standalone'
SESSION_SECONDS = 8 * 3600
ATTEMPT_WINDOW = 15 * 60
MAX_ATTEMPTS = 8
_lock = threading.RLock()
_attempts = {}


def configured():
    return bool(cfg.env('STANDALONE_LOGIN_EMAIL') and cfg.env('STANDALONE_PASSWORD_SCRYPT')
                and cfg.env('STANDALONE_SHOP_DOMAIN'))


def principal():
    """Associer l'accès autonome à une boutique Shopify installée pour conserver sa facturation."""
    import re
    shop = cfg.env('STANDALONE_SHOP_DOMAIN').lower()
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,62}\.myshopify\.com', shop):
        raise ValueError('STANDALONE_SHOP_DOMAIN invalide.')
    import store
    store.init()
    if not store.get_shop(shop):
        raise ValueError('Boutique Shopify non installée.')
    return shop


def make_password_hash(password, *, salt=None):
    """Utilisé uniquement par l'outil d'installation ; jamais de mot de passe en clair dans Render."""
    if len(password) < 16:
        raise ValueError('Mot de passe trop court : 16 caractères minimum.')
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode('utf-8'), salt=salt, n=16384, r=8, p=1, dklen=32)
    return 'scrypt-v1:' + salt.hex() + ':' + digest.hex()


def verify_password(password, encoded):
    try:
        version, salt_hex, digest_hex = encoded.split(':')
        if version != 'scrypt-v1' or len(salt_hex) != 32 or len(digest_hex) != 64:
            return False
        computed = hashlib.scrypt(password.encode('utf-8'), salt=bytes.fromhex(salt_hex),
                                  n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(computed, bytes.fromhex(digest_hex))
    except (ValueError, TypeError, UnicodeError):
        return False


@contextmanager
def _db():
    cfg.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(cfg.DATA_DIR / 'standalone-auth.sqlite3', timeout=10)
    conn.execute('CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, principal TEXT NOT NULL, expires REAL NOT NULL)')
    conn.execute('CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires)')
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _cookie_header(token=None):
    cookie = f'{COOKIE_NAME}={token or ""}; Path=/; HttpOnly; SameSite=Strict'
    if cfg.SECURE:
        cookie += '; Secure'
    cookie += f'; Max-Age={SESSION_SECONDS}' if token else '; Max-Age=0'
    return cookie


def _read_cookie(handler):
    raw = handler.headers.get('Cookie', '')
    if len(raw) > 8192:
        return None
    try:
        parsed = SimpleCookie()
        parsed.load(raw)
        token = parsed.get(COOKIE_NAME)
        return token.value if token else None
    except Exception:
        return None


def authenticated(handler):
    if not configured():
        return None
    try:
        identity = principal()
    except ValueError:
        return None
    token = _read_cookie(handler)
    if not token or len(token) != 64:
        return None
    try:
        digest = hashlib.sha256(bytes.fromhex(token)).hexdigest()
    except ValueError:
        return None
    with _lock, _db() as db:
        row = db.execute('SELECT principal, expires FROM sessions WHERE token_hash=?', (digest,)).fetchone()
        if row and row[0] == identity and row[1] > time.time():
            return identity
    return None


def _same_origin(handler):
    # Exiger Origin pour chaque écriture et ne jamais utiliser une origine fournie par le client pour la confiance.
    return handler.headers.get('Origin') == cfg.BASE_URL


def _body(handler):
    try:
        length = int(handler.headers.get('Content-Length', '0'))
        if not (0 < length <= 2048):
            return None
        return json.loads(handler.rfile.read(length))
    except (ValueError, TypeError, UnicodeError):
        return None


def _reply(handler, status, data, headers=None):
    handler.reply(status, json.dumps(data, ensure_ascii=False).encode(), 'application/json',
                  {'Cache-Control': 'no-store', **(headers or {})})


def route(handler, method):
    path = urlsplit(handler.path).path
    if not path.startswith('/api/standalone/'):
        return False
    if path == '/api/standalone/status' and method == 'GET':
        return _reply(handler, 200, {'configured': configured(), 'authenticated': bool(authenticated(handler))}) or True
    if path not in ('/api/standalone/login', '/api/standalone/logout') or method != 'POST':
        handler.error_json(404, 'Route inconnue.')
        return True
    if not _same_origin(handler):
        handler.error_json(403, 'Origine non autorisée.')
        return True
    if path.endswith('/logout'):
        token = _read_cookie(handler)
        if token and len(token) == 64:
            try:
                digest = hashlib.sha256(bytes.fromhex(token)).hexdigest()
                with _lock, _db() as db:
                    db.execute('DELETE FROM sessions WHERE token_hash=?', (digest,))
            except ValueError:
                pass
        _reply(handler, 200, {'authenticated': False}, {'Set-Cookie': _cookie_header()})
        return True
    if not configured():
        handler.error_json(503, 'Accès direct non configuré.')
        return True
    data = _body(handler)
    if not isinstance(data, dict):
        handler.error_json(400, 'Requête invalide.')
        return True
    email = str(data.get('email', ''))[:256].strip().lower()
    password = data.get('password')
    if not isinstance(password, str) or len(password) > 1024:
        handler.error_json(400, 'Requête invalide.')
        return True
    # Limitation par client, sans faire confiance à X-Forwarded-For.
    client = handler.client_address[0]
    now = time.time()
    with _lock:
        hits = [t for t in _attempts.get(client, []) if t > now - ATTEMPT_WINDOW]
        if len(hits) >= MAX_ATTEMPTS:
            handler.error_json(429, 'Trop de tentatives. Réessayez plus tard.')
            return True
        _attempts[client] = hits
    ok = hmac.compare_digest(email, cfg.env('STANDALONE_LOGIN_EMAIL').lower()) and verify_password(
        password, cfg.env('STANDALONE_PASSWORD_SCRYPT'))
    if not ok:
        with _lock:
            _attempts.setdefault(client, []).append(now)
        handler.error_json(401, 'Identifiants invalides.')
        return True
    with _lock:
        _attempts.pop(client, None)
    try:
        identity = principal()
    except ValueError:
        handler.error_json(503, 'Boutique Shopify non installée ou configuration invalide.')
        return True
    token = secrets.token_hex(32)
    digest = hashlib.sha256(bytes.fromhex(token)).hexdigest()
    with _lock, _db() as db:
        db.execute('DELETE FROM sessions WHERE expires<?', (now,))
        db.execute('INSERT INTO sessions(token_hash, principal, expires) VALUES(?,?,?)',
                   (digest, identity, now + SESSION_SECONDS))
    _reply(handler, 200, {'authenticated': True}, {'Set-Cookie': _cookie_header(token)})
    return True


def authenticate_connections(handler):
    """Shopify avec token valide, sinon administrateur autonome avec cookie séparé."""
    from shopify_catalog import verify_id_token
    header = handler.headers.get('Authorization', '')
    if header:
        if not header.startswith('Bearer ') or not cfg.SHOPIFY_API_KEY or not cfg.SHOPIFY_API_SECRET:
            return None, None
        token = header[7:].strip()
        shop = verify_id_token(token, cfg.SHOPIFY_API_KEY, cfg.SHOPIFY_API_SECRET)
        return (shop, token) if shop else (None, None)
    if cfg.LOCAL and cfg.STANDALONE:
        from shopify_catalog import LOCAL_SHOP
        return LOCAL_SHOP, None
    from saas_auth import authenticated as saas_authenticated
    tenant = saas_authenticated(handler)
    return (tenant or authenticated(handler)), None
