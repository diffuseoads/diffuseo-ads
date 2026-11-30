"""Tests de l'outil d'installation, des traductions de l'interface et des langues de l'extension de thème."""
import io
import json
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import outils  # noqa: E402

LANGS = ('en', 'it', 'de', 'pt', 'ru')


def interface_translations():
    html = (ROOT / 'index.html').read_text(encoding='utf-8')
    start = html.index('const translations = ') + len('const translations = ')
    data, _ = json.JSONDecoder().raw_decode(html[start:])
    return html, data


class OutilsTest(unittest.TestCase):
    def test_version_tuple(self):
        self.assertEqual(outils.version_tuple('v22.12.0'), (22, 12, 0))
        self.assertEqual(outils.version_tuple('git version 2.53.0.windows.1'), (2, 53, 0))
        self.assertEqual(outils.version_tuple('flyctl v0.3.200 linux/amd64'), (0, 3, 200))
        self.assertIsNone(outils.version_tuple('aucune version'))

    def test_python_and_modules_detected(self):
        results = {r['id']: r for r in outils.check_all()}
        self.assertTrue(results['python']['ok'])
        self.assertTrue(results['modules']['ok'], results['modules']['detail'])
        for key in ('python', 'modules', 'node', 'npm', 'git', 'shopify'):
            self.assertTrue(results[key]['required'])
        for key in ('espeak', 'docker'):
            self.assertFalse(results[key]['required'])
        self.assertFalse(results['fly']['required'])
        self.assertTrue({r['id']: r for r in outils.check_all(need_fly=True)}['fly']['required'])

    def test_node_too_old_is_refused(self):
        tool = next(t for t in outils.TOOLS if t['id'] == 'node')
        with mock.patch.object(outils, 'run', return_value='v20.20.2'):
            result = outils.check(tool)
        self.assertFalse(result['ok'])
        self.assertIn('22.12', result['detail'])
        with mock.patch.object(outils, 'run', return_value='v22.12.0'):
            self.assertTrue(outils.check(tool)['ok'])

    def test_missing_tool(self):
        tool = next(t for t in outils.TOOLS if t['id'] == 'git')
        with mock.patch.object(outils, 'run', return_value=None):
            result = outils.check(tool)
        self.assertFalse(result['ok'])
        self.assertEqual(result['detail'], 'absent')

    def test_windows_install_commands(self):
        spec = {t['id']: t for t in outils.TOOLS}
        with mock.patch.object(outils, 'WINDOWS', True), mock.patch.object(outils, 'SYSTEM', 'Windows'), \
                mock.patch.object(outils, 'which', side_effect=lambda name: 'C:/bin/' + name):
            self.assertEqual(outils.install_command(spec['node'])[:4], ['winget', 'install', '--id', 'OpenJS.NodeJS.LTS'])
            self.assertIn('Git.Git', outils.install_command(spec['git']))
            self.assertIn('eSpeak-NG.eSpeak-NG', outils.install_command(spec['espeak']))
            self.assertIn('iwr https://fly.io/install.ps1 -useb | iex', outils.install_command(spec['fly']))
            self.assertEqual(outils.install_command(spec['shopify']), ['C:/bin/npm', 'install'])
            self.assertIsNone(outils.install_command(spec['docker']))
        self.assertEqual(outils.install_command(spec['modules'])[1:4], ['-m', 'pip', 'install'])

    def test_exit_code_follows_required_tools(self):
        ok = [{'id': 'x', 'label': 'X', 'required': True, 'ok': True, 'version': None, 'detail': '', 'why': '', 'url': ''},
              {'id': 'y', 'label': 'Y', 'required': False, 'ok': False, 'version': None, 'detail': '', 'why': '', 'url': ''}]
        with mock.patch.object(outils, 'check_all', return_value=ok), redirect_stdout(io.StringIO()):
            self.assertEqual(outils.main([]), 0)
        ko = ok + [{'id': 'z', 'label': 'Z', 'required': True, 'ok': False, 'version': None, 'detail': '', 'why': '', 'url': ''}]
        with mock.patch.object(outils, 'check_all', return_value=ko), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(outils.main([]), 2)
        self.assertIn('à installer : Z', out.getvalue())


class TraductionsTest(unittest.TestCase):
    def test_every_entry_has_all_languages(self):
        _, data = interface_translations()
        for key, values in data.items():
            for lang in LANGS:
                self.assertTrue(values.get(lang), f'{lang} manquant pour « {key} »')

    def test_static_interface_texts_are_translated(self):
        html, data = interface_translations()
        body = html[html.index('<body'):html.index('<script', html.index('<body'))]
        for text in ('Actualiser le catalogue', 'Utiliser ce produit', 'Produit du catalogue Shopify', 'Pays ciblés',
                     'Sites officiels des régies', 'https://votre-boutique.fr', 'https://t.me/votre_canal'):
            self.assertIn(text, data)
        for value in re.findall(r'aria-label="([^"]+)"', body):
            if value != 'Langue / Language':
                self.assertIn(value, data, f'aria-label non traduit : {value}')

    def test_attributes_are_translated(self):
        html, _ = interface_translations()
        self.assertIn("translatedAttributes=['aria-label','placeholder','title','alt']", html)
        self.assertIn("localized('https://votre-boutique.fr')", html)


class ThemeLocalesTest(unittest.TestCase):
    def keys(self, value, prefix=''):
        if isinstance(value, dict):
            return {k for name, child in value.items() for k in self.keys(child, f'{prefix}{name}.')}
        return {prefix.rstrip('.')}

    def test_locales_complete(self):
        folder = ROOT / 'extensions' / 'diffuseo-theme' / 'locales'
        for suffix in ('.json', '.schema.json'):
            files = sorted(p for p in folder.glob('*' + suffix) if suffix == '.schema.json' or not p.name.endswith('.schema.json'))
            reference = self.keys(json.loads((folder / f'en.default{suffix}').read_text(encoding='utf-8')))
            self.assertGreaterEqual(len(files), 7)
            for path in files:
                self.assertEqual(self.keys(json.loads(path.read_text(encoding='utf-8'))), reference, path.name)

    def test_schema_uses_translation_keys(self):
        folder = ROOT / 'extensions' / 'diffuseo-theme' / 'blocks'
        schema_keys = self.keys(json.loads((ROOT / 'extensions/diffuseo-theme/locales/en.default.schema.json').read_text(encoding='utf-8')))
        for block in folder.glob('*.liquid'):
            text = block.read_text(encoding='utf-8')
            schema = json.loads(text.split('{% schema %}')[1].split('{% endschema %}')[0])
            labels = [schema['name']] + [s['label'] for s in schema['settings']]
            for label in labels:
                self.assertTrue(label.startswith('t:'), f'{block.name} : « {label} » non traduit')
                self.assertIn(label[2:], schema_keys)


if __name__ == '__main__':
    unittest.main()
