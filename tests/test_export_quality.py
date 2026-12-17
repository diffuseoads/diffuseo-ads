"""Offline regression checks. No external API or production data."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import analytics
import legal

ROOT = Path(__file__).resolve().parents[1]

class ExportQuality(unittest.TestCase):
    def test_private_paths(self):
        for url in ('/checkouts/c/secret', '/fr/account/orders/secret', '/en-us/orders/secret'):
            e=analytics.normalize(dict(c='demo',n='page',u=url,t='personal'),1000)
            self.assertNotIn('secret',e['path'])
            self.assertIsNone(e['title'])

    def test_search_terms(self):
        for query in ('demo@example.org','06 11 22 33 44','brosse'):
            e=analytics.normalize(dict(c='demo',n='search',name=query,t=query),1000)
            self.assertIsNone(e['title'])
            self.assertEqual(e['ref_title'],query if query=='brosse' else None)

    def test_order_dedup(self):
        code="""
import analytics,store,time
store.init()
now=time.time()
event=analytics.normalize(dict(n='purchase',c='test',order='123456789',a=10),now)
for shop in ['alpha.myshopify.com','beta.myshopify.com']:
    assert analytics.ingest(shop,[event,event],now=now)==1
    assert analytics.ingest(shop,[event],now=now)==0
refs=store._db.execute("SELECT ref_id FROM visit_events WHERE type='purchase'").fetchall()
assert len(set(x[0] for x in refs))==2
assert all(x[0]!='123456789' for x in refs)
store.close()
"""
        with tempfile.TemporaryDirectory() as d:
            import sys
            subprocess.run([sys.executable,'-c',code],check=True,cwd=ROOT,
                           env={**os.environ,'DATA_DIR':d,'APP_URL':'http://127.0.0.1:8765'})

    def test_disclosure(self):
        with patch.dict(os.environ,{'SHOPIFY_EXPORT_ONLY':'1'}):
            for page in ('pricing','privacy','support'):
                for lang in ('fr','en','zh','zht'):
                    self.assertIn('JSON',legal.render(page,lang))

    @unittest.skipUnless(shutil.which('node'),'Node.js required')
    def test_export_channels(self):
        html=(ROOT/'index.html').read_text(encoding='utf-8')
        def extract(start,end):
            i=html.index(start)
            return html[i:html.index(end,i)]
        script="""
const assert=require('node:assert/strict');
const fields={objective:{value:'traffic'},budget:{value:'20'},telegramUrl:{value:''}};
const byId=id=>fields[id],draft={product:{input:'a',url:'https://demo.example/products/test',name:'Pawzou',facts:'https://demo.example '+'abc '.repeat(60)},variants:new Map()};
const productInput=()=>'a',objectives={traffic:['','CTA']},localized=x=>x,connectionState={exportOnly:false},readTarget=()=>({}),splitValid=()=>true;
let channels=[];const selected=()=>channels,plan=()=>channels.map(c=>[c,2000]);
const telegram='Telegram Ads',supportsVideo=()=>false;
"""
        script+=extract('function telegramDestinationUrl()', 'let importPending')
        script+=extract('function generateVariant(channel)',"byId('exportCampaign').onclick")
        script+="""
for(const channel of [...Object.keys(trackingSources),telegram]){
 channels=[channel];fields.telegramUrl.value='https://t.me/demo_channel';
 const ad=campaignDraft().ads[0];
 if(channel===telegram){
    assert.equal(ad.destination,fields.telegramUrl.value);
    assert.equal(ad.copy.length,160);
    assert(!ad.copy.includes('https:'));
 }else assert.equal(new URL(ad.destination).searchParams.get('utm_source'),trackingSources[channel]);
 connectionState.exportOnly=true;
 assert.equal(!!campaignDraft(),['Google Search','TikTok'].includes(channel));
 connectionState.exportOnly=false;
}
channels=[telegram];
for(const url of ['', 'https://example.com','https://t.me/']){
 fields.telegramUrl.value=url;assert.equal(campaignDraft(),null);
}
fields.telegramUrl.value='https://t.me/demo_channel';
for(const copy of [' ','a'.repeat(161)]){draft.variants.set(telegram,{copy});assert.equal(campaignDraft(),null)}
draft.variants.set(telegram,{copy:'Bonjour'});
assert.equal(campaignDraft().ads[0].copy,'Bonjour');
"""
        subprocess.run(['node'],input=script,text=True,cwd=ROOT,check=True)
