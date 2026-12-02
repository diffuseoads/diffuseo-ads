"""Vérifie que la création IA prépare un vrai brouillon et ne lance aucune dépense."""
import json
import re
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / 'index.html').read_text(encoding='utf-8')


class AIAutomaticDraftUITests(unittest.TestCase):
    def test_premium_navigation_accessibility_translated(self):
        start = PAGE.index('const translations = ') + len('const translations = ')
        entries, _ = json.JSONDecoder().raw_decode(PAGE[start:])
        for label in ('Navigation principale','Diffuséo Ads, tableau de bord',
                      'Sections de l’application','Accès rapides aux outils'):
            self.assertIn(label, entries)
            for lang in ('en','it','de','pt','ru'):
                with self.subTest(label=label,lang=lang):
                    self.assertTrue(entries[label][lang])

    def test_ai_prepares_multi_channel_editable_draft(self):
        for marker in ('function ensureAiCampaignProduct()', 'function applyAiCampaignPlan(data, plannedProduct)',
                       'draft.variants.get(channel)', 'targetedCountries.clear()',
                       "byId('channels').dispatchEvent(new Event('change'",
                       "byId('customSplit').dispatchEvent(new Event('change'",
                       "byId('variant').value='all'", 'update();showVariant();',
                       'Appliquer le plan au brouillon'):
            with self.subTest(marker=marker):
                self.assertIn(marker,PAGE)

    def test_ai_never_launches_or_charges_campaign(self):
        section = PAGE.split('function applyAiCampaignPlan(data, plannedProduct)',1)[1].split('async function ensureAiCampaignProduct',1)[0]
        self.assertNotIn("byId('launch').click()",section)
        self.assertNotIn("byId('metaCreate').click()",section)
        self.assertNotIn("fetch('/api/billing",section)
        self.assertIn("draft.status==='launched'",section)
        self.assertIn('Aucun changement appliqué',section)

    def test_ai_plan_is_bound_to_the_imported_destination(self):
        section = PAGE.split('function applyAiCampaignPlan(', 1)[1]
        self.assertLess(section.index('plannedProduct!==currentProduct()'),
                        section.index('input.checked=wanted.includes(input.value)'))
        self.assertLess(section.index('targetedCountries.clear()'),
                        section.index("name.split(' + ').every(channelEligibility)"))
        self.assertIn('draft.product?.input===productInput()', PAGE)

    def test_shopify_legacy_ids_remain_and_no_video_embedded(self):
        ids = re.findall(r'\bid="([^"]+)"',PAGE)
        self.assertEqual(len(ids),len(set(ids)))
        for key in ('shopifyPicker','shopifyProduct','billingStatus','billingPlans',
                    'audienceKpis','audienceInstall','connectAll','permDialog',
                    'aiAutopilot','aiOutput','preview','channels','budget'):
            self.assertIn(key,ids)
        self.assertIn('<!-- SHOPIFY_APP_BRIDGE -->',PAGE)
        self.assertNotIn('Diffuseo_Ads_Demonstration_Universelle_Sans_Langue.mp4',PAGE)


if __name__ == '__main__':
    unittest.main()
