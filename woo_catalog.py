"""Read published products from the public WooCommerce Store API."""
import ipaddress
import json
import re
import socket
import ssl
import threading
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

import app_config as cfg


PATH = '/api/woocommerce/product'
_PUBLIC_HOST = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}', re.I)
_TLS = ssl.create_default_context()
_IMPORTS = threading.BoundedSemaphore(6)
_MAX_RESPONSE = 512 * 1024


class PublicStoreConnection(HTTPSConnection):
    """Resolve once and connect to a verified public address, with TLS for the original host."""

    def connect(self):
        for family, kind, proto, _, address in socket.getaddrinfo(
            self.host, 443, type=socket.SOCK_STREAM
        ):
            ip = ipaddress.ip_address(address[0])
            if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip, 'ipv4_mapped', None):
                continue
            with socket.socket(family, kind, proto) as raw:
                raw.settimeout(self.timeout)
                raw.connect(address)
                self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
                return
        raise ValueError('Public store hostname required')


def _https_url(value):
    parts = urlsplit(value)
    if (parts.scheme != 'https' or parts.username is not None or parts.password is not None
            or parts.port is not None or not parts.hostname or not _PUBLIC_HOST.fullmatch(parts.hostname)
            or parts.hostname.endswith(('.localhost', '.local', '.internal', '.test', '.invalid', '.lan', '.home'))):
        raise ValueError('Public HTTPS URL required')
    return parts


def _store_json(host, path):
    with closing(PublicStoreConnection(host, timeout=5, context=_TLS)) as conn:
        conn.request('GET', path, headers={'Accept': 'application/json', 'Connection': 'close'})
        with conn.getresponse() as response:
            if response.status != 200 or response.headers.get_content_type() != 'application/json':
                raise LookupError('WooCommerce Store API unavailable')
            payload = response.read(_MAX_RESPONSE + 1)
            if len(payload) > _MAX_RESPONSE:
                raise LookupError('WooCommerce Store API response too large')
            return json.loads(payload)


def product_from_url(value):
    parts = _https_url(value)
    product_id = parse_qs(parts.query).get('p', [None])[0]
    slug = unquote(parts.path.rstrip('/').rsplit('/', 1)[-1]).lower()
    path = '/wp-json/wc/store/v1/products'
    if product_id is not None:
        if not re.fullmatch(r'[1-9][0-9]{0,14}', product_id):
            raise ValueError('Invalid WooCommerce product ID')
        product = _store_json(parts.hostname, path + '/' + product_id)
    else:
        if not slug or len(slug) > 200 or re.search(r'[\s,/?#]', slug):
            raise ValueError('Invalid WooCommerce product URL')
        items = _store_json(parts.hostname, path + '?' + urlencode({'slug': slug}))
        product = next((item for item in items if isinstance(item, dict)
                        and isinstance(item.get('slug'), str) and unquote(item['slug']).lower() == slug), None
                       ) if isinstance(items, list) else None

    if (not isinstance(product, dict) or product.get('is_password_protected')
            or not isinstance(product.get('name'), str) or not product['name'].strip()
            or (product_id is not None and str(product.get('id')) != product_id)):
        raise LookupError('WooCommerce product not found')

    images = product.get('images')
    return {
        'title': product['name'].strip()[:100],
        'description': next((product[field][:16000] for field in ('short_description', 'description')
                             if isinstance(product.get(field), str) and product[field].strip()), ''),
        'images': [image['src'] for image in images[:6] if isinstance(image, dict)
                   and isinstance(image.get('src'), str) and 0 < len(image['src']) <= 2048]
        if isinstance(images, list) else [],
    }


def handle_product(handler):
    if not cfg.origin_ok(handler.headers):
        return handler.error_json(403, 'Origine non autorisée.')
    try:
        size = int(handler.headers.get('Content-Length', '0'))
        if not 0 < size <= 4096:
            raise ValueError
        data = json.loads(handler.rfile.read(size))
        url = data.get('url') if isinstance(data, dict) else None
        if not isinstance(url, str) or not 0 < len(url) <= 2048:
            raise ValueError
        _https_url(url)
    except ValueError:
        return handler.error_json(400, 'Indiquez le lien HTTPS public du produit WooCommerce.')

    if not _IMPORTS.acquire(blocking=False):
        return handler.error_json(429, 'Trop de demandes d’import. Réessayez dans quelques secondes.')
    try:
        result = product_from_url(url)
    except (ValueError, LookupError, OSError, HTTPException):
        return handler.error_json(422, 'Impossible de lire la fiche publique WooCommerce.')
    finally:
        _IMPORTS.release()

    handler.reply(200, json.dumps(result).encode(), 'application/json')
