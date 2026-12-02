"""Régression de la refonte premium, sans changer l'API Shopify ni les fonctionnalités."""
import re
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")


class PremiumWorkspaceTests(unittest.TestCase):
    def test_sidebar_has_live_targets(self):
        for target in ("workspace", "campaignReport", "connections", "aiAssistant",
                       "audience", "preview", "billing", "targeting", "product"):
            with self.subTest(target=target):
                self.assertIn('href="#' + target + '"', PAGE)
                self.assertRegex(PAGE, r'id="' + target + r'"')
        self.assertEqual(PAGE.count('id="overview"'), 1)  # aperçu existant conservé
        self.assertIn('aria-label="Navigation principale"', PAGE)
        self.assertIn("aria-current", PAGE)

    def test_embedded_shopify_bootstrap_and_billing_preserved(self):
        self.assertIn('<!-- SHOPIFY_APP_BRIDGE -->', PAGE)
        self.assertIn('<body>', PAGE)
        self.assertIn("document.body.dataset.shopifyEmbedded==='true'", PAGE)
        self.assertIn('window.shopify.idToken()', PAGE)
        for element in ('shopifyPicker','shopifyProduct','billingStatus','billingPlans',
                        'audienceKpis','audienceInstall','connectAll','permDialog',
                        'aiChat','standaloneAuthPanel'):
            with self.subTest(element=element):
                self.assertIn('id="' + element + '"', PAGE)

    def test_real_metrics_only(self):
        overview = PAGE.split('<section class="premiumOverview"', 1)[1].split('</section>', 1)[0]
        self.assertNotRegex(overview, r'\\b(?:ROAS|58\\s?420|2\\s?384|312\\s?480)\\b')
        self.assertIn('Mesures réelles de la boutique', overview)
        self.assertNotIn('Plan actuel', overview)
        self.assertNotIn('Automatisations actives', overview)

    def test_responsive_accessible_no_remote_dependencies(self):
        self.assertIn('@media(max-width:790px)', PAGE)
        self.assertIn('@media(max-width:560px)', PAGE)
        self.assertIn('prefers-reduced-motion:reduce', PAGE)
        self.assertIn('scroll-behavior:auto', PAGE)
        self.assertIn('id="premiumDesign"', PAGE)
        self.assertIn('id="premiumNavigationScript"', PAGE)
        premium_css = PAGE.split('<style id="premiumDesign">', 1)[1].split('</style>', 1)[0]
        self.assertNotIn('@import', premium_css)
        self.assertNotIn('url(http', premium_css)
        self.assertIn('grid-template-columns:244px minmax(0,1fr)', premium_css)

    def test_no_external_connection_misrepresentation(self):
        self.assertIn('Ouvrir un site externe ne signifie pas que son compte est connecté', PAGE)
        self.assertIn('id="connectAll" class="bigCta" disabled', PAGE)
        self.assertNotIn('data-ad-channel-connect', PAGE)


if __name__ == "__main__":
    unittest.main()
