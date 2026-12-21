// Run from the repository root with node --test tests/export-shopify.test.cjs
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const page=require('node:fs').readFileSync('index.html','utf8');
const section=(start,end)=>{
  const a=page.indexOf(start),b=page.indexOf(end,a+1);
  assert.ok(a>=0&&b>a);
  return page.slice(a,b);
};
for(const [,script] of page.matchAll(/<script>([\s\S]*?)<\/script>/g))new vm.Script(script);
function run(channels,shares={},exportOnly=true){
  const fields={budget:{value:'50'},customSplit:{checked:!!Object.keys(shares).length},
    channels:{querySelectorAll:()=>channels.map(value=>({value}))},
    objective:{value:'sales'},telegramUrl:{value:''},exportCampaign:{},exportStatus:{}};
  const ctx={connectionState:{exportOnly},byId:id=>fields[id],URL,telegram:'Telegram',
    channelEligibility:()=>true,customShares:shares,readTarget:()=>null,productInput:()=>1,
    draft:{product:{input:1,url:'https://example.test/shop',type:'site'},variants:new Map()},
    generateVariant:()=>({title:'Test'}),importPending:false};
  vm.runInNewContext(section('const selected=()=>','function row(')+section('function telegramDestinationUrl','let importPending')+
    section('function splitValid','function canLaunch')+section('const trackingSources=',"byId('exportCampaign').onclick"),ctx);
  return vm.runInNewContext('exportProblem(plan()) || campaignDraft()',ctx);
}
test('Google draft excludes hidden channels and preserves tracking',()=>{
  const d=run(['Google Search','Facebook','Instagram']);
  assert.equal(d.mode,'manual_export');
  assert.equal(d.ads.length,1);
  assert.match(d.ads[0].destination,/utm_source=google/);
  assert.equal(d.allocations[0].cents,5000);
});
test('Reject empty, incomplete and zero allocations',()=>{
  for(const d of [run([]),run(['Google Search'],{'Google Search':45}),run(['Google Search','TikTok'],{'Google Search':100,TikTok:0})])assert.equal(typeof d,'string');
});
test('Manual allocation preserves total',()=>{
  const d=run(['Google Search','TikTok'],{'Google Search':55,TikTok:45});
  assert.equal(d.allocations.reduce((n,a)=>n+a.cents,0),d.budgetCents);
});
test('Standalone demo stays unchanged',()=>assert.equal(run(['Facebook'],{},false).mode,'demo'));
