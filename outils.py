"""Vérifie et installe les logiciels nécessaires à Diffuséo Ads sur ce poste.

  python outils.py              contrôle seulement (code 0 si les outils obligatoires sont présents, 2 sinon)
  python outils.py --installer  installe ce qui manque (winget sous Windows, Homebrew sous macOS, apt sous Linux)
  python outils.py --avec-fly   rend flyctl obligatoire (hébergement Fly.io)
  python outils.py --json       résultat lisible par une machine

Outils obligatoires : Python 3.9+, cryptography, Node.js 22.12+, npm, Git 2.28+,
Shopify CLI (installé dans le projet par « npm install »). maxminddb est facultatif : la géolocalisation
utilise les en-têtes du proxy si la base locale ou le module n'est pas disponible.
Outils facultatifs : flyctl (Fly.io), eSpeak NG (voix off en local), Docker (test de l'image).
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SYSTEM = platform.system()  # Windows, Darwin, Linux
WINDOWS = SYSTEM == 'Windows'

# Minimum Node.js et Git exigés par Shopify CLI : https://shopify.dev/docs/api/shopify-cli
TOOLS = [
    {'id': 'python', 'label': 'Python', 'min': (3, 9), 'required': True,
     'why': 'serveur et scripts', 'url': 'https://www.python.org/downloads/',
     'winget': 'Python.Python.3.12', 'brew': 'python@3.12', 'apt': 'python3 python3-pip'},
    {'id': 'modules', 'label': 'Modules Python (requirements.txt)', 'required': True,
     'why': 'chiffrement des jetons (MaxMind est facultatif)', 'url': 'https://pip.pypa.io/'},
    {'id': 'node', 'label': 'Node.js', 'cmd': ['node', '--version'], 'min': (22, 12), 'required': True,
     'why': 'Shopify CLI, pixel web', 'url': 'https://nodejs.org/',
     'winget': 'OpenJS.NodeJS.LTS', 'brew': 'node', 'apt': None},
    {'id': 'npm', 'label': 'npm', 'cmd': ['npm', '--version'], 'required': True,
     'why': 'installation des extensions', 'url': 'https://nodejs.org/'},
    {'id': 'git', 'label': 'Git', 'cmd': ['git', '--version'], 'min': (2, 28), 'required': True,
     'why': 'exigé par Shopify CLI', 'url': 'https://git-scm.com/downloads',
     'winget': 'Git.Git', 'brew': 'git', 'apt': 'git'},
    {'id': 'shopify', 'label': 'Shopify CLI', 'required': True,
     'why': 'shopify app deploy', 'url': 'https://shopify.dev/docs/api/shopify-cli'},
    {'id': 'fly', 'label': 'flyctl (Fly.io)', 'cmd': ['fly', 'version'], 'alt': ['flyctl', 'version'], 'required': False,
     'why': 'déploiement sur Fly.io et envoi des secrets', 'url': 'https://fly.io/docs/flyctl/install/',
     'brew': 'flyctl'},
    {'id': 'espeak', 'label': 'eSpeak NG', 'cmd': ['espeak-ng', '--version'], 'required': False,
     'why': 'voix off dans les vidéos en local (déjà inclus dans l’image Docker)', 'url': 'https://github.com/espeak-ng/espeak-ng/releases',
     'winget': 'eSpeak-NG.eSpeak-NG', 'brew': 'espeak-ng', 'apt': 'espeak-ng'},
    {'id': 'docker', 'label': 'Docker', 'cmd': ['docker', '--version'], 'required': False,
     'why': 'tester l’image avant déploiement', 'url': 'https://docs.docker.com/get-docker/',
     'winget': 'Docker.DockerDesktop', 'brew': None, 'apt': None, 'manual': True},
]

WINDOWS_EXTRA_PATHS = {
    'node': [r'%ProgramFiles%\nodejs'],
    'npm': [r'%ProgramFiles%\nodejs'],
    'git': [r'%ProgramFiles%\Git\cmd'],
    'espeak-ng': [r'%ProgramFiles%\eSpeak NG', r'%ProgramFiles(x86)%\eSpeak NG'],
    'fly': [r'%USERPROFILE%\.fly\bin'],
    'flyctl': [r'%USERPROFILE%\.fly\bin'],
}
UNIX_EXTRA_PATHS = {'fly': ['~/.fly/bin'], 'flyctl': ['~/.fly/bin']}


def which(name):
    found = shutil.which(name)
    if found:
        return found
    extra = WINDOWS_EXTRA_PATHS if WINDOWS else UNIX_EXTRA_PATHS
    for folder in extra.get(name, []):
        folder = os.path.expanduser(os.path.expandvars(folder))
        for suffix in (('.exe', '.cmd', '') if WINDOWS else ('',)):
            candidate = Path(folder) / (name + suffix)
            if candidate.is_file():
                return str(candidate)
    return None


def run(cmd, timeout=60):
    exe = which(cmd[0])
    if not exe:
        return None
    try:
        out = subprocess.run([exe] + cmd[1:], capture_output=True, text=True, timeout=timeout,
                             encoding='utf-8', errors='replace')
    except (OSError, subprocess.SubprocessError):
        return None
    return (out.stdout or out.stderr or '').strip() if out.returncode == 0 else None


def version_tuple(text):
    match = re.search(r'(\d+)\.(\d+)(?:\.(\d+))?', text or '')
    return tuple(int(part or 0) for part in match.groups()) if match else None


def missing_modules():
    names = []
    req = ROOT / 'requirements.txt'
    if not req.is_file():
        return ['requirements.txt introuvable']
    import importlib.util
    module_names = {'cryptography': 'cryptography', 'maxminddb': 'maxminddb'}
    optional_packages = {'maxminddb'}
    for raw in req.read_text(encoding='utf-8').splitlines():
        package = re.split(r'[<>=!~\[; ]', raw.strip(), maxsplit=1)[0]
        if package and not package.startswith('#') and package.lower() not in optional_packages:
            if importlib.util.find_spec(module_names.get(package.lower(), package.replace('-', '_'))) is None:
                names.append(package)
    return names


def shopify_cli():
    local = ROOT / 'node_modules' / '.bin' / ('shopify.cmd' if WINDOWS else 'shopify')
    if local.is_file():
        try:
            out = subprocess.run([str(local), 'version'], capture_output=True, text=True, timeout=90,
                                 encoding='utf-8', errors='replace')
            if out.returncode == 0:
                return (out.stdout or '').strip().splitlines()[-1], 'projet (npx shopify)'
        except (OSError, subprocess.SubprocessError):
            pass
    text = run(['shopify', 'version'], timeout=90)
    return (text.splitlines()[-1], 'global') if text else (None, None)


def check(tool, need_fly=False):
    required = tool['required'] or (tool['id'] == 'fly' and need_fly)
    result = {'id': tool['id'], 'label': tool['label'], 'required': required, 'why': tool['why'],
              'url': tool['url'], 'ok': False, 'version': None, 'detail': ''}
    if tool['id'] == 'python':
        result['version'] = platform.python_version()
        result['ok'] = sys.version_info[:2] >= tool['min']
        result['detail'] = sys.executable if result['ok'] else 'version trop ancienne (3.9 minimum)'
    elif tool['id'] == 'modules':
        missing = missing_modules()
        result['ok'] = not missing
        result['detail'] = 'tous présents' if not missing else 'manquants : ' + ', '.join(missing)
    elif tool['id'] == 'shopify':
        version, where = shopify_cli()
        result.update(ok=bool(version), version=version,
                      detail=where if version else 'absent : lancez « npm install » dans ce dossier')
    else:
        text = run(tool['cmd']) or (run(tool['alt']) if tool.get('alt') else None)
        if text is None:
            result['detail'] = 'absent'
        else:
            result['version'] = version_tuple(text) and '.'.join(map(str, version_tuple(text)))
            minimum = tool.get('min')
            result['ok'] = not minimum or (version_tuple(text) or (0,)) >= minimum
            result['detail'] = 'installé' if result['ok'] else 'version trop ancienne (minimum %s)' % '.'.join(map(str, minimum))
    return result


def check_all(need_fly=False):
    return [check(tool, need_fly) for tool in TOOLS]


def refresh_path():
    """Ajoute au PATH du processus les dossiers des outils installés pendant cette session."""
    extra = WINDOWS_EXTRA_PATHS if WINDOWS else UNIX_EXTRA_PATHS
    folders = {os.path.expanduser(os.path.expandvars(f)) for group in extra.values() for f in group}
    if WINDOWS:
        try:
            import winreg
            for root, key in ((winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'),
                              (winreg.HKEY_CURRENT_USER, 'Environment')):
                with winreg.OpenKey(root, key) as handle:
                    value = winreg.QueryValueEx(handle, 'Path')[0]
                    folders.update(os.path.expandvars(part) for part in value.split(';') if part)
        except OSError:
            pass
    current = os.environ.get('PATH', '').split(os.pathsep)
    os.environ['PATH'] = os.pathsep.join(current + [f for f in folders if f and f not in current and Path(f).is_dir()])


def install_command(tool):
    if tool['id'] == 'modules':
        return [sys.executable, '-m', 'pip', 'install', '-r', str(ROOT / 'requirements.txt')]
    if tool['id'] == 'shopify':
        npm = which('npm')
        return [npm, 'install'] if npm else None
    if tool['id'] == 'npm':
        return None  # fourni avec Node.js
    if tool.get('manual'):
        return None
    if tool['id'] == 'fly':
        if WINDOWS:
            shell = which('pwsh') or which('powershell')
            return [shell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command',
                    'iwr https://fly.io/install.ps1 -useb | iex'] if shell else None
        if SYSTEM == 'Darwin' and which('brew'):
            return ['brew', 'install', 'flyctl']
        return ['sh', '-c', 'curl -L https://fly.io/install.sh | sh']
    if WINDOWS and tool.get('winget') and which('winget'):
        return ['winget', 'install', '--id', tool['winget'], '-e', '--source', 'winget',
                '--accept-package-agreements', '--accept-source-agreements']
    if SYSTEM == 'Darwin' and tool.get('brew') and which('brew'):
        return ['brew', 'install', tool['brew']]
    if SYSTEM == 'Linux' and tool.get('apt') and which('apt-get'):
        prefix = [] if hasattr(os, 'geteuid') and os.geteuid() == 0 else ['sudo']
        return prefix + ['apt-get', 'install', '-y'] + tool['apt'].split()
    return None


def install_missing(results, include_optional):
    spec = {tool['id']: tool for tool in TOOLS}
    order = ['git', 'node', 'modules', 'shopify', 'fly', 'espeak']
    todo = [r for r in results if not r['ok'] and (r['required'] or include_optional)]
    todo.sort(key=lambda r: order.index(r['id']) if r['id'] in order else 99)
    for result in todo:
        tool = spec[result['id']]
        if result['id'] == 'shopify':
            refresh_path()
        command = install_command(tool)
        if not command or not command[0]:
            print(f"  [--] {tool['label']} : installation manuelle → {tool['url']}")
            continue
        print(f"\n> {tool['label']} : {' '.join(command)}", flush=True)
        try:
            code = subprocess.call(command, cwd=ROOT)
        except OSError as error:
            code = error
        print(f"  {'[OK]' if code == 0 else '[!!]'} {tool['label']}" + ('' if code == 0 else f' (code {code}) → {tool["url"]}'))
        refresh_path()


def show(results):
    print('Outils sur ce poste (%s)' % SYSTEM)
    for r in results:
        mark = 'OK' if r['ok'] else ('!!' if r['required'] else '--')
        version = f" {r['version']}" if r['version'] else ''
        kind = '' if r['required'] else ' (facultatif)'
        print(f"  [{mark}] {r['label']}{version}{kind} — {r['detail']} · {r['why']}")
        if not r['ok']:
            print(f"       → {r['url']}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    need_fly = '--avec-fly' in argv
    results = check_all(need_fly)
    if '--installer' in argv:
        if any(not r['ok'] and (r['required'] or '--sans-facultatifs' not in argv) for r in results):
            print('Installation des outils manquants…')
            install_missing(results, include_optional='--sans-facultatifs' not in argv)
            refresh_path()
            results = check_all(need_fly)
        print()
    if '--json' in argv:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        show(results)
        missing = [r['label'] for r in results if r['required'] and not r['ok']]
        print('\nBilan : ' + ('tous les outils obligatoires sont prêts.' if not missing else 'à installer : ' + ', '.join(missing)))
        if missing and '--installer' in argv:
            print('Si un outil vient d’être installé, fermez cette fenêtre et relancez le script pour actualiser le PATH.')
    return 0 if all(r['ok'] for r in results if r['required']) else 2


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.exit(main())
