"""Configuration centrale : variables d'environnement, fichier .env et connections.json.

Ordre de priorité : variable d'environnement > fichier .env > connections.json.
Les secrets ne sont jamais lus depuis connections.json.
"""
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent


def _load_dotenv(path):
    if not path.is_file():
        return
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip().removeprefix('export ').strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        if re.fullmatch(r'[A-Z][A-Z0-9_]*', key):
            os.environ.setdefault(key, value)


_load_dotenv(ROOT / '.env')

try:
    settings = json.loads((ROOT / 'connections.json').read_text(encoding='utf-8'))
except FileNotFoundError:
    settings = {}


def env(key, default=''):
    return os.environ.get(key, default).strip()


def google_review_shop(shop):
    configured_shop = env('GOOGLE_REVIEW_SHOP').lower()
    return bool(configured_shop and shop == configured_shop)


def shopify_export_only(shop):
    return env('SHOPIFY_EXPORT_ONLY') == '1' and bool(shop and SHOP_HOST.fullmatch(shop))


def valid_origin(raw):
    try:
        url = urlsplit(raw)
    except ValueError:
        return False
    return bool(url.hostname) and not (url.path or url.query or url.fragment or url.username or url.password) and (
        url.scheme == 'https' or (url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1')))


BASE_URL = (env('APP_URL') or settings.get('base_url') or 'http://127.0.0.1:8765').rstrip('/')
if not valid_origin(BASE_URL):
    raise ValueError('APP_URL / base_url doit être une origine HTTPS (sans chemin) ou une adresse locale.')
ORIGIN = urlsplit(BASE_URL)
SECURE = ORIGIN.scheme == 'https'
LOCAL = ORIGIN.hostname in ('localhost', '127.0.0.1')
# Le mode démonstration sans identification est UNIQUEMENT local.
# ALLOW_STANDALONE ne doit jamais pouvoir désactiver l'authentification en production.
# En HTTPS, seul le cookie administrateur sécurisé ou le jeton Shopify ouvre les accès.
STANDALONE = LOCAL

PORT = int(env('PORT') or (ORIGIN.port if LOCAL and ORIGIN.port else 8765))
HOST = env('HOST') or ('127.0.0.1' if LOCAL and not env('PORT') else '0.0.0.0')
DATA_DIR = Path(env('DATA_DIR') or (ROOT / 'data'))

SHOPIFY_API_KEY = env('SHOPIFY_API_KEY')
SHOPIFY_API_SECRET = env('SHOPIFY_API_SECRET')
SHOPIFY_API_VERSION = env('SHOPIFY_API_VERSION') or '2026-10'
# Scopes requis : catalogue (read_products) et pixel de mesure d'audience (write_pixels, read_customer_events).
REQUIRED_SCOPES = ('read_products', 'write_pixels', 'read_customer_events')
SHOPIFY_SCOPES = ','.join(dict.fromkeys([*REQUIRED_SCOPES, *(s.strip() for s in env('SHOPIFY_SCOPES').split(',') if s.strip())]))
# Liste facultative de boutiques autorisées (séparées par des virgules). Vide = toutes.
SHOPIFY_ALLOWED_SHOPS = {s.strip().lower() for s in (env('SHOPIFY_ALLOWED_SHOPS') or env('SHOPIFY_DEV_SHOP')).split(',') if s.strip()}
SHOP_HOST = re.compile(r'[a-z0-9][a-z0-9-]*\.myshopify\.com')


def provider_value(provider, key):
    """Lit un paramètre public d'une régie (client_id, version, authorization_url)."""
    value = env(f'{provider.upper()}_{key.upper()}')
    if not value and provider == 'meta' and key == 'client_id':
        value = env('META_APP_ID')
    if not value and provider == 'meta' and key == 'version':
        value = env('META_GRAPH_VERSION')
    if not value:
        conf = settings.get(provider)
        if isinstance(conf, dict) and isinstance(conf.get(key), str):
            value = conf[key].strip()
    return value


def secret(name):
    return env(name)


def origin_ok(headers):
    """Origine acceptée : absente, adresse publique ou même hôte que la requête (domaine personnalisé)."""
    origin = headers.get('Origin')
    if origin in (None, BASE_URL):
        return True
    host = headers.get('X-Forwarded-Host') or headers.get('Host') or ''
    host = host.split(',')[0].strip()
    return bool(host) and origin in ('https://' + host, 'http://' + host if LOCAL else None)
