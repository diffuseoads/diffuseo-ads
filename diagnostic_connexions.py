"""Teste automatiquement la connexion à chaque régie, sans ouvrir de navigateur.

Usage :
  python diagnostic_connexions.py                  # toutes les régies
  python diagnostic_connexions.py --regie google   # une seule régie (option répétable)
  python diagnostic_connexions.py --boutique ma-boutique.myshopify.com   # teste aussi les comptes connectés
  python diagnostic_connexions.py --json           # sortie JSON (CI, supervision)

Code de sortie : 0 si toutes les régies configurées sont prêtes, 2 sinon. N'affiche jamais les secrets.
"""
import argparse
import json
import sys

import app_config as cfg
import connectors
import diagnostics
import store

SYMBOLS = {True: 'OK', False: '!!', None: '--'}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Diagnostic automatique des connexions Diffuséo Ads.')
    parser.add_argument('--regie', action='append', choices=sorted(connectors.PROVIDERS), help='Régie à tester')
    parser.add_argument('--boutique', help='Boutique Shopify dont les connexions existantes doivent être testées')
    parser.add_argument('--json', action='store_true', help='Sortie JSON')
    args = parser.parse_args(argv)

    shop = None
    if args.boutique:
        store.init()
        shop = 'local' if args.boutique == 'local' else args.boutique.strip().lower()
    report = diagnostics.diagnose_all(shop, args.regie, use_cache=False)
    configured = [p for p in report['providers'] if p['checks'][0]['ok']]
    ready = [p for p in configured if p['ready']]

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f'=== Diagnostic des connexions · {cfg.BASE_URL} ===')
        public = report['public']
        print(f"[{SYMBOLS[public['ok']]}] {public['label']} : {public['detail']}")
        if public.get('fix') and public['ok'] is not True:
            print('     → ' + public['fix'])
        for row in report['providers']:
            print(f"\n{row['label']} — {'PRÊTE' if row['ready'] and row['checks'][0]['ok'] else 'À CORRIGER' if row['checks'][0]['ok'] else 'NON CONFIGURÉE'}")
            print('     URL de retour : ' + row['callback'])
            for check in row['checks']:
                if check['key'] == 'public':
                    continue
                print(f"  [{SYMBOLS[check['ok']]}] {check['label']}" + (f" : {check['detail']}" if check['detail'] else ''))
                if check.get('fix') and check['ok'] is not True:
                    print('       → ' + check['fix'])
        print('\nLégende : OK validé · !! à corriger · -- non vérifiable automatiquement (sera testé à la connexion)')
        print(f'Bilan : {len(ready)} régie(s) prête(s) sur {len(configured)} configurée(s).')
        print('Telegram Ads : publication manuelle sur https://ads.telegram.org/ (pas d’API de connexion).')
    return 0 if configured and len(ready) == len(configured) else 2


if __name__ == '__main__':
    sys.exit(main())
