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

    def test_all_seven_channels_have_buttons(self):
        for label in ('Facebook', 'Instagram', 'Google Search', 'YouTube',
                      'TikTok', 'Microsoft Ads', 'Pinterest Ads'):
            self.assertIn("label:'"+label+"'", self.page)
        self.assertIn("button.onclick=()=>askPermissions([channel.provider],channel.id)", self.page)

    def test_buttons_not_disabled_by_missing_provider_status(self):
        self.assertIn('button.disabled=!!connectionState.popup;', self.page)
        self.assertNotIn('button.disabled=!!connectionState.popup||!info?.configured', self.page)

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
