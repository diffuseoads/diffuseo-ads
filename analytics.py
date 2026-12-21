"""Audience de la boutique : provenance, pays et ville, heures, pages, collections, fiches produits,
temps passé, paniers (ajouts et abandons), achats, mentions J'aime et abonnements.

Collecte : le pixel d'application Shopify (extensions/diffuseo-pixel) envoie les événements du
storefront et du checkout à POST /pixel/collect. L'extension de thème (extensions/diffuseo-theme)
ajoute le bouton J'aime, la détection des inscriptions et la mesure du temps de lecture.

Données anonymes : aucun nom, e-mail, téléphone, adresse ni adresse IP n'est enregistré. Le
visiteur est identifié par une empreinte HMAC de l'identifiant Shopify du navigateur.
"""
import hashlib
import hmac
import json
import random
import re
import secrets
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import app_config as cfg
import geoip
import store

COLLECT_PATH = '/pixel/collect'
SESSION_GAP = 30 * 60
ABANDON_AFTER = max(5, int(cfg.env('CART_ABANDON_MINUTES') or 60)) * 60
RETENTION_DAYS = max(1, int(cfg.env('ANALYTICS_RETENTION_DAYS') or 90))
# Alerte de baisse d'audience : seuil en % et nombre minimal de visiteurs sur la période précédente.
ALERT_DROP_PERCENT = min(95.0, max(1.0, float(cfg.env('ALERT_VISITOR_DROP_PERCENT') or 20)))
ALERT_MIN_VISITORS = max(1, int(cfg.env('ALERT_MIN_VISITORS') or 10))
MAX_BODY = 65536
MAX_EVENTS = 60
RATE_LIMIT = 600  # événements par minute et par adresse
PERIODS = {'24h': 1, '7d': 7, '30d': 30, '90d': 90}
TYPES = frozenset({'page', 'collection', 'product', 'search', 'cart_view', 'cart_add', 'cart_remove',
                   'checkout', 'purchase', 'like', 'unlike', 'subscribe', 'engagement'})
SUBSCRIBE_KINDS = frozenset({'newsletter', 'compte', 'sms', 'autre'})
PIXEL_SCOPES = ('write_pixels', 'read_customer_events')

_rate = {}
_rate_lock = threading.Lock()


# ---- Clés -------------------------------------------------------------------

def _hmac(label, value):
    return hmac.new(store.secret_key(), f'{label}:{value}'.encode(), hashlib.sha256).hexdigest()


def pixel_key(shop):
    """Clé transmise au pixel de la boutique : authentifie les envois sans exposer de secret."""
    return _hmac('pixel', shop)[:40]


def visitor_id(shop, client_id):
    return _hmac('visitor', shop + '|' + client_id)[:24]


def pixel_settings(shop):
    return {'endpoint': cfg.BASE_URL + COLLECT_PATH, 'key': pixel_key(shop)}


# ---- Classement de la provenance ---------------------------------------------

CLICK_IDS = (('fbclid', 'Facebook'), ('igshid', 'Instagram'), ('gclid', 'Google Ads'), ('gbraid', 'Google Ads'),
             ('wbraid', 'Google Ads'), ('ttclid', 'TikTok'), ('msclkid', 'Microsoft Ads'), ('epik', 'Pinterest'),
             ('twclid', 'X (Twitter)'), ('li_fat_id', 'LinkedIn'), ('sccid', 'Snapchat'))
REFERRERS = (('instagram.', 'Instagram'), ('facebook.', 'Facebook'), ('fb.me', 'Facebook'), ('messenger.', 'Facebook'),
             ('youtube.', 'YouTube'), ('youtu.be', 'YouTube'), ('tiktok.', 'TikTok'), ('pinterest.', 'Pinterest'),
             ('pin.it', 'Pinterest'), ('t.me', 'Telegram'), ('telegram.', 'Telegram'), ('whatsapp.', 'WhatsApp'),
             ('wa.me', 'WhatsApp'), ('snapchat.', 'Snapchat'), ('linkedin.', 'LinkedIn'), ('lnkd.in', 'LinkedIn'),
             ('twitter.', 'X (Twitter)'), ('x.com', 'X (Twitter)'), ('t.co', 'X (Twitter)'), ('reddit.', 'Reddit'),
             ('google.', 'Google'), ('bing.', 'Bing'), ('duckduckgo.', 'DuckDuckGo'), ('yahoo.', 'Yahoo'),
             ('ecosia.', 'Ecosia'), ('qwant.', 'Qwant'), ('yandex.', 'Yandex'), ('baidu.', 'Baidu'),
             ('mail.', 'E-mail'), ('outlook.', 'E-mail'), ('shopify.com', 'Shopify'))
UTM_SOURCES = {'fb': 'Facebook', 'facebook': 'Facebook', 'ig': 'Instagram', 'instagram': 'Instagram',
               'google': 'Google', 'youtube': 'YouTube', 'tiktok': 'TikTok', 'bing': 'Bing', 'microsoft': 'Microsoft Ads',
               'pinterest': 'Pinterest', 'telegram': 'Telegram', 'whatsapp': 'WhatsApp', 'snapchat': 'Snapchat',
               'newsletter': 'E-mail', 'email': 'E-mail', 'klaviyo': 'E-mail', 'shopify_email': 'E-mail'}
SEARCH = frozenset({'Google', 'Bing', 'DuckDuckGo', 'Yahoo', 'Ecosia', 'Qwant', 'Yandex', 'Baidu'})
PAID_MEDIUMS = re.compile(r'(cpc|ppc|paid|ads?|cpm|display|retargeting|sponsored)', re.I)


def _host(url):
    try:
        return (urlsplit(url).hostname or '').lower().removeprefix('www.').removeprefix('m.').removeprefix('l.')
    except ValueError:
        return ''


def classify(url, referrer, own_host=''):
    """Retourne (source, medium, campagne, domaine référent). medium : payant, réseau social, recherche,
    e-mail, site référent ou direct."""
    try:
        query = parse_qs(urlsplit(url or '').query)
    except ValueError:
        query = {}
    first = lambda key: (query.get(key) or [''])[0][:80].strip()
    utm_source, utm_medium, campaign = first('utm_source'), first('utm_medium'), first('utm_campaign')
    ref_host = _host(referrer)
    own = _host('https://' + own_host) if own_host else ''
    internal = bool(ref_host) and (ref_host == own or ref_host.endswith('.myshopify.com') or ref_host.endswith('shopify.com')
                                   and 'checkout' in ref_host)
    paid_click = next((label for key, label in CLICK_IDS if first(key)), None)
    source = None
    if utm_source:
        source = UTM_SOURCES.get(utm_source.lower(), utm_source[:40])
    if paid_click and (not source or source in ('Facebook', 'Instagram', 'Google', 'Bing')):
        if paid_click in ('Facebook', 'Instagram') and source in ('Facebook', 'Instagram'):
            paid_click = source
        source = paid_click
    if not source and ref_host and not internal:
        source = next((label for needle, label in REFERRERS
                       if ref_host.startswith(needle) or ('.' + needle) in ('.' + ref_host)), ref_host[:60])
    if not source:
        return 'Accès direct', 'direct', campaign or None, None
    # fbclid et igshid figurent aussi sur les liens non sponsorisés : payant seulement avec utm_medium payant.
    if (paid_click and paid_click not in ('Facebook', 'Instagram')) or PAID_MEDIUMS.search(utm_medium or ''):
        medium = 'payant'
    elif source == 'E-mail' or (utm_medium or '').lower() in ('email', 'e-mail', 'newsletter'):
        medium = 'e-mail'
    elif source in SEARCH:
        medium = 'recherche'
    elif source in {label for _, label in REFERRERS} - SEARCH - {'E-mail', 'Shopify'}:
        medium = 'réseau social'
    else:
        medium = 'site référent'
    return source, medium, campaign or None, (ref_host or None) if not internal else None


# ---- Réception des événements -------------------------------------------------

def _text(value, limit=200):
    if value is None:
        return None
    value = re.sub(r'[\x00-\x1f\x7f]', ' ', str(value)).strip()
    return value[:limit] or None


def _number(value, low=0, high=10 ** 9):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return min(max(number, low), high) if number == number else None


def _gid(value):
    """gid://shopify/Product/123 -> 123 ; garde les identifiants courts."""
    text = _text(value, 120)
    if not text:
        return None
    return text.rsplit('/', 1)[-1] if text.startswith('gid://') else text


def _timestamp(value, now):
    try:
        ts = datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except (TypeError, ValueError):
        return now
    return ts if now - 86400 < ts <= now + 60 else now


def _path(url):
    try:
        parts = urlsplit(str(url or ''))
    except ValueError:
        return None
    path = parts.path or '/'
    # Keep funnel counts without saving personalized checkout or account URLs.
    sensitive = re.match(r'^/(?:[a-z]{2}(?:-[a-z]{2})?/)?(checkouts?|account|orders|cart)(?:/|$)', path, re.I)
    return '/' + sensitive[1].lower() if sensitive else path[:300]


def normalize(raw, now):
    """Nettoie un événement reçu du pixel. Retourne None s'il est invalide."""
    if not isinstance(raw, dict):
        return None
    kind = raw.get('n')
    client = _text(raw.get('c'), 100)
    if kind not in TYPES or not client:
        return None
    event = {'type': kind, 'client': client, 'ts': _timestamp(raw.get('ts'), now),
             'url': _text(raw.get('u'), 600) or '', 'path': _path(raw.get('u')), 'host': _text(raw.get('h'), 120) or '',
             'referrer': _text(raw.get('r'), 600) or '', 'title': _text(raw.get('t'), 160),
             'device': raw.get('d') if raw.get('d') in ('mobile', 'tablette', 'ordinateur') else None,
             'ref_id': _gid(raw.get('id')), 'ref_title': _text(raw.get('name'), 160),
             'qty': int(_number(raw.get('q'), 0, 10000) or 0), 'amount': _number(raw.get('a'), 0, 10 ** 8),
             'currency': (_text(raw.get('cur'), 3) or '').upper() or None, 'extra': None}
    if event['path'] in ('/checkout','/checkouts','/account','/orders','/cart','/search') or kind=='search':
        event['title'] = None
    if kind == 'purchase':
        if not isinstance(raw.get('items') or [],list):
            return None
        items = []
        for item in (raw.get('items') or [])[:50]:
            if isinstance(item, dict):
                items.append({'id': _gid(item.get('id')), 'name': _text(item.get('name'), 160) or '—',
                              'q': int(_number(item.get('q'), 0, 10000) or 1), 'a': _number(item.get('a'), 0, 10 ** 8) or 0})
        event['extra'] = items
        event['ref_id'] = _gid(raw.get('order')) or event['ref_id']
    elif kind == 'subscribe':
        sub = raw.get('s') if raw.get('s') in SUBSCRIBE_KINDS else 'autre'
        event['extra'] = {'kind': sub}
    elif kind == 'engagement':
        event['amount'] = _number(raw.get('sec'), 0, 120) or 0
    elif kind == 'search':
        term = _text(raw.get('name'), 100)
        event['ref_title'] = None if term and re.search(r'@|(?:\d[ .()+-]*){7}',term) else term
    return event


def _rate_ok(ip, count):
    if not ip:
        return True
    minute = int(time.time() // 60)
    with _rate_lock:
        if len(_rate) > 50000:
            _rate.clear()
        window, used = _rate.get(ip, (minute, 0))
        if window != minute:
            window, used = minute, 0
        if used + count > RATE_LIMIT:
            return False
        _rate[ip] = (window, used + count)
    return True


def _find_session(db, shop, visitor, ts):
    # Visite dont la fenêtre d'activité contient l'événement (tolère les lots reçus dans le désordre).
    return db.execute('SELECT id, last_seen, source, campaign FROM visit_sessions WHERE shop=? AND visitor=? '
                      'AND started-?<=? AND last_seen+?>=? ORDER BY last_seen DESC LIMIT 1',
                      (shop, visitor, SESSION_GAP, ts, SESSION_GAP, ts)).fetchone()


def ingest(shop, events, country=None, city=None, now=None):
    """Enregistre une série d'événements normalisés. Retourne le nombre d'événements retenus."""
    now = time.time() if now is None else now
    kept = 0
    db = store._db
    with store._lock:
        db.execute('BEGIN')
        try:
            for event in sorted(events, key=lambda e: e['ts']):
                visitor = visitor_id(shop, event['client'])
                if event['type']=='purchase' and event['ref_id']:
                    # Accept pre-upgrade IDs during the retention window. Never mutate the caller's event.
                    original = event['ref_id']
                    opaque = _hmac('purchase',shop+'|'+original)
                    if db.execute("SELECT 1 FROM visit_events WHERE shop=? AND type='purchase' AND ref_id IN (?,?)",
                                  (shop,original,opaque)).fetchone():
                        continue
                    event = dict(event,ref_id=opaque)
                ts = event['ts']
                row = _find_session(db, shop, visitor, ts)
                marketing = event['type'] in ('page', 'collection', 'product') and re.search(
                    r'[?&](utm_source|fbclid|gclid|gbraid|wbraid|ttclid|msclkid|epik)=', event['url'])
                source = classify(event['url'], event['referrer'], event['host'])
                new = (not row
                       or (marketing and (source[0], source[2]) != (row[2], row[3])))
                if new:
                    if event['type'] == 'engagement':
                        continue  # temps d'une visite déjà close
                    session = secrets.token_hex(10)
                    db.execute('INSERT INTO visit_sessions(shop, id, visitor, started, last_seen, source, medium, '
                               'campaign, referrer, landing, country, city, device) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                               (shop, session, visitor, ts, ts, source[0], source[1], source[2], source[3],
                                event['path'], country, city, event['device']))
                else:
                    session = row[0]
                    db.execute('UPDATE visit_sessions SET last_seen=MAX(last_seen, ?), started=MIN(started, ?), '
                               'country=COALESCE(country, ?), city=COALESCE(city, ?), device=COALESCE(device, ?) '
                               'WHERE shop=? AND id=?', (ts, ts, country, city, event['device'], shop, session))
                kind = event['type']
                if kind == 'engagement':
                    db.execute('UPDATE visit_sessions SET engaged=engaged+? WHERE shop=? AND id=?',
                               (event['amount'] or 0, shop, session))
                    kept += 1
                    continue
                if kind == 'page':
                    db.execute('UPDATE visit_sessions SET pages=pages+1 WHERE shop=? AND id=?', (shop, session))
                elif kind == 'cart_add':
                    db.execute('UPDATE visit_sessions SET cart_adds=cart_adds+? WHERE shop=? AND id=?',
                               (max(1, event['qty']), shop, session))
                elif kind == 'checkout':
                    db.execute('UPDATE visit_sessions SET checkout=1 WHERE shop=? AND id=?', (shop, session))
                elif kind == 'purchase':
                    db.execute('UPDATE visit_sessions SET purchased=purchased+1, revenue=revenue+?, '
                               'currency=COALESCE(currency, ?) WHERE shop=? AND id=?',
                               (event['amount'] or 0, event['currency'], shop, session))
                db.execute('INSERT INTO visit_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           (shop, session, visitor, ts, kind, event['path'], event['title'], event['ref_id'],
                            event['ref_title'], event['qty'], event['amount'], event['currency'],
                            json.dumps(event['extra'], ensure_ascii=False) if event['extra'] is not None else None))
                kept += 1
            if kept:
                db.execute('INSERT INTO analytics_state(shop, last_event) VALUES(?, ?) '
                           'ON CONFLICT(shop) DO UPDATE SET last_event=excluded.last_event', (shop, now))
            db.execute('COMMIT')
        except Exception:
            db.execute('ROLLBACK')
            raise
    return kept


def _cors(handler, status, body=b''):
    handler.reply(status, body, 'application/json' if body else 'text/plain; charset=utf-8',
                  {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Methods': 'POST, OPTIONS',
                   'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Max-Age': '86400'})
    return True


def handle_collect(handler):
    """POST /pixel/collect : point d'entrée public du pixel (texte JSON, sans cookie)."""
    if urlsplit(handler.path).path != COLLECT_PATH:
        return False
    if handler.command == 'OPTIONS':
        return _cors(handler, 204)
    try:
        size = int(handler.headers.get('Content-Length', ''))
    except ValueError:
        return _cors(handler, 411)
    if not 0 < size <= MAX_BODY:
        return _cors(handler, 413)
    try:
        payload = json.loads(handler.rfile.read(size))
    except (ValueError, UnicodeError):
        return _cors(handler, 400)
    if not isinstance(payload, dict):
        return _cors(handler, 400)
    shop = str(payload.get('shop') or '').lower()
    key = payload.get('key')
    local = cfg.STANDALONE and shop == 'local'
    if not (local or cfg.SHOP_HOST.fullmatch(shop)) or not isinstance(key, str) \
            or not hmac.compare_digest(key, pixel_key(shop)):
        return _cors(handler, 403)
    raw_events = payload.get('events')
    if not isinstance(raw_events, list) or not raw_events:
        return _cors(handler, 400)
    raw_events = raw_events[:MAX_EVENTS]
    ip = geoip.client_ip(handler)
    if not _rate_ok(ip, len(raw_events)):
        return _cors(handler, 429)
    now = time.time()
    events = [e for e in (normalize(raw, now) for raw in raw_events) if e]
    country, city = geoip.locate(handler, ip)
    kept = ingest(shop, events, country, city, now) if events else 0
    return _cors(handler, 200, json.dumps({'ok': True, 'kept': kept}).encode())


# ---- Synthèse ----------------------------------------------------------------

def _zone(name):
    try:
        return ZoneInfo(name) if isinstance(name, str) and len(name) < 64 else timezone.utc
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def _local(ts, zone):
    return datetime.fromtimestamp(ts, zone)


def _change(current, previous):
    """Variation en % ; None si la période précédente est vide."""
    return round(100 * (current - previous) / previous, 1) if previous else None


def trend(shop, period='7d', tz='UTC', now=None):
    """Visiteurs par jour (par heure sur 24 h) comparés à la période précédente de même durée.

    La période actuelle couvre les N derniers jours calendaires (aujourd'hui inclus, jusqu'à maintenant) ;
    la période précédente couvre les N jours d'avant, arrêtée à la même heure pour comparer à durée égale.
    """
    now = time.time() if now is None else now
    zone = _zone(tz)
    hourly = period == '24h'
    count = 24 if hourly else PERIODS.get(period, 7)
    local_now = _local(now, zone)
    if hourly:
        first = local_now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=count - 1)
        step = timedelta(hours=1)
    else:
        first = datetime.combine(local_now.date() - timedelta(days=count - 1), datetime.min.time(), zone)
        step = timedelta(days=1)
    span = step * count

    def bucket_start(index, shift):
        if hourly:
            return (first - (shift or timedelta(0)) + step * index).timestamp()
        day = first.date() + timedelta(days=index) - timedelta(days=count if shift else 0)
        return datetime.combine(day, datetime.min.time(), zone).timestamp()

    cur_start = first.timestamp()
    prev_start = bucket_start(0, span)
    if hourly:
        prev_end = now - span.total_seconds()
    else:  # même heure locale, N jours plus tôt
        prev_end = datetime.combine(local_now.date() - timedelta(days=count), local_now.time(), zone).timestamp()
    with store._lock:
        rows = store._db.execute('SELECT visitor, started, purchased, revenue, source FROM visit_sessions '
                                 'WHERE shop=? AND started>=? AND started<=? ORDER BY started',
                                 (shop, prev_start, now)).fetchall()
    edges_cur = [bucket_start(i, None) for i in range(count)] + [now + 1]
    edges_prev = [bucket_start(i, span) for i in range(count)] + [prev_end + 1e-6]
    points = [{'start': edges_cur[i], 'prev_start': edges_prev[i], 'visitors': set(), 'sessions': 0,
               'prev_visitors': set(), 'prev_sessions': 0} for i in range(count)]
    totals = {'cur': {'visitors': set(), 'sessions': 0, 'orders': 0, 'revenue': 0.0},
              'prev': {'visitors': set(), 'sessions': 0, 'orders': 0, 'revenue': 0.0}}

    def locate(edges, ts):
        for index in range(count):
            if edges[index] <= ts < edges[index + 1]:
                return index
        return None

    by_source = defaultdict(lambda: {'cur': set(), 'prev': set()})
    for visitor, started, purchased, revenue, source in rows:
        for key, edges, prefix in (('cur', edges_cur, ''), ('prev', edges_prev, 'prev_')):
            index = locate(edges, started)
            if index is None:
                continue
            by_source[source or 'Accès direct'][key].add(visitor)
            point = points[index]
            point[prefix + 'visitors'].add(visitor)
            point[prefix + 'sessions'] += 1
            bucket = totals[key]
            bucket['visitors'].add(visitor)
            bucket['sessions'] += 1
            bucket['orders'] += purchased or 0
            bucket['revenue'] += revenue or 0
            break
    for point in points:
        point['visitors'] = len(point['visitors'])
        point['prev_visitors'] = len(point['prev_visitors'])
        local = _local(point['start'], zone)
        point['label'] = local.strftime('%H:00') if hourly else local.date().isoformat()
        point['prev_label'] = (_local(point['prev_start'], zone).strftime('%H:00') if hourly
                               else _local(point['prev_start'], zone).date().isoformat())
    for bucket in totals.values():
        bucket['visitors'] = len(bucket['visitors'])
        bucket['revenue'] = round(bucket['revenue'], 2)
    cur, prev = totals['cur'], totals['prev']
    complete = prev_start >= now - RETENTION_DAYS * 86400
    sources = [{'source': name, 'current': len(v['cur']), 'previous': len(v['prev']),
                'change': _change(len(v['cur']), len(v['prev']))} for name, v in by_source.items()]
    return {
        'unit': 'hour' if hourly else 'day', 'points': points,
        'alert': _drop_alert(cur['visitors'], prev['visitors'], complete, sources),
        'current': dict(cur, start=cur_start, end=now), 'previous': dict(prev, start=prev_start, end=prev_end),
        'change': {k: _change(cur[k], prev[k]) for k in ('visitors', 'sessions', 'orders', 'revenue')},
        'previous_complete': complete,
    }


def _drop_alert(current, previous, complete, sources):
    """Alerte si les visiteurs baissent d'au moins ALERT_DROP_PERCENT % par rapport à la période précédente.

    Pas d'alerte si la période précédente est incomplète (conservation) ou trop faible pour être significative.
    """
    change = _change(current, previous)
    alert = {'active': False, 'threshold': ALERT_DROP_PERCENT, 'min_visitors': ALERT_MIN_VISITORS,
             'change': change, 'current': current, 'previous': previous, 'lost': max(0, previous - current),
             'reason': None, 'sources': []}
    if not complete:
        alert['reason'] = 'incomplete'
    elif previous < ALERT_MIN_VISITORS:
        alert['reason'] = 'sample'
    elif change is not None and change <= -ALERT_DROP_PERCENT:
        alert['active'] = True
        # Sources ayant perdu le plus de visiteurs (explique la baisse).
        drops = [s for s in sources if s['previous'] > s['current']]
        drops.sort(key=lambda s: (s['current'] - s['previous'], s['change'] or 0))
        alert['sources'] = drops[:3]
    return alert


def summary(shop, period='7d', tz='UTC', now=None):
    now = time.time() if now is None else now
    days = PERIODS.get(period, 7)
    since = now - days * 86400
    zone = _zone(tz)
    db = store._db
    with store._lock:
        sessions = db.execute('SELECT id, visitor, started, last_seen, engaged, source, medium, campaign, referrer, '
                              'landing, country, city, device, pages, cart_adds, checkout, purchased, revenue, currency '
                              'FROM visit_sessions WHERE shop=? AND started>=? ORDER BY started', (shop, since)).fetchall()
        events = db.execute('SELECT session, visitor, ts, type, path, title, ref_id, ref_title, qty, amount, currency, '
                            'extra FROM visit_events WHERE shop=? AND ts>=? ORDER BY session, ts', (shop, since)).fetchall()
        later = {row[0]: row[1] for row in db.execute(
            'SELECT visitor, MAX(last_seen) FROM visit_sessions WHERE shop=? AND purchased>0 GROUP BY visitor', (shop,))}
        state = db.execute('SELECT pixel_id, installed_at, last_event, last_error FROM analytics_state WHERE shop=?',
                           (shop,)).fetchone()
    cols = ('id', 'visitor', 'started', 'last_seen', 'engaged', 'source', 'medium', 'campaign', 'referrer', 'landing',
            'country', 'city', 'device', 'pages', 'cart_adds', 'checkout', 'purchased', 'revenue', 'currency')
    sessions = [dict(zip(cols, row)) for row in sessions]
    by_id = {s['id']: s for s in sessions}
    for s in sessions:
        s['duration'] = round(max(s['last_seen'] - s['started'], s['engaged'] or 0))

    currencies = Counter(s['currency'] for s in sessions if s['currency'])
    currency = currencies.most_common(1)[0][0] if currencies else None
    per_session = defaultdict(list)
    for row in events:
        per_session[row[0]].append(row)

    pages, collections, products = {}, {}, {}
    cart_products, purchased, liked = {}, {}, {}
    subscriptions, searches = [], Counter()
    likes = unlikes = 0
    abandoned = []

    def product(ref_id, title):
        key = ref_id or title or '—'
        entry = products.setdefault(key, {'id': ref_id, 'title': title or '—', 'views': 0, 'cart_adds': 0,
                                          'purchases': 0, 'likes': 0, 'visitors': set()})
        if title and entry['title'] == '—':
            entry['title'] = title
        return entry

    for session_id, rows in per_session.items():
        session = by_id.get(session_id)
        page_rows = [r for r in rows if r[3] == 'page']
        for index, r in enumerate(page_rows):
            nxt = page_rows[index + 1][2] if index + 1 < len(page_rows) else None
            spent = nxt - r[2] if nxt and 0 <= nxt - r[2] <= SESSION_GAP else None
            entry = pages.setdefault(r[4] or '/', {'path': r[4] or '/', 'title': r[5], 'views': 0, 'time': 0, 'timed': 0,
                                                  'visitors': set()})
            entry['views'] += 1
            entry['visitors'].add(r[1])
            entry['title'] = entry['title'] or r[5]
            if spent is not None:
                entry['time'] += spent
                entry['timed'] += 1
        cart = {}
        for r in rows:
            kind, ref_id, ref_title, qty, amount = r[3], r[6], r[7], r[8] or 0, r[9]
            if kind == 'collection':
                entry = collections.setdefault(ref_id or ref_title, {'id': ref_id, 'title': ref_title or r[5] or '—',
                                                                     'views': 0, 'visitors': set()})
                entry['views'] += 1
                entry['visitors'].add(r[1])
            elif kind == 'product':
                entry = product(ref_id, ref_title)
                entry['views'] += 1
                entry['visitors'].add(r[1])
            elif kind == 'cart_add':
                product(ref_id, ref_title)['cart_adds'] += max(1, qty)
                entry = cart_products.setdefault(ref_id or ref_title, {'id': ref_id, 'title': ref_title or '—', 'qty': 0,
                                                                       'value': 0.0, 'sessions': set()})
                entry['qty'] += max(1, qty)
                entry['value'] += amount or 0
                entry['sessions'].add(session_id)
                item = cart.setdefault(ref_id or ref_title, {'title': ref_title or '—', 'qty': 0, 'value': 0.0})
                item['qty'] += max(1, qty)
                item['value'] += amount or 0
            elif kind == 'cart_remove' and (ref_id or ref_title) in cart:
                item = cart[ref_id or ref_title]
                unit = item['value'] / item['qty'] if item['qty'] else 0
                item['qty'] = max(0, item['qty'] - max(1, qty))
                item['value'] = unit * item['qty']
            elif kind == 'purchase':
                for item in json.loads(r[11] or '[]'):
                    product(item.get('id'), item.get('name'))['purchases'] += item.get('q') or 1
                    entry = purchased.setdefault(item.get('id') or item.get('name'),
                                                 {'id': item.get('id'), 'title': item.get('name') or '—', 'qty': 0,
                                                  'revenue': 0.0})
                    entry['qty'] += item.get('q') or 1
                    entry['revenue'] += item.get('a') or 0
                cart.clear()
            elif kind in ('like', 'unlike'):
                entry = liked.setdefault(ref_id or ref_title, {'id': ref_id, 'title': ref_title or '—', 'likes': 0})
                step = 1 if kind == 'like' else -1
                entry['likes'] = max(0, entry['likes'] + step)
                product(ref_id, ref_title)['likes'] = max(0, product(ref_id, ref_title)['likes'] + step)
                likes += kind == 'like'
                unlikes += kind == 'unlike'
            elif kind == 'subscribe' and session:
                kind_name = (json.loads(r[11] or '{}') or {}).get('kind', 'autre')
                subscriptions.append({'ts': r[2], 'kind': kind_name, 'source': session['source'],
                                      'country': session['country'], 'city': session['city']})
            elif kind == 'search' and ref_title:
                searches[ref_title.lower()] += 1
        open_items = [dict(i, value=round(i['value'], 2)) for i in cart.values() if i['qty'] > 0]
        if session and open_items and not session['purchased'] and now - session['last_seen'] >= ABANDON_AFTER \
                and later.get(session['visitor'], 0) <= session['last_seen']:
            abandoned.append({'ts': session['last_seen'], 'source': session['source'], 'country': session['country'],
                              'city': session['city'], 'device': session['device'], 'items': open_items,
                              'value': round(sum(i['value'] for i in open_items), 2), 'checkout': bool(session['checkout'])})

    def finish(rows, sort_key, limit=25, sets=('visitors', 'sessions')):
        result = []
        for row in sorted(rows, key=sort_key, reverse=True)[:limit]:
            row = dict(row)
            for name in sets:
                if isinstance(row.get(name), set):
                    row[name] = len(row[name])
            result.append(row)
        return result

    for entry in pages.values():
        entry['avg_time'] = round(entry['time'] / entry['timed']) if entry['timed'] else None
        del entry['time'], entry['timed']

    sources, countries, cities = {}, {}, {}
    hours = [0] * 24
    weekdays = [0] * 7
    daily = {}
    for s in sessions:
        local = _local(s['started'], zone)
        hours[local.hour] += 1
        weekdays[local.weekday()] += 1
        day = daily.setdefault(local.date().isoformat(), {'date': local.date().isoformat(), 'sessions': 0, 'orders': 0})
        day['sessions'] += 1
        day['orders'] += s['purchased']
        src = sources.setdefault((s['source'], s['medium']), {'source': s['source'], 'medium': s['medium'], 'sessions': 0,
                                                              'visitors': set(), 'orders': 0, 'revenue': 0.0, 'duration': 0})
        src['sessions'] += 1
        src['visitors'].add(s['visitor'])
        src['orders'] += s['purchased']
        src['revenue'] += s['revenue']
        src['duration'] += s['duration']
        if s['country']:
            entry = countries.setdefault(s['country'], {'code': s['country'], 'sessions': 0, 'visitors': set(), 'orders': 0})
            entry['sessions'] += 1
            entry['visitors'].add(s['visitor'])
            entry['orders'] += s['purchased']
        if s['city']:
            entry = cities.setdefault((s['city'], s['country']), {'city': s['city'], 'country': s['country'],
                                                                  'sessions': 0, 'visitors': set()})
            entry['sessions'] += 1
            entry['visitors'].add(s['visitor'])
    for src in sources.values():
        src['avg_duration'] = round(src.pop('duration') / src['sessions']) if src['sessions'] else 0
        src['revenue'] = round(src['revenue'], 2)
    start_day = _local(since, zone).date()
    days_list = []
    for offset in range(days + 1):
        key = (start_day + timedelta(days=offset)).isoformat()
        if key <= _local(now, zone).date().isoformat():
            days_list.append(daily.get(key, {'date': key, 'sessions': 0, 'orders': 0}))

    total_sessions = len(sessions)
    orders = sum(s['purchased'] for s in sessions)
    total_duration = sum(s['duration'] for s in sessions)
    visits = []
    for s in sorted(sessions, key=lambda s: s['started'], reverse=True)[:60]:
        visit = {k: s[k] for k in ('started', 'duration', 'source', 'medium', 'campaign', 'country', 'city', 'device',
                                   'pages', 'landing', 'cart_adds', 'checkout', 'purchased', 'revenue')}
        visit['products'] = sum(1 for r in per_session.get(s['id'], []) if r[3] == 'product')
        visits.append(visit)
    subscriptions.sort(key=lambda s: s['ts'], reverse=True)
    abandoned.sort(key=lambda a: a['ts'], reverse=True)
    for entry in products.values():
        entry['conversion'] = round(100 * entry['purchases'] / entry['views'], 1) if entry['views'] else None
    return {
        'period': period if period in PERIODS else '7d', 'since': since, 'until': now, 'timezone': str(zone),
        'currency': currency,
        'totals': {
            'visitors': len({s['visitor'] for s in sessions}), 'sessions': total_sessions,
            'pageviews': sum(s['pages'] for s in sessions),
            'avg_duration': round(total_duration / total_sessions) if total_sessions else 0,
            'total_duration': total_duration,
            'product_views': sum(p['views'] for p in products.values()),
            'collection_views': sum(c['views'] for c in collections.values()),
            'cart_adds': sum(s['cart_adds'] for s in sessions),
            'carts': sum(1 for s in sessions if s['cart_adds']),
            'checkouts': sum(1 for s in sessions if s['checkout']),
            'abandoned': len(abandoned), 'abandoned_value': round(sum(a['value'] for a in abandoned), 2),
            'orders': orders, 'revenue': round(sum(s['revenue'] for s in sessions if s['currency'] in (currency, None)), 2),
            'items_sold': sum(p['qty'] for p in purchased.values()),
            'likes': likes, 'unlikes': unlikes, 'subscriptions': len(subscriptions),
            'conversion': round(100 * orders / total_sessions, 2) if total_sessions else 0,
            'cart_abandon_rate': round(100 * len(abandoned) / max(1, sum(1 for s in sessions if s['cart_adds'])), 1),
            'bounce_rate': round(100 * sum(1 for s in sessions if s['pages'] <= 1 and not s['cart_adds'])
                                 / total_sessions, 1) if total_sessions else 0,
        },
        'sources': finish(sources.values(), lambda r: r['sessions'], 20),
        'countries': finish(countries.values(), lambda r: r['sessions'], 30),
        'cities': finish(cities.values(), lambda r: r['sessions'], 30),
        'hours': hours, 'weekdays': weekdays, 'days': days_list, 'trend': trend(shop, period, tz, now),
        'devices': dict(Counter(s['device'] or 'inconnu' for s in sessions)),
        'pages': finish(pages.values(), lambda r: r['views']),
        'collections': finish(collections.values(), lambda r: r['views']),
        'products': finish(products.values(), lambda r: (r['views'], r['cart_adds'], r['purchases'])),
        'cart_products': finish(cart_products.values(), lambda r: r['qty']),
        'purchased': [dict(p, revenue=round(p['revenue'], 2)) for p in
                      sorted(purchased.values(), key=lambda p: p['qty'], reverse=True)[:25]],
        'liked': [l for l in sorted(liked.values(), key=lambda l: l['likes'], reverse=True) if l['likes']][:25],
        'subscriptions': subscriptions[:50],
        'subscription_kinds': dict(Counter(s['kind'] for s in subscriptions)),
        'searches': [{'query': q, 'count': c} for q, c in searches.most_common(15)],
        'abandoned': abandoned[:50],
        'visits': visits,
        'tracking': {
            'pixel': bool(state and state[0]) or shop == 'local', 'pixel_id': state[0] if state else None,
            'installed_at': state[1] if state else None, 'last_event': state[2] if state else None,
            'error': state[3] if state else None, 'geoip': geoip.database_ready(),
            'attribution': geoip.ATTRIBUTION if geoip.database_ready() else None,
            'abandon_minutes': ABANDON_AFTER // 60, 'retention_days': RETENTION_DAYS,
        },
    }


# ---- Installation du pixel dans la boutique ------------------------------------

PIXEL_QUERY = '{ webPixel { id settings } }'
PIXEL_CREATE = ('mutation($settings: JSON!) { webPixelCreate(webPixel: {settings: $settings}) '
                '{ userErrors { code field message } webPixel { id settings } } }')
PIXEL_UPDATE = ('mutation($id: ID!, $settings: JSON!) { webPixelUpdate(id: $id, webPixel: {settings: $settings}) '
                '{ userErrors { code field message } webPixel { id settings } } }')


def _admin(shop, query, variables, id_token):
    import shopify_catalog
    token = shopify_catalog.admin_token(shop, id_token)
    return shopify_catalog.request_json(
        f'https://{shop}/admin/api/{cfg.SHOPIFY_API_VERSION}/graphql.json',
        json.dumps({'query': query, 'variables': variables}).encode(),
        {'Content-Type': 'application/json', 'X-Shopify-Access-Token': token})


def _set_state(shop, **values):
    with store._lock:
        store._db.execute('INSERT INTO analytics_state(shop) VALUES(?) ON CONFLICT(shop) DO NOTHING', (shop,))
        for key, value in values.items():
            store._db.execute(f'UPDATE analytics_state SET {key}=? WHERE shop=?', (value, shop))


def install_pixel(shop, id_token=None):
    """Crée ou met à jour le pixel d'application de la boutique. Retourne (ok, message)."""
    wanted = json.dumps(pixel_settings(shop), separators=(',', ':'))
    try:
        current = _admin(shop, PIXEL_QUERY, {}, id_token)
        pixel = (current.get('data') or {}).get('webPixel')
        errors = ' '.join(e.get('message', '') for e in current.get('errors') or [])
        if 'access' in errors.lower() and 'denied' in errors.lower():
            raise PermissionError('scopes')
        if pixel and json.loads(pixel.get('settings') or '{}') == json.loads(wanted):
            _set_state(shop, pixel_id=pixel['id'], pixel_settings=wanted, last_error=None)
            return True, 'Suivi des visiteurs actif.'
        if pixel:
            result = _admin(shop, PIXEL_UPDATE, {'id': pixel['id'], 'settings': wanted}, id_token)
            payload = (result.get('data') or {}).get('webPixelUpdate') or {}
        else:
            result = _admin(shop, PIXEL_CREATE, {'settings': wanted}, id_token)
            payload = (result.get('data') or {}).get('webPixelCreate') or {}
        problems = payload.get('userErrors') or result.get('errors') or []
        if problems or not payload.get('webPixel'):
            message = '; '.join(p.get('message', '') for p in problems) or 'réponse vide'
            if 'scope' in message.lower() or 'access' in message.lower():
                raise PermissionError(message)
            if 'extension' in message.lower() or 'not found' in message.lower():
                message = 'Extension pixel non déployée : lancez « shopify app deploy ».'
            _set_state(shop, last_error=message[:300])
            return False, message
        _set_state(shop, pixel_id=payload['webPixel']['id'], pixel_settings=wanted, installed_at=time.time(),
                   last_error=None)
        return True, 'Suivi des visiteurs installé.'
    except PermissionError:
        message = ('Autorisations manquantes (write_pixels, read_customer_events) : '
                   'déployez la configuration puis réouvrez l’application pour les accepter.')
        _set_state(shop, last_error=message)
        return False, message
    except (OSError, ValueError, KeyError, TypeError) as error:
        message = f'Installation du suivi impossible ({type(error).__name__}).'
        _set_state(shop, last_error=message)
        return False, message


def pixel_ready(shop):
    with store._lock:
        row = store._db.execute('SELECT pixel_id, pixel_settings FROM analytics_state WHERE shop=?', (shop,)).fetchone()
    return bool(row and row[0] and row[1] and json.loads(row[1]) == pixel_settings(shop))


# ---- Données de démonstration (mode autonome uniquement) ------------------------

DEMO_PRODUCTS = [('1001', 'Griffoir ovale en sisal', 34.9), ('1002', 'Arbre à chat Nuage', 89.0),
                 ('1003', 'Fontaine à eau silencieuse', 42.5), ('1004', 'Coussin chauffant pour chat', 29.9),
                 ('1005', 'Jouet plume interactif', 12.9), ('1006', 'Litière végétale 10 L', 18.5),
                 ('1007', 'Gamelle en céramique', 16.0), ('1008', 'Panier tressé en jonc', 54.0)]
DEMO_COLLECTIONS = [('2001', 'Griffoirs et arbres'), ('2002', 'Bien-être'), ('2003', 'Jouets'), ('2004', 'Nouveautés')]
DEMO_PLACES = [('FR', 'Paris', 30), ('FR', 'Lyon', 10), ('FR', 'Marseille', 8), ('FR', 'Toulouse', 6),
               ('FR', 'Bordeaux', 5), ('FR', 'Lille', 4), ('BE', 'Bruxelles', 6), ('CH', 'Genève', 4),
               ('CA', 'Montréal', 5), ('IT', 'Milan', 3), ('DE', 'Berlin', 3), ('PT', 'Lisbonne', 2),
               ('SN', 'Dakar', 3), ('CI', 'Abidjan', 3), ('BF', 'Ouagadougou', 3), ('MA', 'Casablanca', 2)]
DEMO_SOURCES = [('?fbclid=demo&utm_source=facebook&utm_medium=paid', 'https://l.facebook.com/', 22),
                ('?utm_source=instagram&utm_medium=social', 'https://l.instagram.com/', 16),
                ('?gclid=demo', 'https://www.google.com/', 12), ('', 'https://www.google.fr/', 14),
                ('?ttclid=demo', 'https://www.tiktok.com/', 10), ('', '', 15),
                ('?utm_source=newsletter&utm_medium=email&utm_campaign=novembre', '', 5),
                ('?epik=demo', 'https://www.pinterest.fr/', 4), ('', 'https://www.youtube.com/', 3),
                ('?msclkid=demo', 'https://www.bing.com/', 2), ('', 'https://t.me/', 2)]


def seed_demo(shop='local', count=300, now=None, seed=7, drop=False):
    """Génère des visites réalistes sur 60 jours pour découvrir le tableau de bord sans boutique réelle.

    drop=True simule une baisse d'audience récente (environ −50 % sur 7 jours) pour tester l'alerte.
    """
    rng = random.Random(seed)
    now = time.time() if now is None else now
    pick = lambda options: rng.choices(options, weights=[o[-1] for o in options])[0]
    total = 0
    clients = [secrets.token_hex(8) for _ in range(int(count * 0.75))]
    for _ in range(count):
        client = rng.choice(clients)
        day = rng.random() ** 1.25 * 60
        if drop and day < 7 and rng.random() < 0.6:
            continue
        hour = rng.choices(range(24), weights=[1, 1, 1, 1, 1, 1, 2, 3, 4, 5, 6, 6, 7, 7, 6, 6, 6, 7, 8, 10, 11, 10, 7, 3])[0]
        start = now - day * 86400
        start = start - (datetime.fromtimestamp(start).hour - hour) * 3600 - rng.random() * 3600
        start = min(start, now - 60)
        query, referrer, _ = pick(DEMO_SOURCES)
        country, city, _ = pick(DEMO_PLACES)
        device = rng.choices(['mobile', 'ordinateur', 'tablette'], [6, 3, 1])[0]
        ts = start
        base = {'c': client, 'h': 'pawzou-test.myshopify.com', 'd': device}
        events = []

        def add(kind, path, title, **extra):
            nonlocal ts
            iso = datetime.fromtimestamp(ts, timezone.utc).isoformat()
            events.append(dict(base, n=kind, ts=iso, u='https://pawzou-test.myshopify.com' + path, t=title, **extra))

        landing_product = rng.random() < 0.55
        first_query = query
        if landing_product:
            pid, name, price = rng.choice(DEMO_PRODUCTS)
            path = '/products/' + name.lower().replace(' ', '-')
            add('page', path + first_query, name, r=referrer)
            add('product', path, name, id=pid, name=name, a=price, cur='EUR')
            viewed = [(pid, name, price)]
        else:
            add('page', '/' + first_query, 'Pawzou', r=referrer)
            viewed = []
        for _ in range(rng.choices([0, 1, 2, 3, 4, 6], [3, 4, 3, 2, 1, 1])[0]):
            ts += rng.uniform(15, 140)
            if rng.random() < 0.35:
                cid, cname = rng.choice(DEMO_COLLECTIONS)
                path = '/collections/' + cname.lower().replace(' ', '-')
                add('page', path, cname)
                add('collection', path, cname, id=cid, name=cname)
            else:
                pid, name, price = rng.choice(DEMO_PRODUCTS)
                path = '/products/' + name.lower().replace(' ', '-')
                add('page', path, name)
                add('product', path, name, id=pid, name=name, a=price, cur='EUR')
                viewed.append((pid, name, price))
            if rng.random() < 0.25:
                add('engagement', '', '', sec=rng.randint(10, 60))
        if viewed and rng.random() < 0.09:
            pid, name, _ = rng.choice(viewed)
            add('like', '/products/' + name.lower().replace(' ', '-'), name, id=pid, name=name)
        if rng.random() < 0.05:
            add('subscribe', '/', 'Pawzou', s=rng.choices(['newsletter', 'compte', 'sms'], [7, 2, 1])[0])
        cart = []
        if viewed and rng.random() < 0.3:
            for pid, name, price in rng.sample(viewed, k=min(len(viewed), rng.choice([1, 1, 2]))):
                qty = rng.choice([1, 1, 1, 2])
                ts += rng.uniform(10, 60)
                add('cart_add', '/products/' + name.lower().replace(' ', '-'), name, id=pid, name=name, q=qty,
                    a=round(price * qty, 2), cur='EUR')
                cart.append((pid, name, price, qty))
            ts += rng.uniform(20, 90)
            add('page', '/cart', 'Panier')
            add('cart_view', '/cart', 'Panier')
            if rng.random() < 0.6:
                ts += rng.uniform(20, 60)
                add('checkout', '/checkouts/cn/demo', 'Paiement', a=sum(p * q for _, _, p, q in cart), cur='EUR')
                if rng.random() < 0.55:
                    ts += rng.uniform(60, 240)
                    add('purchase', '/checkouts/cn/demo/thank-you', 'Merci', order=secrets.token_hex(6),
                        a=round(sum(p * q for _, _, p, q in cart), 2), cur='EUR',
                        items=[{'id': pid, 'name': name, 'q': qty, 'a': round(price * qty, 2)}
                               for pid, name, price, qty in cart])
        if ts > now:
            continue
        normalized = [e for e in (normalize(raw, now + 1) for raw in events) if e]
        for event, raw in zip(normalized, events):
            event['ts'] = datetime.fromisoformat(raw['ts']).timestamp()
        total += ingest(shop, normalized, country, city, now)
    return total


def clear(shop):
    with store._lock:
        store._db.execute('DELETE FROM visit_sessions WHERE shop=?', (shop,))
        store._db.execute('DELETE FROM visit_events WHERE shop=?', (shop,))


# ---- Conservation ---------------------------------------------------------------

def purge(now=None):
    limit = (time.time() if now is None else now) - RETENTION_DAYS * 86400
    with store._lock:
        store._db.execute('DELETE FROM visit_events WHERE ts < ?', (limit,))
        store._db.execute('DELETE FROM visit_sessions WHERE last_seen < ?', (limit,))


def start_background_tasks():
    def loop():
        while True:
            try:
                purge()
            except Exception as error:  # pragma: no cover - ne doit jamais arrêter le serveur
                print('Audience : purge impossible', type(error).__name__, flush=True)
            time.sleep(12 * 3600)
    threading.Thread(target=loop, daemon=True, name='analytics-retention').start()
    geoip.start_background_download()


def export_csv(shop, period='7d', tz='UTC', now=None):
    """Visites de la période (une ligne par visite, sans donnée personnelle)."""
    import csv
    import io
    now = time.time() if now is None else now
    since = now - PERIODS.get(period, 7) * 86400
    zone = _zone(tz)
    with store._lock:
        rows = store._db.execute(
            'SELECT started, last_seen, engaged, source, medium, campaign, referrer, landing, country, city, device, '
            'pages, cart_adds, checkout, purchased, revenue, currency FROM visit_sessions '
            'WHERE shop=? AND started>=? ORDER BY started', (shop, since)).fetchall()
    out = io.StringIO()
    writer = csv.writer(out, delimiter=';')
    writer.writerow(['debut', 'fin', 'temps_engage_s', 'source', 'support', 'campagne', 'referent', 'page_entree',
                     'pays', 'ville', 'appareil', 'pages', 'ajouts_panier', 'paiement_commence', 'achat',
                     'montant', 'devise'])
    for row in rows:
        writer.writerow([_local(row[0], zone).isoformat(timespec='seconds'),
                         _local(row[1], zone).isoformat(timespec='seconds'), round(row[2] or 0), *row[3:14],
                         row[14], round(row[15] or 0, 2), row[16] or ''])
    return out.getvalue()


# ---- Routes de l'interface -------------------------------------------------------

def route(handler, method):
    path = urlsplit(handler.path).path
    if not path.startswith('/api/analytics'):
        return False
    import shopify_catalog
    import billing
    from standalone_auth import authenticate_connections

    # Les jetons Shopify App Bridge gardent la priorité. Un jeton Bearer
    # invalide ne doit jamais être compensé par un cookie de session directe.
    shop, id_token = authenticate_connections(handler)
    if not shop:
        handler.error_json(401, 'Authentification requise : ouvrez Diffuséo Ads depuis Shopify Admin ou connectez-vous à votre compte administrateur.')
        return True

    # Les cookies sont automatiquement transmis par le navigateur : exiger
    # l'Origin exacte pour toutes les écritures, y compris DELETE.
    if method in ('POST', 'DELETE') and not cfg.origin_ok(handler.headers):
        handler.error_json(403, 'Origine non autorisée.')
        return True

    # La session autonome permet de consulter son audience et ses exports,
    # mais l'installation du pixel nécessite un jeton Shopify App Bridge.
    if id_token is None and not cfg.LOCAL:
        if path not in ('/api/analytics/summary', '/api/analytics/export.csv') or method != 'GET':
            handler.error_json(403, 'Cette action nécessite une session Shopify Admin.')
            return True
        if billing.gate(handler, shop):
            return True

    query = parse_qs(urlsplit(handler.path).query)
    period = (query.get('period') or ['7d'])[0]
    if path in ('/api/analytics/summary', '/api/analytics/export.csv') and not billing.period_allowed(shop, period):
        need = billing.required_plan('history_days', billing.PERIOD_DAYS.get(period, 7))
        handler.reply(403, json.dumps({'error': 'Période disponible à partir du forfait {plan}.', 'upgrade': need,
                                       'params': {'plan': billing.PLANS[need]['name']}}, ensure_ascii=False).encode(),
                      'application/json')
        return True
    if path == '/api/analytics/export.csv' and method == 'GET':
        if not billing.limits(shop)['export']:
            handler.reply(403, json.dumps({'error': 'L’export CSV est inclus dans le forfait Business.',
                                           'upgrade': 'business'}, ensure_ascii=False).encode(), 'application/json')
            return True
        body = export_csv(shop, period, (query.get('tz') or ['UTC'])[0]).encode('utf-8-sig')
        handler.reply(200, body, 'text/csv; charset=utf-8',
                      {'Content-Disposition': f'attachment; filename="audience-{period}.csv"'})
        return True
    if path == '/api/analytics/summary' and method == 'GET':
        install = None
        if shop != shopify_catalog.LOCAL_SHOP and id_token and not pixel_ready(shop):
            install = install_pixel(shop, id_token)  # installation automatique à la première ouverture
        data = summary(shop, period, (query.get('tz') or ['UTC'])[0])
        data['shop'] = shop
        data['demo'] = shop == shopify_catalog.LOCAL_SHOP
        if not billing.limits(shop)['alerts'] and isinstance(data.get('trend'), dict):
            data['trend']['alert'] = {'active': False, 'reason': 'plan', 'upgrade': 'starter'}
        data['theme_editor'] = (f'https://{shop}/admin/themes/current/editor?context=apps&activateAppId='
                                f'{cfg.SHOPIFY_API_KEY}/diffuseo-embed') if cfg.SHOP_HOST.fullmatch(shop) and cfg.SHOPIFY_API_KEY else None
        if install:
            data['install'] = {'ok': install[0], 'message': install[1]}
        handler.reply(200, json.dumps(data, ensure_ascii=False).encode(), 'application/json')
        return True
    if path == '/api/analytics/install' and method == 'POST':
        if shop == shopify_catalog.LOCAL_SHOP:
            handler.reply(200, json.dumps({'ok': True, 'message': 'Mode démonstration : aucun pixel à installer.'},
                                          ensure_ascii=False).encode(), 'application/json')
            return True
        ok, message = install_pixel(shop, id_token)
        handler.reply(200 if ok else 502, json.dumps({'ok': ok, 'message': message}, ensure_ascii=False).encode(),
                      'application/json')
        return True
    if path == '/api/analytics/demo' and method == 'POST' and shop == shopify_catalog.LOCAL_SHOP:
        try:
            size = min(int(handler.headers.get('Content-Length') or 0), 1024)
            options = json.loads(handler.rfile.read(size) or b'{}') if size else {}
        except (ValueError, UnicodeError):
            options = {}
        drop = isinstance(options, dict) and options.get('scenario') == 'baisse'
        clear(shop)
        handler.reply(200, json.dumps({'ok': True, 'events': seed_demo(shop, drop=drop)}).encode(), 'application/json')
        return True
    if path == '/api/analytics/demo' and method == 'DELETE' and shop == shopify_catalog.LOCAL_SHOP:
        clear(shop)
        handler.reply(200, b'{"ok":true}', 'application/json')
        return True
    handler.error_json(404, 'Route inconnue.')
    return True
