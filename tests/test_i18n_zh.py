import json, re, unittest, pathlib
import connectors
ROOT = pathlib.Path(__file__).resolve().parent.parent
PH = re.compile(r'\{[a-zA-Z_]+\}')

class ChineseTest(unittest.TestCase):
    def test_zh_file_placeholders(self):
        zh = json.loads((ROOT/'i18n'/'zh-Hans.json').read_text(encoding='utf8'))
        self.assertGreater(len(zh), 500)
        for k, v in zh.items():
            self.assertEqual(sorted(PH.findall(k)), sorted(PH.findall(v)), k)
            self.assertTrue(v.strip(), k)

    def test_extra_keys_all_languages(self):
        extra = json.loads((ROOT/'i18n'/'extra.json').read_text(encoding='utf8'))
        for k, langs in extra.items():
            self.assertEqual(sorted(langs), ['de', 'en', 'it', 'pt', 'ru', 'zh'], k)

    def test_permissions_defined(self):
        for p in ('meta', 'google', 'microsoft', 'tiktok', 'pinterest'):
            self.assertTrue(connectors.PERMISSIONS.get(p), p)

    def test_zh_html_lang(self):
        html = (ROOT/'index.html').read_text(encoding='utf8')
        self.assertIn('简体中文', html)
        self.assertIn('zh-Hans', html)


class TraditionalChineseTest(unittest.TestCase):
    def test_zht_dictionary_and_option(self):
        zht = json.loads((ROOT/'i18n'/'zh-Hant.json').read_text(encoding='utf8'))
        zh = json.loads((ROOT/'i18n'/'zh-Hans.json').read_text(encoding='utf8'))
        self.assertTrue(set(zh) <= set(zht))
        for k, v in zht.items():
            self.assertEqual(sorted(PH.findall(k)), sorted(PH.findall(v)), k)
        html = (ROOT/'index.html').read_text(encoding='utf8')
        self.assertIn('<option value="zht">繁體中文</option>', html)

    def test_zht_legal(self):
        import legal
        self.assertIn('zht', legal.TEXT)
        self.assertEqual(legal.TEXT['zht']['privacy_title'], '隱私權政策')


class AboutPageTest(unittest.TestCase):
    def test_about_all_languages(self):
        import legal
        for lang in ('fr', 'en', 'zh', 'zht'):
            page = legal.render('about', lang)
            self.assertIn('/privacy?lang=' + lang, page)
            self.assertIn('Le Havre', page)
            self.assertNotIn('{', page.split('</style>')[1])
        for lang in legal.TEXT:
            self.assertNotIn('essai', legal.render('privacy', lang).lower() if lang == 'fr' else '')
