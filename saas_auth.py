"""Independent B2B SaaS accounts; never convert a Shopify session into a tenant."""
import hashlib
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from http.cookies import SimpleCookie
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

import app_config as cfg

COOKIE = 'diffuseo_ads_saas'
TENANT = re.compile(r'saas_[a-f0-9]{32}')
EMAIL = re.compile(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+')
SESSION_TTL = 8 * 3600
LINK_TTL = 15 * 60


def base_url():
    # Keep the canonical SaaS origin independent from Shopify's app URL.
    return (cfg.env('SAAS_BASE_URL') or cfg.BASE_URL).rstrip('/')


def enabled():
    origin = base_url()
    return cfg.env('SAAS_ENABLED') == '1' and cfg.SECURE and cfg.valid_origin(origin) and origin.startswith('https://')


def commercial_approved():
    # A pilot version must never open production checkout; operator must
    # explicitly approve international fiscal and contractual configuration.
    version = cfg.env('SAAS_TERMS_VERSION').lower()
    return cfg.env('SAAS_COMMERCIAL_APPROVED') == '1' and bool(version) and 'pilot' not in version and 'test' not in version


def registration_open():
    import saas_stripe
    return enabled() and cfg.env('SAAS_PUBLIC_SIGNUP') == '1' and email_ready() and terms_ready() and saas_stripe.ready() and saas_stripe.live() and commercial_approved()


def can_register(email):
    return registration_open() or (cfg.env('SAAS_STRIPE_MODE') == 'test' and enabled() and email_ready() and terms_ready() and email in {v.strip().lower() for v in cfg.env('SAAS_TEST_EMAILS').split(',') if v.strip()})


def email_ready():
    return bool(cfg.env('SAAS_BREVO_API_KEY') and EMAIL.fullmatch(cfg.env('SAAS_SENDER_EMAIL')))


def terms_ready():
    # Version and real HTTPS documents must be explicitly configured by the operator.
    return bool(cfg.env('SAAS_TERMS_VERSION') and all(
        urlsplit(cfg.env(k)).scheme == 'https' and urlsplit(cfg.env(k)).hostname
        for k in ('SAAS_TERMS_URL', 'SAAS_PRIVACY_URL')))


def is_tenant(value):
    return isinstance(value, str) and TENANT.fullmatch(value) is not None


@contextmanager
def db():
    cfg.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(cfg.DATA_DIR / 'saas-accounts.sqlite3', timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript('''
          CREATE TABLE IF NOT EXISTS tenants(
            id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, company TEXT NOT NULL,
            terms_version TEXT NOT NULL, accepted_at INTEGER NOT NULL,
            stripe_customer TEXT UNIQUE, stripe_customer_test TEXT UNIQUE, risk_hold INTEGER NOT NULL DEFAULT 0);
          CREATE TABLE IF NOT EXISTS saas_links(
            digest TEXT PRIMARY KEY, email TEXT NOT NULL, company TEXT,
            expires INTEGER NOT NULL);
          CREATE TABLE IF NOT EXISTS saas_sessions(
            digest TEXT PRIMARY KEY, tenant TEXT NOT NULL, expires INTEGER NOT NULL);
          CREATE TABLE IF NOT EXISTS saas_rate(
            bucket TEXT NOT NULL, window INTEGER NOT NULL, count INTEGER NOT NULL,
            PRIMARY KEY(bucket,window));
          CREATE TABLE IF NOT EXISTS saas_stripe_events(id TEXT PRIMARY KEY, received_at INTEGER NOT NULL);
        ''')
        with conn:
            yield conn
    finally:
        conn.close()


def digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def read_cookie(handler):
    try:
        raw = handler.headers.get('Cookie', '')
        if len(raw) > 8192:
            return None
        cookies = SimpleCookie(raw)
        token = cookies.get(COOKIE)
        return token.value if token and re.fullmatch(r'[a-f0-9]{64}', token.value) else None
    except Exception:
        return None


def cookie_header(token=''):
    return f'{COOKIE}={token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age={SESSION_TTL if token else 0}'


def authenticated(handler):
    # A supplied bearer token must never fall back to a cookie.
    if not enabled() or handler.headers.get('Authorization'):
        return None
    token = read_cookie(handler)
    if not token:
        return None
    with db() as c:
        row = c.execute('SELECT t.id FROM saas_sessions s JOIN tenants t ON t.id=s.tenant '
                        'WHERE s.digest=? AND s.expires>?', (digest(token), time.time())).fetchone()
        return row['id'] if row else None


def row_for(tenant):
    if not is_tenant(tenant):
        return None
    with db() as c:
        row = c.execute('SELECT * FROM tenants WHERE id=?', (tenant,)).fetchone()
        return dict(row) if row else None


def rate_allowed(email, ip, now=None):
    now = int(time.time() if now is None else now)
    window = now // 900
    buckets = [('e:' + digest(email), 3), ('ip:' + digest(ip), 25), ('total', 500)]
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('DELETE FROM saas_rate WHERE window < ?', (window-1,))
        counts = [c.execute('SELECT count FROM saas_rate WHERE bucket=? AND window=?', (key, window)).fetchone()
                  for key, _ in buckets]
        if any(row and row[0] >= limit for row, (_, limit) in zip(counts, buckets)):
            return False
        for key, _ in buckets:
            c.execute('INSERT INTO saas_rate VALUES(?,?,1) ON CONFLICT(bucket,window) DO UPDATE SET count=count+1', (key,window))
    return True


def send_link(email, token):
    # Fragment is not sent to web access logs or third parties. The page consumes it
    # only after the recipient explicitly confirms.
    link = base_url() + '/saas#' + token
    payload = {'sender': {'email': cfg.env('SAAS_SENDER_EMAIL'), 'name': 'Diffuséo Ads'},
               'to': [{'email': email}], 'subject': 'Votre lien de connexion Diffuséo Ads',
               'textContent': 'Ouvrez ce lien pour vous connecter à Diffuséo Ads : ' + link +
                              '\nCe lien expire dans 15 minutes. Si vous ne l’avez pas demandé, ignorez ce message.'}
    req = Request('https://api.brevo.com/v3/smtp/email', data=json.dumps(payload).encode(),
                  headers={'api-key': cfg.env('SAAS_BREVO_API_KEY'), 'Content-Type': 'application/json'}, method='POST')
    with urlopen(req, timeout=10) as r:
        if r.status != 201:
            raise OSError('Envoi indisponible')


def request_link(email, company, ip):
    if not enabled() or not email_ready():
        raise ValueError('Connexion temporairement indisponible.')
    email = email.strip().lower()
    if not EMAIL.fullmatch(email) or not email.isascii() or len(email) > 254:
        raise ValueError('Adresse e-mail invalide.')
    if company is not None and (not isinstance(company, str) or not 1 <= len(company.strip()) <= 120):
        raise ValueError('Indiquez le nom de votre entreprise.')
    if not rate_allowed(email, ip):
        raise PermissionError('Trop de demandes. Réessayez dans 15 minutes.')
    now = int(time.time())
    token = secrets.token_hex(32)
    with db() as c:
        c.execute('DELETE FROM saas_links WHERE expires<=?', (now,))
        existing = c.execute('SELECT id FROM tenants WHERE email=?', (email,)).fetchone()
        if not existing and (not company or not can_register(email)):
            return
        c.execute('INSERT INTO saas_links VALUES(?,?,?,?)',
                  (digest(token), email, None if existing else company.strip(), now + LINK_TTL))
    try:
        send_link(email, token)
    except Exception:
        with db() as c:
            c.execute('DELETE FROM saas_links WHERE digest=?', (digest(token),))
        raise OSError('Envoi temporairement indisponible.') from None


def exchange(token, accepted, version):
    if not enabled() or not isinstance(token, str) or not re.fullmatch(r'[a-f0-9]{64}', token):
        raise ValueError('Lien invalide ou expiré.')
    now = int(time.time())
    session = secrets.token_hex(32)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        link = c.execute('SELECT * FROM saas_links WHERE digest=? AND expires>?', (digest(token), now)).fetchone()
        if not link:
            raise ValueError('Lien invalide ou expiré.')
        tenant = c.execute('SELECT id,terms_version FROM tenants WHERE email=?', (link['email'],)).fetchone()
        if not tenant or tenant['terms_version'] != cfg.env('SAAS_TERMS_VERSION'):
            if not terms_ready() or not accepted or version != cfg.env('SAAS_TERMS_VERSION'):
                raise PermissionError('Acceptez les documents contractuels actuels.')
            if not tenant:
                if not can_register(link['email']) or not link['company']:
                    raise PermissionError('Inscriptions fermées.')
                ident = 'saas_' + secrets.token_hex(16)
                c.execute('INSERT INTO tenants(id,email,company,terms_version,accepted_at) VALUES(?,?,?,?,?)',
                          (ident,link['email'],link['company'],version,now))
            else:
                ident = tenant['id']
                c.execute('UPDATE tenants SET terms_version=?,accepted_at=? WHERE id=?', (version,now,ident))
        else:
            ident = tenant['id']
        c.execute('DELETE FROM saas_links WHERE email=?', (link['email'],))
        c.execute('DELETE FROM saas_sessions WHERE expires<=?', (now,))
        c.execute('INSERT INTO saas_sessions VALUES(?,?,?)', (digest(session),ident,now+SESSION_TTL))
    return session


def logout(handler):
    tok = read_cookie(handler)
    if tok:
        with db() as c:
            c.execute('DELETE FROM saas_sessions WHERE digest=?', (digest(tok),))


def same_origin(handler):
    return handler.headers.get('Origin') == base_url()
