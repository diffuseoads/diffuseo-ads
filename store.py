"""Stockage persistant chiffré, isolé par boutique Shopify (SQLite + Fernet)."""
import atexit
import json
import os
import sqlite3
import threading
import time

from cryptography.fernet import Fernet, InvalidToken

import app_config as cfg

_lock = threading.RLock()
_db = None
_fernet = None
_secret = None


def secret_key():
    """Clé du serveur (dérivation des clés du pixel et des identifiants visiteurs anonymes)."""
    init()
    return _secret


def _key():
    raw = cfg.env('APP_ENCRYPTION_KEY')
    if raw:
        return raw.encode()
    path = cfg.DATA_DIR / 'encryption.key'
    if path.is_file():
        return path.read_bytes().strip()
    # Génération automatique au premier démarrage (à sauvegarder avec le volume de données).
    key = Fernet.generate_key()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(key)
    print('Clé de chiffrement générée dans ' + str(path) + ' (définissez APP_ENCRYPTION_KEY en production).', flush=True)
    return key


def close():
    """Ferme la base proprement (appelé automatiquement à l'arrêt du processus)."""
    global _db
    with _lock:
        if _db is not None:
            try:
                _db.close()
            finally:
                _db = None


atexit.register(close)


def init():
    global _db, _fernet, _secret
    with _lock:
        if _db is not None:
            return
        cfg.DATA_DIR.mkdir(parents=True, exist_ok=True)
        _secret = _key()
        _fernet = Fernet(_secret)
        legacy, path = cfg.DATA_DIR / 'autopilote.sqlite3', cfg.DATA_DIR / 'diffuseo.sqlite3'
        if legacy.exists() and not path.exists():  # base créée avant le changement de nom
            legacy.rename(path)
        _db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        _db.execute('PRAGMA journal_mode=WAL')
        _db.executescript('''
            CREATE TABLE IF NOT EXISTS shops(
                shop TEXT PRIMARY KEY, access_token TEXT, refresh_token TEXT,
                expires_at REAL, refresh_expires_at REAL, scope TEXT, installed_at REAL);
            CREATE TABLE IF NOT EXISTS connections(
                shop TEXT, provider TEXT, access_token TEXT, refresh_token TEXT, expires_at REAL,
                accounts TEXT, selected TEXT, status TEXT, updated_at REAL,
                PRIMARY KEY(shop, provider));
            CREATE TABLE IF NOT EXISTS pending(
                state TEXT PRIMARY KEY, shop TEXT, provider TEXT, verifier TEXT, expires_at REAL);
            CREATE TABLE IF NOT EXISTS visit_sessions(
                shop TEXT, id TEXT, visitor TEXT, started REAL, last_seen REAL, engaged REAL DEFAULT 0,
                source TEXT, medium TEXT, campaign TEXT, referrer TEXT, landing TEXT, country TEXT, city TEXT,
                device TEXT, pages INTEGER DEFAULT 0, cart_adds INTEGER DEFAULT 0, checkout INTEGER DEFAULT 0,
                purchased INTEGER DEFAULT 0, revenue REAL DEFAULT 0, currency TEXT, PRIMARY KEY(shop, id));
            CREATE INDEX IF NOT EXISTS visit_sessions_time ON visit_sessions(shop, started);
            CREATE INDEX IF NOT EXISTS visit_sessions_visitor ON visit_sessions(shop, visitor, last_seen);
            CREATE TABLE IF NOT EXISTS visit_events(
                shop TEXT, session TEXT, visitor TEXT, ts REAL, type TEXT, path TEXT, title TEXT,
                ref_id TEXT, ref_title TEXT, qty INTEGER, amount REAL, currency TEXT, extra TEXT);
            CREATE INDEX IF NOT EXISTS visit_events_time ON visit_events(shop, ts, type);
            CREATE INDEX IF NOT EXISTS visit_events_session ON visit_events(shop, session, ts);
            CREATE TABLE IF NOT EXISTS analytics_state(
                shop TEXT PRIMARY KEY, pixel_id TEXT, pixel_settings TEXT, installed_at REAL,
                last_event REAL, last_error TEXT);
            CREATE TABLE IF NOT EXISTS billing(
                shop TEXT PRIMARY KEY, plan TEXT, interval TEXT, status TEXT, subscription_id TEXT,
                test INTEGER, trial_ends REAL, period_end REAL, synced_at REAL, stale INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS billing_trials(shop TEXT PRIMARY KEY, started_at REAL);
            CREATE TABLE IF NOT EXISTS billing_free_access(shop TEXT PRIMARY KEY, started_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS campaigns(
                shop TEXT, provider TEXT, campaign_id TEXT, status TEXT, data TEXT, created_at REAL,
                updated_at REAL, PRIMARY KEY(shop, provider, campaign_id));
            CREATE TABLE IF NOT EXISTS meta_video_uploads(
                shop TEXT NOT NULL, account TEXT NOT NULL, video_id TEXT NOT NULL, meta_owner TEXT NOT NULL,
                created_at REAL NOT NULL, PRIMARY KEY(shop,account,video_id));
            CREATE TABLE IF NOT EXISTS meta_deletion_receipts(
                request_hash TEXT PRIMARY KEY, code TEXT UNIQUE NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL);
        ''')
        # Migration non destructive : les anciennes connexions Meta exigent une nouvelle autorisation.
        for table, columns in (('connections', {'meta_owner': 'TEXT', 'meta_authorized_at': 'REAL'}),
                               ('campaigns', {'meta_owner': 'TEXT'})):
            existing = {row[1] for row in _db.execute('PRAGMA table_info(' + table + ')')}
            for name, kind in columns.items():
                if name not in existing:
                    _db.execute('ALTER TABLE ' + table + ' ADD COLUMN ' + name + ' ' + kind)


def _enc(value):
    return _fernet.encrypt(value.encode()).decode() if value else None


def _dec(value):
    if not value:
        return None
    try:
        return _fernet.decrypt(value.encode()).decode()
    except InvalidToken:
        return None


# ---- Boutiques Shopify -------------------------------------------------------

def save_shop(shop, access_token, refresh_token, expires_in, refresh_expires_in, scope):
    now = time.time()
    with _lock:
        _db.execute('''INSERT INTO shops VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(shop) DO UPDATE SET access_token=excluded.access_token, refresh_token=excluded.refresh_token,
            expires_at=excluded.expires_at, refresh_expires_at=excluded.refresh_expires_at, scope=excluded.scope''',
                    (shop, _enc(access_token), _enc(refresh_token), now + float(expires_in or 3600),
                     now + float(refresh_expires_in or 0) if refresh_expires_in else None, scope, now))


def get_shop(shop):
    with _lock:
        row = _db.execute('SELECT access_token, refresh_token, expires_at, refresh_expires_at, scope FROM shops WHERE shop=?',
                          (shop,)).fetchone()
    if not row:
        return None
    return {'access_token': _dec(row[0]), 'refresh_token': _dec(row[1]), 'expires_at': row[2],
            'refresh_expires_at': row[3], 'scope': row[4]}


def delete_shop(shop, keep_trial=False):
    """Supprime toutes les données de la boutique (désinstallation, shop/redact).

    keep_trial=True (désinstallation) conserve seulement la date de début de l'essai gratuit, pour qu'une
    réinstallation ne redonne pas un nouvel essai. shop/redact (48 h après la désinstallation) l'efface aussi."""
    with _lock:
        _db.execute('DELETE FROM billing WHERE shop=?', (shop,))
        if not keep_trial:
            _db.execute('DELETE FROM billing_trials WHERE shop=?', (shop,))
            _db.execute('DELETE FROM billing_free_access WHERE shop=?', (shop,))
        _db.execute('DELETE FROM shops WHERE shop=?', (shop,))
        _db.execute('DELETE FROM connections WHERE shop=?', (shop,))
        _db.execute('DELETE FROM pending WHERE shop=?', (shop,))
        _db.execute('DELETE FROM visit_sessions WHERE shop=?', (shop,))
        _db.execute('DELETE FROM visit_events WHERE shop=?', (shop,))
        _db.execute('DELETE FROM analytics_state WHERE shop=?', (shop,))
        _db.execute('DELETE FROM campaigns WHERE shop=?', (shop,))
        _db.execute('DELETE FROM meta_video_uploads WHERE shop=?', (shop,))


# ---- Campagnes publiées ----------------------------------------------------
def save_campaign(shop, record, meta_owner=None):
    now = time.time()
    with _lock:
        if record['provider'] == 'meta' and meta_owner and meta_owner != 'sandbox':
            current = get_connection(shop, 'meta')
            if not current or current['meta_owner'] != meta_owner:
                return False
        _db.execute('INSERT OR REPLACE INTO campaigns(shop, provider, campaign_id, status, data, created_at, updated_at, meta_owner) '
                    'VALUES(?,?,?,?,?,?,?,?)', (shop, record['provider'], record['campaign_id'], record['status'],
                                              json.dumps(record), record.get('created_at', now), now, meta_owner))
        return True


def get_campaign(shop, provider, campaign_id):
    with _lock:
        row = _db.execute('SELECT data, status FROM campaigns WHERE shop=? AND provider=? AND campaign_id=?',
                          (shop, provider, str(campaign_id))).fetchone()
    return {**json.loads(row[0]), 'status': row[1]} if row else None


def update_campaign_status(shop, provider, campaign_id, status):
    with _lock:
        _db.execute('UPDATE campaigns SET status=?, updated_at=? WHERE shop=? AND provider=? AND campaign_id=?',
                    (status, time.time(), shop, provider, str(campaign_id)))


def list_campaigns(shop, limit=50):
    with _lock:
        rows = _db.execute('SELECT data, status FROM campaigns WHERE shop=? ORDER BY created_at DESC LIMIT ?',
                           (shop, limit)).fetchall()
    return [{**json.loads(data), 'status': status} for data, status in rows]


# ---- Facturation Shopify ---------------------------------------------------

def save_billing(shop, plan, interval, status, subscription_id, test, trial_ends, period_end, synced_at, stale=False):
    with _lock:
        _db.execute('INSERT OR REPLACE INTO billing VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (shop, plan, interval, status, subscription_id, int(bool(test)), trial_ends, period_end,
                     synced_at, int(bool(stale))))


def get_billing(shop):
    with _lock:
        row = _db.execute('SELECT plan, interval, status, subscription_id, test, trial_ends, period_end, synced_at, stale '
                          'FROM billing WHERE shop=?', (shop,)).fetchone()
    if not row:
        return None
    keys = ('plan', 'interval', 'status', 'subscription_id', 'test', 'trial_ends', 'period_end', 'synced_at', 'stale')
    data = dict(zip(keys, row))
    data['test'], data['stale'] = bool(data['test']), bool(data['stale'])
    return data


def mark_billing_stale(shop):
    with _lock:
        _db.execute('UPDATE billing SET stale=1 WHERE shop=?', (shop,))


def trial_started(shop):
    with _lock:
        row = _db.execute('SELECT started_at FROM billing_trials WHERE shop=?', (shop,)).fetchone()
    return row[0] if row else None


def start_trial(shop, started_at):
    with _lock:
        _db.execute('INSERT INTO billing_trials VALUES(?,?) ON CONFLICT(shop) DO UPDATE SET '
                    'started_at=MIN(started_at, excluded.started_at)', (shop, started_at))


def free_access_started(shop):
    with _lock:
        row = _db.execute('SELECT started_at FROM billing_free_access WHERE shop=?', (shop,)).fetchone()
    return row[0] if row else None


def start_free_access(shop, now):
    with _lock:
        _db.execute('INSERT INTO billing_free_access VALUES(?,?) ON CONFLICT(shop) DO NOTHING', (shop, now))


def active_providers(shop):
    with _lock:
        rows = _db.execute('SELECT provider FROM connections WHERE shop=? AND access_token IS NOT NULL', (shop,)).fetchall()
    return [r[0] for r in rows]


# ---- Connexions publicitaires -----------------------------------------------

def save_connection(shop, provider, access_token, refresh_token, expires_at, accounts, selected=None, status='ok', meta_owner=None):
    with _lock:
        previous = get_connection(shop, provider)
        if refresh_token is None and previous:
            refresh_token = previous['refresh_token']
        if selected is None and previous and previous['selected'] in {a['id'] for a in accounts}:
            selected = previous['selected']
        if selected is None and len(accounts) == 1:
            selected = accounts[0]['id']  # sélection automatique du compte unique
        if provider == 'meta' and meta_owner is None and previous:
            meta_owner = previous['meta_owner']
        _db.execute('INSERT OR REPLACE INTO connections(shop,provider,access_token,refresh_token,expires_at,accounts,selected,status,updated_at,meta_owner,meta_authorized_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (shop, provider, _enc(access_token), _enc(refresh_token), expires_at,
                     json.dumps(accounts), selected, status, time.time(), meta_owner, int(time.time()) if meta_owner else None))


def update_tokens(shop, provider, access_token, refresh_token, expires_at, status='ok'):
    with _lock:
        if refresh_token:
            _db.execute('UPDATE connections SET access_token=?, refresh_token=?, expires_at=?, status=?, updated_at=? '
                        'WHERE shop=? AND provider=?',
                        (_enc(access_token), _enc(refresh_token), expires_at, status, time.time(), shop, provider))
        else:
            _db.execute('UPDATE connections SET access_token=?, expires_at=?, status=?, updated_at=? WHERE shop=? AND provider=?',
                        (_enc(access_token), expires_at, status, time.time(), shop, provider))


def set_status(shop, provider, status):
    with _lock:
        _db.execute('UPDATE connections SET status=?, updated_at=? WHERE shop=? AND provider=?',
                    (status, time.time(), shop, provider))


def set_accounts(shop, provider, accounts):
    with _lock:
        current = get_connection(shop, provider)
        if not current:
            return
        selected = current['selected'] if current['selected'] in {a['id'] for a in accounts} else (
            accounts[0]['id'] if len(accounts) == 1 else None)
        _db.execute('UPDATE connections SET accounts=?, selected=?, updated_at=? WHERE shop=? AND provider=?',
                    (json.dumps(accounts), selected, time.time(), shop, provider))


def select_account(shop, provider, account_id):
    with _lock:
        current = get_connection(shop, provider)
        if not current or account_id not in {a['id'] for a in current['accounts']}:
            return False
        _db.execute('UPDATE connections SET selected=? WHERE shop=? AND provider=?', (account_id, shop, provider))
        return True


def get_connection(shop, provider):
    with _lock:
        row = _db.execute('SELECT access_token, refresh_token, expires_at, accounts, selected, status, updated_at, meta_owner, meta_authorized_at '
                          'FROM connections WHERE shop=? AND provider=?', (shop, provider)).fetchone()
    if not row:
        return None
    return {'access_token': _dec(row[0]), 'refresh_token': _dec(row[1]), 'expires_at': row[2],
            'accounts': json.loads(row[3] or '[]'), 'selected': row[4], 'status': row[5], 'updated_at': row[6], 'meta_owner': row[7], 'meta_authorized_at': row[8]}


def delete_connection(shop, provider):
    with _lock:
        _db.execute('DELETE FROM connections WHERE shop=? AND provider=?', (shop, provider))


def active_connections():
    """Connexions à surveiller (jeton présent, pas déjà en attente de reconnexion)."""
    with _lock:
        return _db.execute("SELECT shop, provider FROM connections WHERE access_token IS NOT NULL "
                           "AND status != 'reconnexion'").fetchall()


def expiring_connections(before):
    with _lock:
        rows = _db.execute('SELECT shop, provider FROM connections WHERE expires_at IS NOT NULL AND expires_at < ? '
                           "AND status != 'reconnexion'", (before,)).fetchall()
    return rows


# ---- États OAuth en attente -------------------------------------------------

def add_pending(state, shop, provider, verifier, ttl=900):
    with _lock:
        _db.execute('DELETE FROM pending WHERE expires_at < ?', (time.time(),))
        _db.execute('INSERT INTO pending VALUES(?,?,?,?,?)', (state, shop, provider, _enc(verifier), time.time() + ttl))


def pop_pending(state, provider):
    with _lock:
        row = _db.execute('SELECT shop, verifier, expires_at FROM pending WHERE state=? AND provider=?',
                          (state, provider)).fetchone()
        _db.execute('DELETE FROM pending WHERE state=?', (state,))
    if not row or row[2] < time.time():
        return None
    return row[0], _dec(row[1])


def apply_meta_privacy(owner, issued_at, request_hash=None, receipt_code=None):
    """Révocation/suppression locale atomique. Ne touche jamais les autres régies ni les abonnements.

    La date signée empêche un ancien événement réémis d’effacer une autorisation postérieure.
    Les anciennes données sans propriétaire ne sont jamais attribuées arbitrairement.
    """
    with _lock:
        _db.execute('BEGIN IMMEDIATE')
        try:
            if request_hash:
                existing = _db.execute('SELECT code,status FROM meta_deletion_receipts WHERE request_hash=?',
                                       (request_hash,)).fetchone()
                if existing:
                    _db.execute('COMMIT')
                    return existing
            _db.execute("DELETE FROM connections WHERE provider='meta' AND meta_owner=? AND meta_authorized_at<=?", (owner, issued_at))
            if request_hash:
                _db.execute("DELETE FROM campaigns WHERE provider='meta' AND meta_owner=? AND created_at<=?", (owner, issued_at+0.999999))
                _db.execute('DELETE FROM meta_video_uploads WHERE meta_owner=? AND created_at<=?', (owner, issued_at+0.999999))
                # Une migration historique non attribuée nécessite une revue humaine avant de déclarer l'effacement final.
                unknown = _db.execute("SELECT 1 FROM connections WHERE provider='meta' AND meta_owner IS NULL UNION ALL SELECT 1 FROM campaigns WHERE provider='meta' AND meta_owner IS NULL LIMIT 1").fetchone()
                status = 'manual_review' if unknown else 'completed'
                _db.execute('INSERT INTO meta_deletion_receipts VALUES(?,?,?,?)', (request_hash, receipt_code, status, time.time()))
                _db.execute('COMMIT')
                return receipt_code, status
            _db.execute('COMMIT')
        except Exception:
            _db.execute('ROLLBACK')
            raise


def meta_deletion_status(code):
    with _lock:
        row = _db.execute('SELECT status FROM meta_deletion_receipts WHERE code=?', (code,)).fetchone()
    return row[0] if row else None


def save_meta_video(shop, account, video_id, owner):
    with _lock:
        current = get_connection(shop, 'meta')
        if not current or current['meta_owner'] != owner or current['selected'] != account:
            return False
        now = time.time()
        _db.execute('DELETE FROM meta_video_uploads WHERE created_at<?', (now-86400,))
        _db.execute('INSERT OR REPLACE INTO meta_video_uploads VALUES(?,?,?,?,?)', (shop,account,video_id,owner,now))
        return True


def owns_meta_video(shop, account, video_id, owner):
    with _lock:
        return bool(_db.execute('SELECT 1 FROM meta_video_uploads WHERE shop=? AND account=? AND video_id=? AND meta_owner=? AND created_at>=?',
                                (shop,account,video_id,owner,time.time()-86400)).fetchone())
