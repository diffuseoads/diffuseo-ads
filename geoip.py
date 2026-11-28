"""Pays et ville d'un visiteur à partir de son adresse IP, sans jamais conserver l'adresse.

Sources, dans l'ordre :
1. en-têtes du réseau de diffusion (Cloudflare, Vercel, ou GEOIP_COUNTRY_HEADER / GEOIP_CITY_HEADER) ;
2. base locale MaxMind DB (GEOIP_DB, par défaut DATA_DIR/geoip-city.mmdb), téléchargée
   automatiquement depuis DB-IP « IP to City Lite » (licence CC BY 4.0, mise à jour mensuelle).
"""
import gzip
import ipaddress
import os
import shutil
import threading
import time
from datetime import date
from functools import lru_cache
from urllib.parse import unquote
from urllib.request import Request, urlopen

import app_config as cfg

try:  # dépendance facultative : sans elle, seuls les en-têtes du réseau sont utilisés
    import maxminddb
except ImportError:  # pragma: no cover
    maxminddb = None

DB_PATH = cfg.Path(cfg.env('GEOIP_DB') or (cfg.DATA_DIR / 'geoip-city.mmdb'))
DOWNLOAD_URL = 'https://download.db-ip.com/free/dbip-city-lite-{month}.mmdb.gz'
ATTRIBUTION = {'label': 'IP Geolocation by DB-IP', 'url': 'https://db-ip.com'}
MAX_AGE = 35 * 86400
_reader = None
_reader_lock = threading.Lock()
_download_lock = threading.Lock()

COUNTRY_HEADERS = ('CF-IPCountry', 'X-Vercel-IP-Country', 'CloudFront-Viewer-Country', 'X-Country-Code')
CITY_HEADERS = ('CF-IPCity', 'X-Vercel-IP-City', 'CloudFront-Viewer-City', 'X-City')


def client_ip(handler):
    """Adresse du visiteur. Derrière Fly.io, Render ou un proxy déclaré (TRUST_PROXY=1)."""
    headers = handler.headers
    candidates = []
    if headers.get('Fly-Client-IP'):
        candidates.append(headers['Fly-Client-IP'])
    if headers.get('CF-Connecting-IP') and cfg.env('TRUST_PROXY') == '1':
        candidates.append(headers['CF-Connecting-IP'])
    forwarded = headers.get('X-Forwarded-For')
    if forwarded and (cfg.env('TRUST_PROXY') == '1' or cfg.env('RENDER') or cfg.env('FLY_APP_NAME')):
        candidates.append(forwarded.split(',')[-1])  # entrée ajoutée par le dernier proxy de confiance
    candidates.append(handler.client_address[0])
    for raw in candidates:
        try:
            return str(ipaddress.ip_address(raw.strip()))
        except ValueError:
            continue
    return None


def _open():
    global _reader
    with _reader_lock:
        if _reader is None and maxminddb and DB_PATH.is_file():
            try:
                _reader = maxminddb.open_database(str(DB_PATH))
            except (OSError, ValueError):
                _reader = None
        return _reader


def database_ready():
    return _open() is not None


@lru_cache(maxsize=4096)
def _lookup_db(ip):
    reader = _open()
    if not reader:
        return None, None
    try:
        record = reader.get(ip) or {}
    except ValueError:
        return None, None
    country = (record.get('country') or {}).get('iso_code')
    names = (record.get('city') or {}).get('names') or {}
    city = names.get('fr') or names.get('en') or next(iter(names.values()), None)
    return country, city


def _clean(value, limit=80):
    if not value:
        return None
    value = unquote(str(value)).strip()
    return value[:limit] if value and value.upper() not in ('XX', 'T1', 'UNKNOWN') else None


def locate(handler, ip=None):
    """Retourne (code pays ISO, ville) ou (None, None). L'adresse IP n'est jamais enregistrée."""
    headers = handler.headers
    extra_country = cfg.env('GEOIP_COUNTRY_HEADER')
    extra_city = cfg.env('GEOIP_CITY_HEADER')
    country = next((_clean(headers.get(h), 2) for h in ((extra_country,) if extra_country else ()) + COUNTRY_HEADERS
                    if headers.get(h)), None)
    city = next((_clean(headers.get(h)) for h in ((extra_city,) if extra_city else ()) + CITY_HEADERS
                 if headers.get(h)), None)
    if country and city:
        return country.upper(), city
    ip = ip or client_ip(handler)
    if ip:
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            address = None
        if address and address.is_global:
            db_country, db_city = _lookup_db(ip)
            country = country or db_country
            if not city and (not country or country == db_country):
                city = db_city
    return (country.upper() if country else None), city


def needs_download():
    if cfg.env('GEOIP_AUTO_DOWNLOAD', '1') == '0' or not maxminddb or cfg.env('GEOIP_DB'):
        return False
    return not DB_PATH.is_file() or time.time() - DB_PATH.stat().st_mtime > MAX_AGE


def download(log=print):
    """Télécharge la base DB-IP City Lite du mois (ou du mois précédent)."""
    global _reader
    with _download_lock:
        if not needs_download():
            return False
        today = date.today()
        previous = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        partial = DB_PATH.with_suffix('.part')
        for month in (today.strftime('%Y-%m'), previous.strftime('%Y-%m')):
            try:
                request = Request(DOWNLOAD_URL.format(month=month), headers={'User-Agent': 'DiffuseoAds/53'})
                with urlopen(request, timeout=120) as response, gzip.GzipFile(fileobj=response) as source, \
                        open(partial, 'wb') as target:
                    shutil.copyfileobj(source, target, 1 << 20)
                if maxminddb:
                    maxminddb.open_database(str(partial)).close()  # contrôle d'intégrité
                with _reader_lock:
                    if _reader is not None:
                        _reader.close()
                        _reader = None
                    os.replace(partial, DB_PATH)
                _lookup_db.cache_clear()
                log(f'Géolocalisation : base DB-IP {month} installée ({DB_PATH}).')
                return True
            except (OSError, ValueError, EOFError) as error:
                log(f'Géolocalisation : téléchargement {month} impossible ({type(error).__name__}).')
        try:
            partial.unlink()
        except OSError:
            pass
        return False


def start_background_download():
    if needs_download():
        threading.Thread(target=lambda: download(lambda m: print(m, flush=True)), daemon=True,
                         name='geoip-download').start()
