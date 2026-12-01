"""Audit non destructif : interface, mobile, liens, auth production et messages."""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'index.html').read_text(encoding='utf-8')


class ProfessionalUIReviewTests(unittest.TestCase):
    def test_brand_channels_retain_links_and_no_connect_buttons(self):
        nav = re.search(r'<nav class="adLinks adChannelLinks".*?</nav>', HTML, re.S)
        self.assertIsNotNone(nav)
        expected = {
            'facebook':'adsmanager.facebook.com',
            'instagram':'adsmanager.facebook.com',
            'google_search':'ads.google.com',
            'youtube':'ads.google.com',
            'tiktok':'ads.tiktok.com',
            'microsoft_ads':'about.ads.microsoft.com',
            'pinterest_ads':'ads.pinterest.com',
        }
        for channel, domain in expected.items():
            with self.subTest(channel=channel):
                self.assertRegex(nav.group(0), r'data-channel="'+channel+r'".*?href="https://'+re.escape(domain))
        self.assertIn('https://ads.telegram.org/', nav.group(0))
        self.assertNotIn('data-ad-channel-connect', HTML)
        self.assertNotIn('id="channelConnections"', HTML)

    def test_accessible_colors_override_previous_link_rule(self):
        pos_previous = HTML.index('#connections .adLinks a')
        pos_new = HTML.index('#connections nav.adLinks.adChannelLinks .adChannelEntry a')
        self.assertGreater(pos_new, pos_previous)
        self.assertIn('color:#fff;background:var(--channel-color)',HTML[pos_new:pos_new+200])
        self.assertIn('background:#168acd',HTML[pos_new:])
        self.assertIn('a:focus-visible',HTML)
        self.assertIn('prefers-reduced-motion:reduce',HTML)

    def test_responsive_layout_and_spacings(self):
        self.assertIn('@media(max-width:480px)',HTML)
        self.assertIn('@media(max-width:790px)',HTML)
        self.assertIn('.grid{grid-template-columns:1fr;',HTML)
        self.assertIn('scroll-padding-top:96px',HTML)

    def test_no_misleading_connection_in_one_click_copy(self):
        # Les anciennes chaînes peuvent rester dans le dictionnaire i18n pour compatibilité,
        # mais ne doivent plus être rendues par l'interface ni utilisées comme message.
        visible_markup = HTML[HTML.index('<body'):HTML.index('<script',HTML.index('<body'))]
        self.assertNotIn('Connectez vos comptes publicitaires en un clic.',visible_markup)
        self.assertNotIn('Cliquez sur le bouton « Connecter » du canal souhaité',HTML[:HTML.index('const translations = ')])
        self.assertIn('Ouvrir un site externe ne signifie pas que son compte est connecté',visible_markup)

    def test_new_strings_are_in_translations(self):
        start = HTML.index('const translations = ') + len('const translations = ')
        entries, _ = json.JSONDecoder().raw_decode(HTML[start:])
        for label in (
            'Vos plateformes publicitaires au même endroit.',
            'Accédez directement aux espaces officiels des régies ci-dessous. La synchronisation automatique nécessite des autorisations et une configuration active.',
        ):
            self.assertTrue(all(k in entries[label] for k in ('en','it','de','pt','ru')))

    def test_production_cannot_enable_legacy_anonymous_mode(self):
        env = os.environ.copy()
        env.update(APP_URL='https://app.diffuseoads.com', ALLOW_STANDALONE='1')
        run = subprocess.run(
            [sys.executable,'-c','import app_config as c; print(c.STANDALONE)'],
            cwd=ROOT,env=env,capture_output=True,text=True,timeout=10,
        )
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertEqual(run.stdout.strip(),'False')

    def test_local_demo_still_works(self):
        env = os.environ.copy()
        env.update(APP_URL='http://127.0.0.1:8765')
        env.pop('ALLOW_STANDALONE',None)
        run = subprocess.run(
            [sys.executable,'-c','import app_config as c; print(c.STANDALONE)'],
            cwd=ROOT,env=env,capture_output=True,text=True,timeout=10,
        )
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertEqual(run.stdout.strip(),'True')


if __name__ == '__main__':
    unittest.main()
