"""Les couleurs des régies ne doivent ni supprimer les liens ni recréer Connecter."""
import re
import unittest
from pathlib import Path


class ChannelColorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page=Path('index.html').read_text(encoding='utf-8')
        cls.nav=re.search(r'<nav class="adLinks adChannelLinks".*?</nav>',cls.page,re.S).group(0)

    def test_all_official_channel_links_preserved(self):
        for channel in ('facebook','instagram','google_search','youtube','tiktok','microsoft_ads','pinterest_ads'):
            self.assertIn('data-channel="'+channel+'"',self.nav)
            self.assertIn('[data-channel="'+channel+'"]',self.page)
        self.assertIn('https://ads.telegram.org/',self.nav)

    def test_color_styles_are_scoped_to_existing_navigation(self):
        for channel,color in {
            'facebook':'#1877f2','instagram':'linear-gradient(',
            'google_search':'#1967d2','youtube':'#d60000',
            'tiktok':'#111827','microsoft_ads':'#0067b8',
            'pinterest_ads':'#bd081c',
        }.items():
            pattern=r'\.adLinks\.adChannelLinks \[data-channel="'+channel+r'"\]\{--channel-color:'
            self.assertRegex(self.page,pattern)
            self.assertIn(color,self.page)
        self.assertIn('background:#168acd',self.page)
        self.assertIn('a:focus-visible',self.page)
        self.assertIn('min-height:44px',self.page)

    def test_no_connect_buttons_reintroduced(self):
        self.assertNotIn('data-ad-channel-connect',self.nav)
        self.assertNotIn('>Connecter</button>',self.nav)
        self.assertNotIn('id="channelConnections"',self.page)
        self.assertIn('id="connectAll"',self.page)


if __name__ == '__main__':
    unittest.main()
