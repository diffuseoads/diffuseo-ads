"""Correspondance exacte des sept canaux et des cinq fournisseurs OAuth."""
import io
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

import connectors


class Handler:
    def __init__(self, provider, payload):
        encoded=json.dumps(payload).encode('utf-8')
        self.path=f'/api/connect/{provider}/start'
        self.headers={'Content-Length': str(len(encoded)), 'Origin':'https://app.diffuseoads.com'}
        self.rfile=io.BytesIO(encoded)
        self.response=None
    def error_json(self, status, message):
        self.response=(status, {'error': message})
    def reply(self, status, body, mime, headers=None):
        self.response=(status, json.loads(body))


class OAuthChannelTests(unittest.TestCase):
    def test_exact_provider_mapping(self):
        expected={
            'facebook':'meta','instagram':'meta',
            'google_search':'google','youtube':'google',
            'tiktok':'tiktok','microsoft_ads':'microsoft',
            'pinterest_ads':'pinterest',
        }
        self.assertEqual(connectors.CHANNEL_PROVIDERS, expected)

    def test_each_channel_starts_its_expected_oauth_provider(self):
        for channel,provider in connectors.CHANNEL_PROVIDERS.items():
            with self.subTest(channel=channel):
                handler=Handler(provider, {'channel':channel})
                with patch.object(connectors, 'authenticate_connections', return_value=('shop.myshopify.com','valid')), \
                     patch.object(connectors.cfg, 'origin_ok', return_value=True), \
                     patch.object(connectors, 'configured', return_value=True), \
                     patch.object(connectors.store, 'active_providers', return_value=[]), \
                     patch.object(connectors.store, 'add_pending'), \
                     patch.object(connectors, 'authorization_url', return_value='https://official.example/oauth'), \
                     patch('billing.limits', return_value={'providers':5}):
                    self.assertTrue(connectors.route(handler,'POST'))
                self.assertEqual(handler.response[0],200)
                self.assertEqual(handler.response[1]['channel'],channel)
                self.assertEqual(handler.response[1]['provider'],provider)

    def test_rejects_mismatched_channel(self):
        handler=Handler('google',{'channel':'instagram'})
        with patch.object(connectors, 'authenticate_connections', return_value=('shop.myshopify.com','valid')), \
             patch.object(connectors.cfg, 'origin_ok', return_value=True):
            self.assertTrue(connectors.route(handler,'POST'))
        self.assertEqual(handler.response[0],400)

    def test_unknown_channel_rejected(self):
        handler=Handler('meta',{'channel':'other'})
        with patch.object(connectors, 'authenticate_connections', return_value=('shop.myshopify.com','valid')), \
             patch.object(connectors.cfg, 'origin_ok', return_value=True):
            self.assertTrue(connectors.route(handler,'POST'))
        self.assertEqual(handler.response[0],400)

    def test_legacy_provider_start_without_channel_remains_supported(self):
        handler=Handler('meta',{})
        with patch.object(connectors, 'authenticate_connections', return_value=('shop.myshopify.com','valid')), \
             patch.object(connectors.cfg, 'origin_ok', return_value=True), \
             patch.object(connectors, 'configured', return_value=True), \
             patch.object(connectors.store, 'active_providers', return_value=[]), \
             patch.object(connectors.store, 'add_pending'), \
             patch.object(connectors, 'authorization_url', return_value='https://official.example/oauth'), \
             patch('billing.limits', return_value={'providers':5}):
            self.assertTrue(connectors.route(handler,'POST'))
        self.assertEqual(handler.response[0],200)
        self.assertIsNone(handler.response[1]['channel'])

    def test_interface_uses_channel_id_not_display_text(self):
        html=Path('index.html').read_text(encoding='utf-8')
        for channel,provider in connectors.CHANNEL_PROVIDERS.items():
            self.assertRegex(html, re.escape("id:'"+channel+"'")+r",label:'.*?',provider:'"+provider+"'")
        self.assertNotIn('id="channelConnections"',html)
        self.assertIn('connect.onclick=()=>askPermissions([info.id])',html)
        for channel in connectors.CHANNEL_PROVIDERS:
            self.assertIn('data-ad-channel-connect="'+channel+'"',html)
        self.assertIn('askPermissions([channel.provider],channel.id)',html)
        self.assertIn("body:JSON.stringify(channel?{channel:channel.id}:{})",html)

    def test_unconfigured_portal_does_not_claim_oauth_connected(self):
        html=Path('index.html').read_text(encoding='utf-8')
        self.assertIn('La connexion API à DiffuseoAds reste indisponible',html)
        self.assertIn("if(response.status===409)",html)


if __name__ == '__main__':
    unittest.main()
