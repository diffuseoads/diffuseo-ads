"""Optional Playwright smoke tests. Every network request is intercepted; no Meta/Shopify write.
Run: python tests/browser_meta_smoke.py (Chromium + Playwright required).
"""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from test_meta_ads import ROOT
import billing

HTML=(ROOT/'index.html').read_text()
PLAN=billing.public_plan_catalog()
META={'id':'meta','label':'Meta','configured':True,'connected':True,'accounts':[{'id':'act_77','name':'Test fixture','currency':'EUR'}], 'selected':'act_77','permission':[], 'permissions':[], 'missing':[], 'status':'ok','callback':'https://example.invalid/meta/callback'}


def run(browser,export_only=False,video_enabled=True):
    page=browser.new_page(locale='en-US')
    errors=[];uploads=[];checks=[];unknown=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.add_init_script("window.shopify={idToken:async()=> 'fixture-token'};localStorage.setItem('diffuseo-language','en');")
    def respond(route):
        path=urlsplit(route.request.url).path
        if path=='/':
            html=HTML.replace('<body>','<body data-shopify-embedded="true"'+(' data-shopify-export-only="true"' if export_only else '')+'>',1)
            route.fulfill(status=200,content_type='text/html',body=html);return
        if path=='/api/connections':
            data={'providers':[] if export_only else [META], 'export_only':export_only,'google_review':False}
        elif path=='/api/campaigns':data={'campaigns':[],'activation_enabled':False,'meta_ready':True}
        elif path=='/api/campaigns/meta/pages':data={'pages':[{'id':'555','name':'Fixture page'}],'instagram_accounts':[{'id':'666','name':'fixture_ig'}], 'missing_permissions':[],'currency':'EUR','video_enabled':video_enabled}
        elif path=='/api/campaigns/meta/videos':
            uploads.append(route.request.post_data_json);data={'video_id':'987654'}
        elif path=='/api/campaigns/meta/videos/987654':
            checks.append(path);data={'status':'processing' if len(checks)==1 else 'ready'}
        elif path=='/api/billing':data={**PLAN,'plan':'starter','interval':'monthly','demo':True,'status':'ACTIVE','free_access':{'days':3},'limits':{'providers':3,'history_days':7,'export':False,'voice':False}}
        elif path=='/api/billing/plans':data=PLAN
        elif path=='/shopify/catalog':data={'products':[]}
        else:
            unknown.append(path);route.fulfill(status=404,content_type='application/json',body='{"error":"Fixture unavailable"}');return
        route.fulfill(status=200,content_type='application/json',body=json.dumps(data))
    page.route('**/*',respond)
    page.goto('http://fixture.local/',wait_until='domcontentloaded')
    if export_only:
        page.wait_for_function("connectionState.exportOnly===true")
        assert page.locator('#metaPublish').evaluate('(el)=>el.hidden')
        assert page.locator('#metaCampaigns').evaluate('(el)=>el.hidden')
        assert not uploads
        assert page.locator('#channels input[value="Facebook"]').evaluate("el=>el.closest('label').hidden")
    else:
        page.wait_for_function("metaState.pages&&metaState.pages.length===1",timeout=10000)
        assert page.locator('#metaPage').input_value()=='555'
        assert page.locator('#metaInstagram').input_value()=='666'
        assert page.locator('#metaVideoField').evaluate('(el)=>el.hidden') is (not video_enabled)
        if video_enabled:
            # Reveal preview fixture; this smoke test focuses on upload/status controls.
            page.locator('#preview').evaluate('(el)=>el.hidden=false')
            page.locator('#metaVideoFile').set_input_files({'name':'test.mp4','mimeType':'video/mp4','buffer':b'\x00\x00\x00\x18ftypisom'+b'\x00'*32})
            page.locator('#metaVideoUpload').click()
            page.wait_for_function("metaState.videoId==='987654'")
            assert len(uploads)==1 and uploads[0]['video_data'].startswith('data:video/mp4;base64,')
            page.locator('#metaVideoCheck').click()
            page.wait_for_function("metaState.videoMessage==='Vidéo en cours de traitement par Meta.'")
            assert page.locator('#metaVideoStatus').inner_text()=='Meta is processing the video.'
            page.locator('#metaVideoCheck').click()
            page.wait_for_function('metaState.videoReady===true')
            assert page.locator('#metaVideoStatus').inner_text()=='Video ready on Meta.'
    assert not errors,errors
    page.close()


if __name__=='__main__':
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH'),headless=True,args=['--no-sandbox'])
        run(browser,video_enabled=True)
        run(browser,video_enabled=False)
        run(browser,export_only=True)
        browser.close()
    print('3 browser smoke tests passed (all responses intercepted, no live API).')
