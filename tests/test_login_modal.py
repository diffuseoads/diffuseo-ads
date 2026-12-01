"""Régressions UI : aucun formulaire permanent, authentification au clic."""
import unittest
from pathlib import Path


class TestOnDemandLogin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = Path('index.html').read_text(encoding='utf-8')

    def test_login_panel_hidden_by_default(self):
        self.assertIn('id="standaloneAuthPanel" hidden', self.page)
        self.assertIn("panel.hidden=false;panel.style.display='flex'", self.page)
        self.assertIn("panel.hidden=true;panel.style.display='none'", self.page)

    def test_redundant_buttons_removed_but_provider_cards_remain(self):
        self.assertNotIn('id="channelConnections"', self.page)
        self.assertNotIn('renderChannelButtons', self.page)
        self.assertIn('id="otherConnections"', self.page)
        self.assertNotIn('data-ad-channel-connect', self.page)
        self.assertNotIn('connect.onclick=()=>askPermissions([info.id])', self.page)
        self.assertNotIn('updateEmbeddedConnectButtons', self.page)
        self.assertIn('href="https://adsmanager.facebook.com/adsmanager/manage"', self.page)
        self.assertIn('id="connectAll"', self.page)
        self.assertIn("const AD_CHANNELS=Object.freeze([", self.page)

    def test_authentication_required_before_oauth_for_direct_use(self):
        self.assertIn('standaloneAuthState.authenticated', self.page)
        self.assertIn('openStandaloneAuth(ids)', self.page)
        self.assertIn("fetch('/api/standalone/login'", self.page)

    def test_login_and_oauth_same_click_popup(self):
        self.assertIn("const authPopup=ids.length?window.open('about:blank'", self.page)
        self.assertIn('startConnections(available,authPopup)', self.page)

    def test_shopify_is_preserved(self):
        self.assertIn("document.body.dataset.shopifyEmbedded==='true'", self.page)
        self.assertIn("window.shopify.idToken()", self.page)

    def test_telegram_external_link_is_preserved(self):
        self.assertIn('https://ads.telegram.org/', self.page)

    def test_no_anonymous_authorization_fallback(self):
        self.assertNotIn('ALLOW_STANDALONE=1', self.page)
        self.assertIn('La connexion API à DiffuseoAds reste indisponible', self.page)


if __name__ == '__main__':
    unittest.main()
