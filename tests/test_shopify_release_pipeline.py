"""Ensure Shopify CI deploys the current sources and production domain."""
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / '.github/workflows/deploy-shopify.yml').read_text(encoding='utf-8')
SCRIPT = (ROOT / 'verifier_soumission.py').read_text(encoding='utf-8')


class ShopifyReleaseConfigTests(unittest.TestCase):
    def test_release_uses_actual_repository_not_obsolete_zip(self):
        self.assertIn('test -f verifier_soumission.py', WORKFLOW)
        self.assertIn('working-directory: .', WORKFLOW)
        self.assertNotIn('Diffuseo-Ads-v58-Shopify-corrige.zip', WORKFLOW)
        self.assertNotIn('working-directory: Diffuseo-Ads-v58', WORKFLOW)

    def test_public_domain_matches_render_app(self):
        self.assertIn("APP_URL: ${{ inputs.app_url || 'https://app.diffuseoads.com' }}", WORKFLOW)
        self.assertIn("SHOPIFY_PIXEL_ORIGIN: ${{ vars.SHOPIFY_PIXEL_ORIGIN || 'https://diffuseo-ads.onrender.com' }}", WORKFLOW)

    def test_app_cli_release_requires_credentials(self):
        self.assertIn('secrets.SHOPIFY_SERVICE_ACCOUNT_TOKEN', WORKFLOW)
        self.assertIn('SHOPIFY_API_KEY', WORKFLOW)
        self.assertIn('npm run deploy', WORKFLOW)
        self.assertIn('python -m unittest discover -s tests -q', WORKFLOW)
        self.assertIn('signature-invalide', WORKFLOW)

    def test_shopify_is_embedded_with_session_tokens_and_compliance(self):
        self.assertIn('embedded = true', SCRIPT)
        self.assertIn('use_legacy_install_flow = false', SCRIPT)
        self.assertIn('customers/data_request', SCRIPT)
        self.assertIn('customers/redact', SCRIPT)
        self.assertIn('shop/redact', SCRIPT)
        self.assertIn('app/uninstalled', SCRIPT)

    def test_shopify_release_declares_the_pixel_origin(self):
        import verifier_soumission

        app_origin = 'https://app.diffuseoads.com'
        pixel_origin = 'https://diffuseo-ads.onrender.com'
        with tempfile.TemporaryDirectory() as workdir, \
             patch.dict('os.environ', {'SHOPIFY_PIXEL_ORIGIN': pixel_origin}), \
             patch.multiple(verifier_soumission.cfg, ROOT=Path(workdir), BASE_URL=app_origin,
                            SHOPIFY_API_KEY='fixture', SECURE=True, LOCAL=False):
            verifier_soumission.write_shopify_config()
            config = tomllib.loads((Path(workdir) / 'shopify.app.toml').read_text(encoding='utf-8'))
        self.assertEqual(config['application_url'], app_origin + '/shopify')
        self.assertEqual(config['network_access']['allowed_sources'], [app_origin, pixel_origin])


if __name__ == '__main__':
    unittest.main()
