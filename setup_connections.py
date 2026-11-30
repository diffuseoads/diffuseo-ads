"""Assistant de configuration : écrit un fichier .env complet (Shopify + régies), chargé
automatiquement par server.py.

Automatisations : clé de chiffrement générée, URL de retour copiée dans le presse-papiers,
console de la régie ouverte dans le navigateur, import du fichier JSON du client OAuth Google,
test automatique des identifiants auprès des régies, envoi des variables vers Fly.io.

Options : --fichier-google chemin/client_secret.json · --sans-navigateur · --sans-test Les secrets restent dans .env (droits 600), jamais dans le HTML
ni dans connections.json. Pour un hébergeur (Render, Fly.io, Railway…), copiez les mêmes
variables dans son tableau de bord.
"""
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
ENV_PATH = ROOT / '.env'

PROVIDERS = {
    '1': ('meta', 'Meta (Facebook et Instagram)'),
    '2': ('google', 'Google Ads (Search et YouTube)'),
    '3': ('tiktok', 'TikTok Ads'),
    '4': ('microsoft', 'Microsoft Ads'),
    '5': ('pinterest', 'Pinterest Ads'),
}
CALLBACKS = {'meta': '/meta/callback'}
CONSOLES = {
    'meta': 'https://developers.facebook.com/apps/',
    'google': 'https://console.cloud.google.com/apis/credentials',
    'tiktok': 'https://business-api.tiktok.com/portal/apps',
    'microsoft': 'https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade',
    'pinterest': 'https://developers.pinterest.com/apps/',
}
HELP = {
    'meta': 'developers.facebook.com > Mon app > Facebook Login > Paramètres > URI de redirection OAuth valides',
    'google': 'console.cloud.google.com > API et services > Identifiants > Client OAuth Web > URI de redirection autorisés',
    'tiktok': 'business-api.tiktok.com > My Apps > Advertiser redirect URL (puis copiez l’Advertiser authorization URL)',
    'microsoft': 'portal.azure.com > Inscriptions d’applications > Authentification > Web > URI de redirection',
    'pinterest': 'developers.pinterest.com > My apps > Configure > Redirect URIs',
}


def read_env():
    values = {}
    if ENV_PATH.is_file():
        for line in ENV_PATH.read_text(encoding='utf-8').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                key, value = line.split('=', 1)
                values[key.strip()] = value.strip().strip('"')
    return values


def write_env(values):
    lines = ['# Généré par setup_connections.py — ne pas publier ce fichier.']
    for key in sorted(values):
        if values[key]:
            lines.append(f'{key}="{values[key]}"')
    tmp = ENV_PATH.with_suffix('.tmp')
    tmp.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(ENV_PATH)


def https_origin(raw):
    url = urlsplit(raw.strip().rstrip('/'))
    local = url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1')
    if (url.scheme != 'https' and not local) or not url.hostname or url.path or url.query or url.fragment or url.username:
        raise ValueError('Saisissez uniquement l’adresse HTTPS du serveur, sans chemin (ex. https://diffuseo.exemple.com).')
    return url.geturl()


def callback_for(origin, provider):
    return origin + CALLBACKS.get(provider, f'/connect/{provider}/callback')


def copy_to_clipboard(text):
    """Copie dans le presse-papiers si un outil système est disponible (Windows, macOS, Linux)."""
    for command in (['clip'], ['pbcopy'], ['wl-copy'], ['xclip', '-selection', 'clipboard'], ['xsel', '-ib']):
        if shutil.which(command[0]):
            try:
                subprocess.run(command, input=text.encode('utf-16le' if command[0] == 'clip' else 'utf-8'),
                               check=True, timeout=5)
                return True
            except (subprocess.SubprocessError, OSError):
                continue
    return False


def ensure_encryption_key(values):
    if values.get('APP_ENCRYPTION_KEY'):
        return False
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        print('Module cryptography absent : clé de chiffrement non générée (pip install -r requirements.txt).')
        return False
    values['APP_ENCRYPTION_KEY'] = Fernet.generate_key().decode()
    return True


def load_google_client(path, callback):
    """Lit le fichier client_secret_….json téléchargé depuis la console Google Cloud."""
    data = json.loads(Path(path.strip().strip('"')).expanduser().read_text(encoding='utf-8'))
    client = data.get('web') or data.get('installed')
    if not isinstance(client, dict) or not client.get('client_id') or not client.get('client_secret'):
        raise ValueError('Fichier Google invalide : client OAuth « Application Web » attendu.')
    if 'web' not in data:
        raise ValueError('Ce client OAuth est de type « Ordinateur ». Créez un client « Application Web ».')
    uris = client.get('redirect_uris') or []
    if callback not in uris:
        print('   Attention : ce client ne déclare pas encore ' + callback)
        print('   Ajoutez-la dans « URI de redirection autorisés » puis enregistrez (le diagnostic le vérifiera).')
    else:
        print('   URL de retour déjà déclarée dans le client Google.')
    return client['client_id'], client['client_secret']


def push_fly_secrets(values):
    """Envoie les variables vers Fly.io si flyctl est installé et fly.toml présent."""
    tool = shutil.which('fly') or shutil.which('flyctl')
    if not tool or not (ROOT / 'fly.toml').is_file():
        return
    if input('\nEnvoyer ces variables vers Fly.io (fly secrets import) ? (o/N) : ').strip().lower() not in ('o', 'oui', 'y'):
        return
    payload = ''.join(f'{k}={v}\n' for k, v in sorted(values.items()) if v and '\n' not in v)
    code = subprocess.run([tool, 'secrets', 'import'], input=payload.encode(), cwd=ROOT).returncode
    print('Variables envoyées à Fly.io.' if code == 0 else 'Échec de fly secrets import (connectez-vous : fly auth login).')


def ask(label, current='', secret=False, required=True, pattern=None, hint=''):
    shown = ' [déjà défini, Entrée pour conserver]' if current else ''
    prompt = f'{label}{hint}{shown} : '
    value = (getpass.getpass(prompt) if secret else input(prompt)).strip() or current
    if required and not value:
        raise ValueError(label + ' requis.')
    if value and pattern and not re.fullmatch(pattern, value):
        raise ValueError(label + ' invalide.')
    return value


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    browser = '--sans-navigateur' not in argv
    google_file = argv[argv.index('--fichier-google') + 1] if '--fichier-google' in argv[:-1] else ''
    values = read_env()
    print('=== Diffuséo Ads v52 · configuration des connexions ===\n')
    origin = https_origin(ask('Adresse publique HTTPS de l’application', values.get('APP_URL', '')))
    values['APP_URL'] = origin
    if ensure_encryption_key(values):
        print('Clé de chiffrement APP_ENCRYPTION_KEY générée automatiquement.')

    if input('\nConfigurer l’application Shopify ? (o/N) : ').strip().lower() in ('o', 'oui', 'y'):
        print('Dev Dashboard Shopify > votre app > Paramètres : Client ID et Secret.')
        values['SHOPIFY_API_KEY'] = ask('SHOPIFY_API_KEY (Client ID)', values.get('SHOPIFY_API_KEY', ''))
        values['SHOPIFY_API_SECRET'] = ask('SHOPIFY_API_SECRET', values.get('SHOPIFY_API_SECRET', ''), secret=True)

    print('\nRégies disponibles :')
    for key, (_, label) in PROVIDERS.items():
        print(f'  {key}. {label}')
    print('  Telegram Ads : pas d’API de connexion, publication sur https://ads.telegram.org/')
    raw = input('Numéros à configurer, séparés par des espaces (ex. 1 2 5) : ').split()
    if any(choice not in PROVIDERS for choice in raw):
        raise ValueError('Choix invalide.')
    for choice in dict.fromkeys(raw):
        provider, label = PROVIDERS[choice]
        P = provider.upper()
        print(f'\n--- {label} ---')
        callback = callback_for(origin, provider)
        copied = copy_to_clipboard(callback)
        print('1) Enregistrez cette URL de retour : ' + callback + ('  (copiée dans le presse-papiers)' if copied else ''))
        print('   Où : ' + HELP[provider])
        if browser and input('   Ouvrir la console développeur dans le navigateur ? (O/n) : ').strip().lower() in ('', 'o', 'oui', 'y'):
            webbrowser.open(CONSOLES[provider])
        imported = False
        if provider == 'google':
            path = google_file or input('   Fichier client_secret_….json téléchargé (glisser-déposer, Entrée pour saisir à la main) : ').strip()
            if path:
                values['GOOGLE_CLIENT_ID'], values['GOOGLE_APP_SECRET'] = load_google_client(path, callback)
                print('   ID client et secret Google importés depuis le fichier.')
                imported = True
        if not imported:
            values[f'{P}_CLIENT_ID'] = ask('ID client / App ID', values.get(f'{P}_CLIENT_ID', ''),
                                           pattern=r'\d+' if provider == 'meta' else None)
            values[f'{P}_APP_SECRET'] = ask('Secret de l’application', values.get(f'{P}_APP_SECRET', ''), secret=True)
        if provider == 'meta':
            values['META_VERSION'] = ask('Version Graph API', values.get('META_VERSION', ''), pattern=r'v\d+\.\d+', hint=' (ex. v24.0)')
        if provider == 'google':
            values['GOOGLE_VERSION'] = ask('Version Google Ads API', values.get('GOOGLE_VERSION', 'v26'), pattern=r'v\d+')
            values['GOOGLE_DEVELOPER_TOKEN'] = ask('Jeton développeur Google Ads (facultatif, laisser vide)', values.get('GOOGLE_DEVELOPER_TOKEN', ''), secret=True)
        if provider == 'microsoft':
            values['MICROSOFT_DEVELOPER_TOKEN'] = ask('Developer token Microsoft Ads', values.get('MICROSOFT_DEVELOPER_TOKEN', ''), secret=True)
        if provider == 'tiktok':
            link = ask('Advertiser authorization URL (copiée du portail)', values.get('TIKTOK_AUTHORIZATION_URL', ''), required=False)
            if link:
                uri = urlsplit(link)
                if uri.scheme != 'https' or uri.hostname not in ('ads.tiktok.com', 'business-api.tiktok.com'):
                    raise ValueError('URL d’autorisation TikTok invalide.')
                values['TIKTOK_AUTHORIZATION_URL'] = link

    write_env(values)
    print(f'\nConfiguration enregistrée dans {ENV_PATH} (gardez ce fichier privé).')
    if '--sans-test' not in argv:
        print('\nTest automatique des identifiants auprès des régies…')
        subprocess.call([sys.executable, str(ROOT / 'diagnostic_connexions.py')], cwd=ROOT)
    push_fly_secrets(values)
    print('Vérification complète : python verifier_soumission.py · diagnostic : python diagnostic_connexions.py')
    if input('Démarrer le serveur maintenant ? (O/n) : ').strip().lower() in ('', 'o', 'oui', 'y'):
        return subprocess.call([sys.executable, str(ROOT / 'server.py'), '--open'], cwd=ROOT)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, EOFError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
