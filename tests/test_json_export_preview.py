"""Offline regression for the actual draft-export UI handler."""
import shutil
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class JsonExportPreview(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_preview_and_download_blob(self):
        script = r'''const fs=require('node:fs');
const assert=require('node:assert/strict');
const html=fs.readFileSync('index.html','utf8');
const extract=(start,end)=>html.slice(html.indexOf(start),html.indexOf(end,html.indexOf(start)));
const script=`
const fields={objective:{value:'sales'},budget:{value:'50'},telegramUrl:{value:''},exportJsonPanel:{hidden:true},exportJsonPreview:{value:''},downloadExportJson:{href:'',click(){this.clicks=(this.clicks||0)+1},removeAttribute(n){this[n]=''}},exportStatus:{hidden:true},exportCampaign:{},fixTelegram:{}};
const byId=id=>fields[id],draft={product:{input:'a',url:'https://demo.example/products/test',type:'product',name:'Liquid snowboard',facts:'Product details'},variants:new Map()};
const productInput=()=>'a',objectives={sales:['Sales','Shop now']},localized=x=>x,connectionState={exportOnly:true},readTarget=()=>({countries:['FR'],region:'',city:''});
let validSplit=true; const splitValid=()=>validSplit;
let channels=['Google Search','TikTok'], allocations=[['Google Search',2900],['TikTok',2100]];
const selected=()=>channels,plan=()=>allocations,telegram='Telegram Ads',supportsVideo=c=>c==='TikTok';
let importPending=false,updates=0; const update=()=>{updates++};
`+extract('function telegramDestinationUrl()','let importPending')+extract('let exportObjectUrl=null;','function update(){')+extract('function generateVariant(channel)','function showVariant(){')+`
return (async()=>{
assert.ok(html.includes('id="exportJsonPreview" rows="12" readonly'));
assert.ok(html.includes('id="downloadExportJson" download="diffuseo-campagne.json"'));
draft.variants.set('Google Search',{title:'Updated headline',copy:'Updated copy',description:'Original description'});
fields.exportCampaign.onclick();
const first=fields.downloadExportJson.href;
assert.equal(fields.exportJsonPanel.hidden,false);
assert.equal(fields.downloadExportJson.clicks,1);
const fromPreview=JSON.parse(fields.exportJsonPreview.value);
const response=await fetch(first);
assert.equal(response.headers.get('content-type'),'application/json');
assert.deepEqual(await response.json(),fromPreview);
assert.equal(fromPreview.mode,'manual_export');
assert.equal(fromPreview.budgetCents,5000);
assert.equal(fromPreview.ads.length,2);
assert.equal(fromPreview.ads[0].title,'Updated headline');
assert.equal(fromPreview.ads[0].copy,'Updated copy');
assert.equal(new URL(fromPreview.ads[0].destination).searchParams.get('utm_source'),'google');
assert.equal(new URL(fromPreview.ads[1].destination).searchParams.get('utm_source'),'tiktok');
assert.equal(fields.exportStatus.hidden,false);
assert.match(fields.exportStatus.textContent,/Aucune annonce publiée/);
updateExport();
assert.equal(fields.exportJsonPanel.hidden,true);
assert.equal(fields.exportJsonPreview.value,'');
assert.equal(fields.downloadExportJson.href,'');
await assert.rejects(fetch(first));
allocations=[['Google Search',5000],['TikTok',0]];
fields.exportCampaign.onclick();
assert.equal(fields.downloadExportJson.clicks,1);
assert.equal(updates,1);
allocations=[['Google Search',2900],['TikTok',2100]];
fields.exportCampaign.onclick();
assert.equal(fields.downloadExportJson.clicks,2);
assert.deepEqual(await(await fetch(fields.downloadExportJson.href)).json(),JSON.parse(fields.exportJsonPreview.value));
clearExportJson();
console.log('PASS: real Blob JSON byte-equivalence, both channels, edited copy, UTM, budget, invalid budget rejection, stale URL revocation, re-export. Offline fixture only.');
})();`;
new Function('assert','html',script)(assert,html).catch(err=>{console.error(err);process.exitCode=1;});
'''
        subprocess.run(['node', '-e', script], cwd=ROOT, check=True)
