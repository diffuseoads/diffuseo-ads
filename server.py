import json
import time
import threading
import shutil
import subprocess
import sys
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Timer
from urllib.parse import urlsplit

import analytics
import app_config as cfg
import store
import woo_catalog
from connectors import route as connector_route, start_background_refresh
from standalone_auth import route as standalone_auth_route
import billing
import saas_routes
import google_ads
import meta_ads
import meta_privacy
import ai
from shopify_catalog import handle_catalog
from shopify_privacy import handle_privacy
from shopify_catalog import authenticate
from legal import handle_legal

VOICES = {"fr": "fr", "en": "en-gb", "it": "it", "de": "de", "pt": "pt-pt", "ru": "ru", "zh": "cmn", "zht": "cmn"}
# Dictionnaires chargés à la demande par l'interface (ajouter ici zh-Hant.json pour le chinois traditionnel).
I18N_FILES = {"zh-Hans": "i18n/zh-Hans.json", "zh-Hant": "i18n/zh-Hant.json"}
QUIET = ('/meta/', '/connect/', '/webhooks/', '/shopify', '/api/', '/healthz', '/pixel/')


class _HeadOnly:
    """Laisse passer les en-têtes (un seul envoi à end_headers) et ignore le corps."""

    def __init__(self, real):
        self.real = real
        self.sent = False

    def write(self, data):
        if not self.sent:
            self.sent = True
            self.real.write(data)
        return len(data)

    def flush(self):
        self.real.flush()


class Handler(SimpleHTTPRequestHandler):
    server_version = 'DiffuseoAds/58'
    sys_version = ''

    def log_message(self, format, *args):
        if not self.path.startswith(QUIET):
            super().log_message(format, *args)

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        self.send_header('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        if cfg.SECURE:
            self.send_header('Strict-Transport-Security', 'max-age=31536000')
        super().end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/healthz':
            return self.reply(200, b'{"ok":true}', 'application/json')
        if meta_privacy.route(self, 'GET'):
            return
        if saas_routes.route(self, 'GET'):
            return
        if handle_legal(self):
            return
        if path.startswith('/i18n/') and path.endswith('.json'):
            target = I18N_FILES.get(path[len('/i18n/'):-len('.json')])
            if target and (cfg.ROOT / target).is_file():
                return self.reply(200, (cfg.ROOT / target).read_bytes(), 'application/json; charset=utf-8',
                                  {'Cache-Control': 'public, max-age=300'})
            return self.error_json(404, 'Langue indisponible.')
        if handle_catalog(self):
            return
        if standalone_auth_route(self, 'GET'):
            return
        if self._locked():
            return
        if connector_route(self, 'GET'):
            return
        if analytics.route(self, 'GET'):
            return
        if billing.route(self, 'GET'):
            return
        if google_ads.route(self, 'GET'):
            return
        if meta_ads.route(self, 'GET'):
            return
        if ai.route(self, 'GET'):
            return
        if path in ('/', '/index.html'):
            self.path = '/index.html'
            return super().do_GET()
        # Ne jamais exposer le dépôt (sources Python, configuration, secrets,
        # bases locales, tests ou documents internes) via SimpleHTTPRequestHandler.
        # Seule l'icône explicitement publique est servie comme fichier statique.
        if path == '/assets/icone-diffuseo-ads.png':
            return super().do_GET()
        return self.send_error(404)

    def _locked(self):
        """Refuse l'accès aux fonctions de l'app tant qu'aucun abonnement n'est souscrit."""
        if not urlsplit(self.path).path.startswith(billing.GATE_PREFIXES):
            return False
        shop, token = authenticate(self)
        return billing.gate(self, shop, token)

    def do_HEAD(self):
        if urlsplit(self.path).path == '/healthz':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', '11')
            self.end_headers()
            return
        if urlsplit(self.path).path in ('/', '/index.html', '/test', '/privacy', '/confidentialite', '/support', '/about', '/a-propos', '/pricing', '/tarifs', '/shopify') or urlsplit(self.path).path.startswith('/i18n/') or urlsplit(self.path).path == '/assets/icone-diffuseo-ads.png':
            # HEAD des pages publiques : mêmes en-têtes que GET, sans corps (vérificateurs de liens des régies).
            real = self.wfile
            self.wfile = _HeadOnly(real)
            try:
                self.do_GET()
            finally:
                self.wfile = real
            return
        self.send_error(405)

    def do_OPTIONS(self):
        if analytics.handle_collect(self):
            return
        self.send_error(405)

    def do_DELETE(self):
        if not saas_routes.strict_cookie_origin(self) or self._locked():
            return
        if analytics.route(self, 'DELETE'):
            return
        self.error_json(404, 'Route inconnue.')

    def reply(self, status, body, mime, headers=None):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        if 'Cache-Control' not in (headers or {}):
            self.send_header('Cache-Control', 'no-store')
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def error_json(self, status, message):
        self.reply(status, json.dumps({'error': message}).encode(), 'application/json')

    def do_POST(self):
        if meta_privacy.route(self, 'POST'):
            return
        if saas_routes.route(self, 'POST') or not saas_routes.strict_cookie_origin(self):
            return
        if analytics.handle_collect(self):
            return
        if handle_privacy(self):
            return
        if standalone_auth_route(self, 'POST'):
            return
        if urlsplit(self.path).path == woo_catalog.PATH:
            return woo_catalog.handle_product(self)
        if self._locked():
            return
        if connector_route(self, 'POST'):
            return
        if analytics.route(self, 'POST'):
            return
        if billing.route(self, 'POST'):
            return
        if google_ads.route(self, 'POST'):
            return
        if meta_ads.route(self, 'POST'):
            return
        if ai.route(self, 'POST'):
            return
        if urlsplit(self.path).path != '/voice':
            return self.error_json(404, 'Route inconnue.')
        if not cfg.origin_ok(self.headers):
            return self.error_json(403, 'Origine non autorisée.')
        shop, _ = authenticate(self)
        if not shop:
            return self.error_json(401, 'Session Shopify invalide ou expirée.')
        if not billing.limits(shop)['voice']:
            return self.error_json(403, 'La voix off est incluse à partir du forfait Pro.')
        if not voice_rate_ok(shop):
            return self.error_json(429, 'Trop de demandes de voix off. Réessayez dans une minute.')
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 4096:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            script = data['text'].strip()
            language = data.get('language', 'fr')
            if not isinstance(language, str) or language not in VOICES:
                return self.error_json(400, 'Langue de narration indisponible.')
            if not 0 < len(script) <= 450:
                raise ValueError
        except (ValueError, KeyError, AttributeError, TypeError):
            return self.error_json(400, 'Le texte doit contenir de 1 à 450 caractères.')
        engine = shutil.which('espeak-ng')
        if not engine:
            return self.error_json(503, 'Installez eSpeak NG pour générer la voix.')
        try:
            audio = subprocess.run([engine, '-v', VOICES[language], '-s', '155', '--stdout', '--stdin'],
                                   input=script.encode(), capture_output=True, check=True, timeout=20).stdout
        except (subprocess.SubprocessError, OSError):
            return self.error_json(502, 'La synthèse vocale a échoué.')
        self.reply(200, audio, 'audio/wav')


_voice_calls = {}
_voice_lock = threading.Lock()
VOICE_PER_MINUTE = 20


def voice_rate_ok(shop, now=None):
    """Limite la synthèse vocale à VOICE_PER_MINUTE demandes par boutique et par minute."""
    minute = int((now or time.time()) // 60)
    with _voice_lock:
        window, used = _voice_calls.get(shop, (minute, 0))
        if window != minute:
            window, used = minute, 0
        if used >= VOICE_PER_MINUTE:
            return False
        _voice_calls[shop] = (window, used + 1)
        return True


def main():
    store.init()
    start_background_refresh()
    analytics.start_background_tasks()
    with ThreadingHTTPServer((cfg.HOST, cfg.PORT), partial(Handler, directory=str(cfg.ROOT))) as server:
        local = f'http://127.0.0.1:{cfg.PORT}/'
        print(f'Diffuséo Ads v58 en écoute sur {cfg.HOST}:{cfg.PORT}', flush=True)
        print(f'Adresse publique configurée : {cfg.BASE_URL}', flush=True)
        if '--open' in sys.argv:
            Timer(0.3, lambda: webbrowser.open(cfg.BASE_URL + '/' if cfg.LOCAL else local)).start()
        server.serve_forever()


if __name__ == '__main__':
    main()
