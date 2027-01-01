import unittest
from pathlib import Path
from html.parser import HTMLParser
import suite_discovery as feature

INDEX = Path(__file__).resolve().parents[1] / 'index.html'


class SuiteDiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = INDEX.read_text(encoding='utf-8')
        cls.rendered = feature.render(cls.page, approved=True)

    def test_disabled_default_exact_original(self):
        for state in (False, None, 1, '1'):
            self.assertEqual(feature.render(self.page, approved=state), self.page)
        self.assertEqual(feature.render(self.page), self.page)

    def test_enabled_adds_single_menu_and_panel(self):
        self.assertEqual(self.rendered.count('data-nav="suiteDiscovery" href="#suiteDiscovery"'), 1)
        self.assertEqual(self.rendered.count('id="suiteDiscovery"'), 1)
        self.assertIn("suiteDiscovery:'suiteDiscovery'", self.rendered)

    def test_all_15_tools(self):
        self.assertEqual(len(feature.TOOLS), 15)
        self.assertEqual(len(set(feature.TOOLS)), 15)
        for tool in feature.TOOLS:
            self.assertIn('<li>' + tool + '</li>', feature.PANEL)

    def test_no_checkout_or_data_transfer(self):
        self.assertEqual(feature.PANEL.count('href='), 1)
        self.assertIn(feature.SUITE_URL, feature.PANEL)
        self.assertIn('rel="noopener noreferrer"', feature.PANEL)
        self.assertIn('referrerpolicy="no-referrer"', feature.PANEL)
        for value in ('<script', '<form', '<iframe', 'fetch(', 'checkout', '/tarifs', 'mollie', 'stripe', 'paypal', 'shop='):
            self.assertNotIn(value, feature.PANEL.lower())

    def test_lock_state_keeps_existing_gate(self):
        self.assertIn('body.locked .premiumNavLink[data-nav="suiteDiscovery"]{display:none!important}', feature.STYLE)
        self.assertIn('body.locked main section:not(#billing)', self.rendered)

    def test_fail_closed_if_template_changes(self):
        for anchor in (feature.NAV_ANCHOR, feature.PANEL_ANCHOR, feature.STYLE_ANCHOR,
                       feature.MAP_ANCHOR, feature.I18N_ANCHOR):
            broken = self.page.replace(anchor, 'REMOVED_ANCHOR', 1)
            self.assertEqual(feature.render(broken, approved=True), broken)
            duplicate = self.page + anchor
            self.assertEqual(feature.render(duplicate, approved=True), duplicate)

    def test_translation_coverage(self):
        for phrase, mapping in feature.COPY.items():
            self.assertEqual(set(mapping), {'en', 'it', 'de', 'pt', 'ru', 'zh', 'zht'})
            self.assertIn(phrase, feature.PANEL)

    def test_existing_page_unchanged_when_removing_insertions(self):
        import json
        recovered = self.rendered.replace(feature.NAV, '', 1).replace(feature.PANEL, '', 1)
        recovered = recovered.replace(feature.STYLE, '', 1)
        recovered = recovered.replace("billing:'billing',suiteDiscovery:'suiteDiscovery',product:'campaign'", feature.MAP_ANCHOR, 1)
        recovered = recovered.replace('Object.assign(translations,' + json.dumps(feature.COPY, ensure_ascii=False) + ');\n', '', 1)
        self.assertEqual(recovered, self.page)

if __name__ == '__main__':
    unittest.main()
