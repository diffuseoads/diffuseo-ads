"""Publication Meta : appels Marketing API simulés (aucune requête réelle, aucune dépense)."""
import base64
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for key, value in {'APP_URL': 'http://127.0.0.1:8765', 'DATA_DIR': tempfile.mkdtemp(),
                   'SHOPIFY_API_KEY': 'shop-key', 'SHOPIFY_API_SECRET': 'shop-secret',
                   'META_CLIENT_ID': '123456', 'META_APP_SECRET': 'ms', 'META_VERSION': 'v24.0'}.items():
    os.environ.setdefault(key, value)

import connectors  # noqa: E402
import meta_ads  # noqa: E402
import meta_privacy  # noqa: E402
import store  # noqa: E402

SHOP = 'meta-test.myshopify.com'
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64
GRAPH = []


def fields(data):
    return {k: v[0] for k, v in parse_qs(data.decode()).items()} if data else {}


def fake_graph(url, data=None, headers=None, method=None):
    path = urlsplit(url).path
    if path.endswith('/advideos'):
        assert method=='POST' and headers['Content-Type'].startswith('multipart/form-data; boundary=')
        assert b'name="source"; filename="creative.mp4"' in data and b'ftyp' in data
        GRAPH.append((method,path,{},headers))
        return {'id':'987654'}
    if path.endswith('/987654'):
        GRAPH.append((method or 'GET',path,{},headers))
        return {'id':'987654','status':{'video_status':FAIL.get('video_status','ready')}}
    sent = fields(data)
    GRAPH.append((method or 'GET', path, sent, headers or {}))
    assert headers['Authorization'] == 'Bearer meta-token'
    if path.endswith('/me/permissions'):
        return {'data': [{'permission': p, 'status': 'granted'} for p in (meta_ads.REQUIRED_PERMISSIONS - set(FAIL.get('missing', [])))]}
    if path.endswith('/connected_instagram_accounts'):
        if FAIL.get('instagram'):
            error = HTTPError(url, 403, 'Denied', {}, io.BytesIO(b'')); error.body = {'error': {'code': 200}}; raise error
        return {'data': [{'id': '666', 'username': 'ma_boutique'}]}
    if path.endswith('/act_77'):
        return {'id': 'act_77', 'currency': FAIL.get('currency', 'EUR'), 'account_status': 1}
    if path.endswith('/me/accounts'):
        return {'data': [{'id': '555', 'name': 'Ma Page'}]}
    if path.endswith('/adimages'):
        assert base64.b64decode(sent['bytes']) == PNG
        return {'images': {'bytes': {'hash': 'HASH1'}}}
    if path.endswith('/campaigns'):
        return {'id': '1001'}
    if path.endswith('/adsets'):
        if FAIL.get('adset'):
            error = HTTPError(url, 400, 'Bad', {}, io.BytesIO(b''))
            error.body = {'error': {'code': 100, 'error_user_title': 'Ciblage', 'error_user_msg': 'Pays invalide'}}
            raise error
        return {'id': '2002'}
    if path.endswith('/adcreatives'):
        return {'id': '3003'}
    if path.endswith('/ads'):
        return {'id': '4004'}
    if path.endswith('/insights'):
        return {'data': [{'spend': '12.34', 'impressions': '1500', 'reach': '900', 'inline_link_clicks': '45',
                          'ctr': '3.0', 'cpc': '0.27', 'cpm': '8.23', 'clicks': '50', 'account_currency': 'EUR',
                          'actions': [{'action_type': 'omni_purchase', 'value': '2'}],
                          'purchase_roas': [{'action_type': 'omni_purchase', 'value': '3.5'}], 'publisher_platform': 'facebook'}]}
    if method == 'POST':
        return {'success': True}
    return {'effective_status': 'PAUSED', 'status': 'PAUSED', 'daily_budget': FAIL.get('remote_budget', '1500'), 'account_id':'77'}


FAIL = {}


def body(**changes):
    data = {'objective': 'traffic', 'page_id': '555', 'budget_cents': 1500, 'countries': ['FR', 'BE'],
            'placements': ['facebook', 'instagram'], 'instagram_id': '666', 'standard_category_confirmed': True, 'link': 'https://pawzou.fr/products/griffoir?utm_source=facebook',
            'title': 'Griffoir', 'message': 'Le griffoir préféré des chats', 'description': 'Livraison offerte',
            'beneficiary': 'Pawzou SAS', 'payor': 'Pawzou SAS',
            'image_data': 'data:image/png;base64,' + base64.b64encode(PNG).decode()}
    data.update(changes)
    return data


class MetaAdsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store.init()
        cls.original = connectors.request_json
        connectors.request_json = fake_graph

    @classmethod
    def tearDownClass(cls):
        connectors.request_json = cls.original

    def setUp(self):
        GRAPH.clear()
        FAIL.clear()
        store.save_connection(SHOP, 'meta', 'meta-token', None, time.time() + 50 * 86400,
                              [{'id': 'act_77', 'name': 'Boutique', 'currency': 'EUR'}], meta_owner=meta_privacy.owner_digest('555'))

    def test_video_upload_gated_and_ready_campaign(self):
        clip='data:video/mp4;base64,'+base64.b64encode(b'\x00\x00\x00\x18ftypisom'+b'\x00'*32).decode()
        with patch.dict(os.environ,{'META_VIDEO_ENABLED':'0'}),self.assertRaises(meta_ads.MetaError):
            meta_ads.upload_video(SHOP,clip)
        self.assertFalse(any(m=='POST' for m,*_ in GRAPH))
        with patch.dict(os.environ,{'META_VIDEO_ENABLED':'1'}):
            self.assertEqual(meta_ads.upload_video(SHOP,clip),{'video_id':'987654'})
            FAIL['video_status']='processing'
            self.assertEqual(meta_ads.video_status(SHOP,'987654'),'processing')
            with self.assertRaises(meta_ads.MetaError):meta_ads.create_campaign(SHOP,body(video_id='987654'))
            self.assertFalse(any(p.endswith('/campaigns') for _,p,*_ in GRAPH))
            FAIL['video_status']='ready'
            record=meta_ads.create_campaign(SHOP,body(video_id='987654'))
            self.assertEqual(record['status'],'PAUSED');self.assertEqual(record['video_id'],'987654')
            story=next(json.loads(sent['object_story_spec']) for m,p,sent,_ in GRAPH if p.endswith('/adcreatives'))
            self.assertEqual(story['video_data']['video_id'],'987654');self.assertEqual(story['video_data']['image_hash'],'HASH1')
            self.assertNotIn('link_data',story)

    def test_video_wrong_shop_wrong_account_or_file(self):
        with patch.dict(os.environ,{'META_VIDEO_ENABLED':'1'}):
            with self.assertRaises(meta_ads.MetaError):meta_ads.upload_video(SHOP,'not a valid MP4')
            with self.assertRaises(meta_ads.MetaError):meta_ads.video_status(SHOP,'999999')
            with self.assertRaises(meta_ads.MetaError):meta_ads.create_campaign(SHOP,body(video_id='999999'))
            self.assertFalse(any(m=='POST' for m,*_ in GRAPH))

    def test_01_scope_permet_la_creation(self):
        scope = connectors.PROVIDERS['meta']['scope'].split(',')
        for needed in ('ads_read', 'ads_management', 'pages_show_list', 'pages_read_engagement'):
            self.assertIn(needed, scope)

    def test_02_creation_complete_en_pause(self):
        record = meta_ads.create_campaign(SHOP, body())
        self.assertEqual((record['campaign_id'], record['adset_id'], record['ad_id'], record['status']),
                         ('1001', '2002', '4004', 'PAUSED'))
        calls = {path.rsplit('/', 1)[-1]: sent for method, path, sent, _ in GRAPH if method == 'POST'}
        campaign = calls['campaigns']
        self.assertEqual((campaign['objective'], campaign['status'], campaign['daily_budget'], campaign['bid_strategy']),
                         ('OUTCOME_TRAFFIC', 'PAUSED', '1500', 'LOWEST_COST_WITHOUT_CAP'))
        self.assertEqual(json.loads(campaign['special_ad_categories']), [])
        self.assertNotIn('is_adset_budget_sharing_enabled', campaign)
        adset = calls['adsets']
        targeting = json.loads(adset['targeting'])
        self.assertEqual(targeting['targeting_automation'], {'advantage_audience': 0})
        self.assertEqual(targeting['geo_locations']['countries'], ['BE', 'FR'])
        self.assertEqual((adset['optimization_goal'], adset['billing_event'], adset['status']),
                         ('LINK_CLICKS', 'IMPRESSIONS', 'PAUSED'))
        self.assertEqual((adset['dsa_beneficiary'], adset['dsa_payor']), ('Pawzou SAS', 'Pawzou SAS'))
        self.assertNotIn('daily_budget', adset)
        story = json.loads(calls['adcreatives']['object_story_spec'])
        self.assertEqual((story['page_id'], story['link_data']['image_hash']), ('555', 'HASH1'))
        self.assertEqual(story['instagram_user_id'], '666')
        self.assertEqual(calls['ads']['status'], 'PAUSED')
        self.assertEqual(json.loads(calls['ads']['creative']), {'creative_id': '3003'})
        self.assertTrue(all('/act_77/' in path for method, path, _, _ in GRAPH if method == 'POST'))
        self.assertEqual(store.get_campaign(SHOP, 'meta', '1001')['ad_id'], '4004')

    def test_03_activation_puis_pause(self):
        meta_ads.create_campaign(SHOP, body())
        GRAPH.clear()
        with patch.dict(os.environ, {'META_ACTIVATION_ENABLED':'1'}):
            self.assertEqual(meta_ads.set_status(SHOP, '1001', 'ACTIVE', {'confirm_activation':True,'budget_cents':1500,'currency':'EUR'})['status'], 'ACTIVE')
        writes = [(path, sent) for method, path, sent, _ in GRAPH if method == 'POST']
        self.assertEqual([path.rsplit('/', 1)[-1] for path, _ in writes], ['4004', '2002', '1001'])
        self.assertTrue(all(sent == {'status': 'ACTIVE'} for _, sent in writes))
        GRAPH.clear()
        meta_ads.set_status(SHOP, '1001', 'PAUSED')
        self.assertEqual([(p.rsplit('/', 1)[-1], s) for _, p, s, _ in GRAPH], [('1001', {'status': 'PAUSED'})])
        self.assertEqual(store.get_campaign(SHOP, 'meta', '1001')['status'], 'PAUSED')

    def test_04_resultats_reels(self):
        meta_ads.create_campaign(SHOP, body())
        data = meta_ads.insights(SHOP, '1001')
        self.assertEqual((data['spend'], data['impressions'], data['reach'], data['clicks'], data['currency']),
                         (12.34, 1500, 900, 50, 'EUR'))
        self.assertEqual((data['link_clicks'], data['cpm'], data['purchases'], data['roas']), (45, 8.23, 2, 3.5))
        self.assertIn('act=77', data['manager_url'])

    def test_05_echec_supprime_la_campagne(self):
        FAIL['adset'] = True
        with self.assertRaises(meta_ads.MetaError) as caught:
            meta_ads.create_campaign(SHOP, body())
        self.assertIn('Pays invalide', str(caught.exception))
        self.assertIn(('POST', '/v24.0/1001', {'status': 'DELETED'}), [c[:3] for c in GRAPH])

    def test_06_validations(self):
        cases = [body(objective='awareness'), body(objective=[]), body(link='https://[bad'), body(budget_cents=True), body(budget_cents=1500.5), body(page_id='abc'), body(budget_cents=10), body(countries=[]),
                 body(countries=['fr']), body(link='http://pawzou.fr'), body(image_data='data:image/gif;base64,R0lGOD'),
                 body(placements=['tiktok']), body(beneficiary='', payor=''), body(title='  ')]
        for case in cases:
            with self.assertRaises(meta_ads.MetaError):
                meta_ads.validate(case)
        spec = meta_ads.validate(body(countries=['US'], beneficiary=''))  # hors UE : bénéficiaire facultatif
        self.assertFalse(spec['dsa'])
        with self.assertRaises(meta_ads.MetaError):
            meta_ads.validate(body(image_data=base64.b64encode(PNG + b'\x00' * meta_ads.MAX_IMAGE_BYTES).decode()))

    def test_07_campagne_d_une_autre_boutique(self):
        meta_ads.create_campaign(SHOP, body())
        with self.assertRaises(meta_ads.MetaError) as caught:
            meta_ads.set_status('autre.myshopify.com', '1001', 'ACTIVE')
        self.assertEqual(caught.exception.status, 404)

    def test_08_devise_sans_centimes_et_autorisation(self):
        store.save_connection(SHOP, 'meta', 'meta-token', None, time.time() + 50 * 86400,
                              [{'id': 'act_77', 'name': 'Boutique', 'currency': 'JPY'}])
        FAIL['currency'] = 'JPY'
        meta_ads.create_campaign(SHOP, body(budget_cents=150000))
        campaign = [s for m, p, s, _ in GRAPH if p.endswith('/campaigns')][0]
        self.assertEqual(campaign['daily_budget'], '1500')
        error = HTTPError('u', 403, 'x', {}, None)
        error.body = {'error': {'code': 200}}
        self.assertIn('ads_management', str(meta_ads.explain(error)))

    def test_09_pages_et_effacement(self):
        self.assertEqual(meta_ads.list_pages('meta-token'), [{'id': '555', 'name': 'Ma Page'}])
        meta_ads.create_campaign(SHOP, body())
        store.delete_shop(SHOP)
        self.assertIsNone(store.get_campaign(SHOP, 'meta', '1001'))
        self.assertEqual(store.list_campaigns(SHOP), [])

    def test_10_discovery(self):
        data = meta_ads.discovery(SHOP)
        self.assertEqual(data['instagram_accounts'], [{'id':'666','name':'ma_boutique'}])
        self.assertEqual(data['missing_permissions'], [])
        self.assertEqual(data['currency'], 'EUR')
        FAIL['instagram'] = True
        data = meta_ads.discovery(SHOP)
        self.assertEqual(data['pages'][0]['id'], '555')
        self.assertTrue(data['instagram_error'])
        self.assertEqual(data['instagram_accounts'], [])

    def test_11_unauthorized_identity_and_missing_scope_no_writes(self):
        for change in ({'page_id':'999'}, {'instagram_id':'999'}, {'instagram_id':''}, {'placements':[]}, {'standard_category_confirmed':False}):
            with self.subTest(change=change), self.assertRaises(meta_ads.MetaError):
                meta_ads.create_campaign(SHOP, body(**change))
        FAIL['missing']=['ads_management']
        with self.assertRaises(meta_ads.MetaError):
            meta_ads.create_campaign(SHOP, body())
        self.assertFalse(any(m=='POST' for m, *_ in GRAPH))

    def test_12_facebook_independent_of_instagram(self):
        FAIL['instagram'] = True
        record = meta_ads.create_campaign(SHOP, body(placements=['facebook'],instagram_id=''))
        self.assertEqual(record['placements'], ['facebook'])
        story = next(json.loads(sent['object_story_spec']) for m,p,sent,_ in GRAPH if p.endswith('/adcreatives'))
        self.assertNotIn('instagram_user_id',story)

    def test_13_activation_not_allowed_unconfirmed_or_changed_budget(self):
        meta_ads.create_campaign(SHOP,body())
        GRAPH.clear()
        confirmation = {'confirm_activation':True,'budget_cents':1500,'currency':'EUR'}
        with patch.dict(os.environ, {'META_ACTIVATION_ENABLED':'0'}), self.assertRaises(meta_ads.MetaError):
            meta_ads.set_status(SHOP,'1001','ACTIVE',confirmation)
        with patch.dict(os.environ, {'META_ACTIVATION_ENABLED':'1'}):
            for invalid in [None,{}, {'confirm_activation':True,'budget_cents':999,'currency':'EUR'}]:
                with self.assertRaises(meta_ads.MetaError):
                    meta_ads.set_status(SHOP,'1001','ACTIVE',invalid)
            FAIL['remote_budget']='2000'
            with self.assertRaises(meta_ads.MetaError):
                meta_ads.set_status(SHOP,'1001','ACTIVE',confirmation)
        self.assertFalse(any(m=='POST' for m,*_ in GRAPH))

    def test_14_schedule_stays_paused(self):
        start = meta_ads.datetime.fromtimestamp(time.time()+3600, meta_ads.timezone.utc).isoformat()
        record = meta_ads.create_campaign(SHOP,body(start_time=start))
        self.assertEqual(record['start_time'],start)
        adset = next(s for m,p,s,_ in GRAPH if p.endswith('/adsets'))
        self.assertEqual(adset['start_time'],start)
        self.assertEqual(adset['status'],'PAUSED')
        with self.assertRaises(meta_ads.MetaError):
            meta_ads.validate(body(start_time='2020-01-01T00:00:00Z'))

    def test_15_platform_and_period_insights(self):
        meta_ads.create_campaign(SHOP,body())
        self.assertTrue(meta_ads.insights(SHOP,'1001','last_7d','facebook')['has_data'])
        empty = meta_ads.insights(SHOP,'1001','last_7d','instagram')
        self.assertFalse(empty['has_data'])
        self.assertIsNone(empty['purchases'])
        self.assertIsNone(empty['roas'])
        with self.assertRaises(meta_ads.MetaError):
            meta_ads.insights(SHOP,'1001','arbitrary','facebook')

    def test_16_switch_account_does_not_change_old_campaign(self):
        meta_ads.create_campaign(SHOP,body())
        store.save_connection(SHOP,'meta','meta-token',None,time.time()+50*86400,[{'id':'act_88','currency':'EUR'}])
        GRAPH.clear()
        with self.assertRaises(meta_ads.MetaError):
            meta_ads.set_status(SHOP,'1001','PAUSED')
        self.assertFalse(GRAPH)

    def test_17_sandbox_activation_never_allowed(self):
        record = meta_ads.create_campaign(SHOP, body())
        store.save_campaign(SHOP,{**record,'sandbox':True})
        GRAPH.clear()
        with patch.dict(os.environ, {'META_ACTIVATION_ENABLED':'1'}), self.assertRaises(meta_ads.MetaError):
            meta_ads.set_status(SHOP,'1001','ACTIVE',{'confirm_activation':True,'budget_cents':1500,'currency':'EUR'})
        self.assertFalse(GRAPH)


if __name__ == '__main__':
    unittest.main()
