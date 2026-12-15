"""Vérification avant déploiement + génération de shopify.app.toml.

Usage : python verifier_soumission.py [--toml] [--en-ligne] [--outils] [--deploy]
--deploy : génère la configuration et vérifie le serveur public avant la publication.
--outils : bloque aussi si un outil obligatoire manque sur ce poste (Node.js, Git, Shopify CLI…).
--en-ligne : teste aussi les identifiants auprès des régies (diagnostic_connexions.py).
N'affiche jamais la valeur des secrets.
"""
import json
import re
import sys
from urllib.request import build_opener

import app_config as cfg
from connectors import PROVIDERS, callback_for_display, missing_settings

FILES = ('i18n/zh-Hant.json', 'server.py', 'index.html', 'app_config.py', 'store.py', 'connectors.py', 'shopify_catalog.py',
         'shopify_privacy.py', 'diagnostics.py', 'diagnostic_connexions.py', 'translations_connexions.json', 'i18n/zh-Hans.json', 'i18n/extra.json', 'requirements.txt', 'Dockerfile',
         'analytics.py', 'geoip.py', 'translations_audience.json', 'package.json', 'billing.py', 'translations_facturation.json', 'legal.py',
         'extensions/diffuseo-pixel/shopify.extension.toml', 'extensions/diffuseo-pixel/src/index.js',
         'extensions/diffuseo-theme/shopify.extension.toml', 'extensions/diffuseo-theme/blocks/diffuseo-embed.liquid',
         'extensions/diffuseo-theme/blocks/like-button.liquid', 'extensions/diffuseo-theme/locales/en.default.json',
         'extensions/diffuseo-theme/locales/en.default.schema.json', 'outils.py', 'meta_ads.py', 'translations_meta.json')

TOML = '''# Généré par verifier_soumission.py — déployer avec : shopify app deploy
client_id = "{client_id}"
name = "Diffuséo Ads"
application_url = "{base}/shopify"
embedded = true

[build]
automatically_update_urls_on_dev = false

[access_scopes]
scopes = "{scopes}"
use_legacy_install_flow = false

[auth]
redirect_urls = ["{base}/shopify"]

[network_access]
allowed_sources = {sources}

[webhooks]
api_version = "{version}"

  [[webhooks.subscriptions]]
  topics = ["app/uninstalled", "app/scopes_update", "app_subscriptions/update"]
  uri = "{base}/webhooks/shopify/app"

  [[webhooks.subscriptions]]
  compliance_topics = ["customers/data_request", "customers/redact", "shop/redact"]
  uri = "{base}/webhooks/shopify/privacy"

[pos]
embedded = false
'''


def line(ok, label, detail=''):
    print(f'  [{"OK" if ok else "!!"}] {label}' + (f' — {detail}' if detail else ''))
    return ok


def write_shopify_config():
    client_id = cfg.SHOPIFY_API_KEY
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', client_id) or client_id == 'VOTRE_CLIENT_ID':
        raise ValueError('Renseignez le Client ID Shopify dans SHOPIFY_API_KEY.')
    if not cfg.SECURE or cfg.LOCAL:
        raise ValueError('Renseignez l’origine HTTPS publique du serveur dans APP_URL.')
    pixel_origin = cfg.env('SHOPIFY_PIXEL_ORIGIN') or cfg.BASE_URL
    if not cfg.valid_origin(pixel_origin) or not pixel_origin.startswith('https://'):
        raise ValueError('SHOPIFY_PIXEL_ORIGIN doit être une origine HTTPS sans chemin.')

    def quote_toml(value):
        return json.dumps(value, ensure_ascii=False)[1:-1]

    target = cfg.ROOT / 'shopify.app.toml'
    values = dict(client_id=client_id, base=cfg.BASE_URL,
                  scopes=cfg.SHOPIFY_SCOPES, version=cfg.SHOPIFY_API_VERSION)
    target.write_text(TOML.format(sources=json.dumps(list(dict.fromkeys([cfg.BASE_URL, pixel_origin]))), **{key: quote_toml(value) for key, value in values.items()}), encoding='utf-8')
    print(f'shopify.app.toml généré : {target}')


def prepare_deploy():
    from shopify_catalog import NoRedirect

    try:
        write_shopify_config()
        health_url = cfg.BASE_URL + '/healthz'
        with build_opener(NoRedirect).open(health_url, timeout=10) as response:
            if response.status != 200 or response.headers.get_content_type() != 'application/json':
                raise ValueError(f'Réponse inattendue sur {health_url}.')
            if json.loads(response.read(4096)) != {'ok': True}:
                raise ValueError(f'Contrôle de santé invalide sur {health_url}.')
    except (ValueError, OSError) as error:
        print(f'Déploiement bloqué : {error}', file=sys.stderr)
        return 2
    return 0


def main():
    if '--deploy' in sys.argv:
        return prepare_deploy()

    blockers = []
    print('Fichiers')
    for name in FILES:
        if not line((cfg.ROOT / name).is_file(), name):
            blockers.append('Fichier manquant : ' + name)

    print('\nOutils sur ce poste (déploiement avec Shopify CLI)')
    import outils
    for tool in outils.check_all(need_fly='--avec-fly' in sys.argv):
        version = f" {tool['version']}" if tool['version'] else ''
        if tool['ok']:
            line(True, tool['label'] + version, tool['why'])
        elif tool['required']:
            line(False, tool['label'] + version, tool['detail'] + ' → Installer-Outils-Windows.bat ou python outils.py --installer')
            if '--outils' in sys.argv:
                blockers.append('Outil manquant : ' + tool['label'])
        else:
            print(f"  [--] {tool['label']} (facultatif) — {tool['detail']} · {tool['why']}")
    print('\nAudience de la boutique')
    scopes = set(cfg.SHOPIFY_SCOPES.split(','))
    for scope in ('write_pixels', 'read_customer_events'):
        if not line(scope in scopes, 'Scope ' + scope):
            blockers.append('Scope manquant : ' + scope)
    try:
        import maxminddb  # noqa: F401
        line(True, 'Module maxminddb', 'géolocalisation ville')
    except ImportError:
        line(False, 'Module maxminddb', 'pip install -r requirements.txt (sinon pays/ville via en-têtes du proxy uniquement)')
    line((cfg.ROOT / 'node_modules').is_dir(), 'Dépendances des extensions',
         'présentes' if (cfg.ROOT / 'node_modules').is_dir() else 'lancez npm install avant shopify app deploy')

    print('\nServeur')
    if not line(cfg.SECURE, 'APP_URL en HTTPS', cfg.BASE_URL):
        blockers.append('APP_URL doit être une adresse HTTPS publique pour Shopify et les régies.')
    line(bool(cfg.env('APP_ENCRYPTION_KEY')), 'APP_ENCRYPTION_KEY',
         'défini' if cfg.env('APP_ENCRYPTION_KEY') else 'absent : clé générée dans DATA_DIR (sauvegardez le volume)')
    line(True, 'DATA_DIR', str(cfg.DATA_DIR))
    try:
        import cryptography  # noqa: F401
        line(True, 'Module cryptography')
    except ImportError:
        line(False, 'Module cryptography', 'pip install -r requirements.txt')
        blockers.append('Installer les dépendances (requirements.txt).')

    print('\nShopify')
    for key in ('SHOPIFY_API_KEY', 'SHOPIFY_API_SECRET'):
        if not line(bool(cfg.env(key)), key, 'présent' if cfg.env(key) else 'absent'):
            blockers.append(key + ' manquant.')
    line(True, 'Portée', cfg.SHOPIFY_SCOPES)
    line(True, 'Boutiques autorisées', ', '.join(sorted(cfg.SHOPIFY_ALLOWED_SHOPS)) or 'toutes (distribution publique)')
    line(not cfg.STANDALONE or cfg.LOCAL, 'Mode autonome désactivé en production',
         'ALLOW_STANDALONE=1 expose l’interface sans Shopify' if cfg.STANDALONE and not cfg.LOCAL else '')

    print('\nFacturation Shopify (Billing API)')
    import billing
    for key in billing.ORDER:
        conf = billing.PLANS[key]
        detail = 'gratuit' if not conf['monthly'] else (f"{conf['monthly']} $/mois ou {billing.annual_price(key)} $/an "
                                                        f"(-{billing.ANNUAL_DISCOUNT} %), essai {billing.TRIAL_DAYS} jours")
        line(True, 'Forfait ' + conf['name'], detail)
    forced = cfg.env('SHOPIFY_BILLING_TEST')
    line(forced != '1' or cfg.LOCAL, 'Charges réelles en production',
         'SHOPIFY_BILLING_TEST=1 force les charges de test' if forced == '1' else
         'test automatique sur les boutiques de développement')
    if forced == '1' and not cfg.LOCAL:
        blockers.append('Retirer SHOPIFY_BILLING_TEST=1 avant la publication.')
    line(True, 'Webhook app_subscriptions/update', cfg.BASE_URL + '/webhooks/shopify/app')
    line(not (cfg.ROOT / 'payment_links.py').exists(), 'Aucun paiement hors Shopify (Stripe/PayPal retirés)')

    print('\nFiche App Store (pages publiques)')
    line(True, 'Politique de confidentialité', cfg.BASE_URL + '/privacy')
    line(True, 'Page de support', cfg.BASE_URL + '/support')
    line(bool(cfg.env('SUPPORT_EMAIL')), 'SUPPORT_EMAIL', cfg.env('SUPPORT_EMAIL') or 'absent : renseignez une adresse de contact')
    line(bool(cfg.env('APP_PUBLISHER')), 'APP_PUBLISHER', cfg.env('APP_PUBLISHER') or 'absent : nom de l’éditeur affiché')
    if not cfg.env('SUPPORT_EMAIL'):
        blockers.append('SUPPORT_EMAIL manquant (pages confidentialité et support).')
    print('  [--] Accès aux données client protégées : demande de niveau 1 dans le Dev Dashboard (événements de paiement du pixel)')

    print('\nRégies publicitaires (URL de retour à enregistrer chez chaque régie)')
    ready = 0
    for provider, spec in PROVIDERS.items():
        missing = missing_settings(provider)
        ready += not missing
        line(not missing, spec['label'], 'prête' if not missing else 'manque ' + ', '.join(missing))
        print('       ' + callback_for_display(provider))
    print('  [--] Telegram Ads — publication manuelle sur https://ads.telegram.org/')
    if not ready:
        blockers.append('Aucune régie configurée.')
    if '--en-ligne' in sys.argv:
        import diagnostics
        print('\nTest en ligne des identifiants')
        for row in diagnostics.diagnose_all(None, use_cache=False)['providers']:
            if not row['checks'][0]['ok']:
                continue
            for check in row['checks'][1:]:
                if check['ok'] is False:
                    blockers.append(f"{row['label']} : {check['label']} — {check['detail']}")
            line(row['ready'], row['label'], 'identifiants validés' if row['ready'] else 'à corriger (voir ci-dessous)')
    else:
        print('  [--] Test en ligne des identifiants : relancez avec --en-ligne ou utilisez diagnostic_connexions.py')

    if '--toml' in sys.argv:
        try:
            write_shopify_config()
        except ValueError as error:
            blockers.append(str(error))

    print('\nRestant hors code (à faire par l’éditeur)')
    for item in ('Validation des apps développeur par chaque régie (accès API / app review Meta, jeton Google standard).',
                 'Fiche App Store : saisir les 3 forfaits payants Starter, Pro et Business (mêmes prix) dans la section Tarification du Partner Dashboard.',
                 'Fiche App Store : captures, vidéo de démonstration en anglais, identifiants de test, contact d’urgence.',
                 'Dev Dashboard : demander l’accès aux données client protégées (niveau 1), sans champs nominatifs.',
                 'Meta : revue d’application pour ads_management, pages_show_list et pages_read_engagement, puis test réel (création en pause, activation, résultats). Autres régies : préparées pour export seulement.'):
        print('  - ' + item)

    print('\nÉtat : ' + ('PRÊT À DÉPLOYER' if not blockers else 'À COMPLÉTER'))
    for reason in blockers:
        print('  - ' + reason)
    return 0 if not blockers else 2


if __name__ == '__main__':
    sys.exit(main())
