"""Webhooks Shopify : confidentialité (obligatoires) et cycle de vie de l'app.

L'app ne stocke aucune donnée client Shopify. Elle stocke par boutique : jetons Shopify,
jetons des régies publicitaires, comptes sélectionnés et statistiques d'audience anonymes
(visites, pages, paniers, achats, J'aime, abonnements : identifiant visiteur haché, pays et ville,
sans adresse IP, nom ni e-mail). Ces données sont supprimées à la désinstallation (app/uninstalled)
et à la demande shop/redact (la date de début d'essai gratuit est conservée
jusqu'à shop/redact pour éviter de redonner l'essai à chaque réinstallation). Les demandes customers/* ne portent sur aucune donnée identifiable.
"""
import base64
import hashlib
import hmac
import json
from urllib.parse import urlsplit

import app_config as cfg
import store

PATH = '/webhooks/shopify/privacy'
APP_PATH = '/webhooks/shopify/app'
TOPICS = frozenset({'customers/data_request', 'customers/redact', 'shop/redact'})
APP_TOPICS = frozenset({'app/uninstalled', 'app/scopes_update', 'app_subscriptions/update'})
MAX_BYTES = 262144


def verify_delivery(body, signature, secret):
    if not isinstance(signature, str) or not signature.isascii():
        return False
    digest = hmac.new(secret.encode('utf-8'), body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode('ascii'), signature)


def handle_privacy(handler):
    path = urlsplit(handler.path).path
    if path not in (PATH, APP_PATH):
        return False
    allowed = TOPICS if path == PATH else APP_TOPICS

    def reply(code):
        handler.reply(code, b'', 'text/plain; charset=utf-8')
        return True

    secret = cfg.SHOPIFY_API_SECRET
    if not secret:
        return reply(503)
    try:
        size = int(handler.headers.get('Content-Length', ''))
    except ValueError:
        return reply(400)
    if not 0 <= size <= MAX_BYTES:
        return reply(413)
    body = handler.rfile.read(size)
    if not verify_delivery(body, handler.headers.get('X-Shopify-Hmac-Sha256'), secret):
        return reply(401)
    topic = handler.headers.get('X-Shopify-Topic')
    if topic not in allowed:
        return reply(400)
    if handler.headers.get('Content-Type', '').split(';', 1)[0].strip().lower() != 'application/json':
        return reply(415)
    try:
        payload = json.loads(body)
        if len(body) != size or not isinstance(payload, dict):
            return reply(400)
    except (ValueError, UnicodeError):
        return reply(400)

    shop = (handler.headers.get('X-Shopify-Shop-Domain') or payload.get('shop_domain') or '').lower()
    if topic == 'app_subscriptions/update':
        import billing
        billing.handle_webhook(shop, payload)
        return reply(200)
    if topic in ('app/uninstalled', 'shop/redact') and cfg.SHOP_HOST.fullmatch(shop):
        store.delete_shop(shop, keep_trial=topic == 'app/uninstalled')
        print(f'Webhook {topic} : données supprimées pour {shop}', flush=True)
    # customers/data_request et customers/redact : aucune donnée client n'est conservée.
    return reply(200)
