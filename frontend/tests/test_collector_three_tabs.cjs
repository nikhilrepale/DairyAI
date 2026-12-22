/* Exercise the actual V359 rendering functions without browser dependencies. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const src = fs.readFileSync(path.join(__dirname,'../ecosystem/collector-fast.js'),'utf8');
const section = src.slice(src.indexOf(' function buildTodayGroups(){'),src.indexOf(' function feedFarmers(){'));
assert(section.startsWith(' function buildTodayGroups()'));
const expectedTabs = ['data-collector-view="milk"','data-collector-view="feed"','data-collector-view="today"'];
for(const tab of expectedTabs)assert(src.includes(tab),`Missing top tab ${tab}`);
assert(src.includes('await store.enqueueFeed(pending)'), 'Feed records are stored durably before confirmation');

function boot() {
  const dom = Object.fromEntries(['#todayRecords','#todayTotals','#pendingTabCount','#todaySearch','#syncBanner'].map(k=>[k,{innerHTML:'',value:'',hidden:false,prepend(){}}]));
  const state = {date:'2026-11-22',shift:'evening',todayKey:'2026-11-22|evening',todayFilter:'all',
    feedQueue:[],todayExpanded:new Set(),todayExpansionInitialized:false,queueItems:[],draftMap:new Map(),rows:[],
    directory:[{id:47,code:'101',name:'गणेश पाटील',milk_category:'COW1'}],
    todayProgress:{farmers:[{farmer_id:47,code:'101',name:'गणेश पाटील',entries:[
      {milk_type:'cow',status:'RECEIVED',editable:true,litres:'10.000',collector_fat:'4.200',collector_snf:'8.600',created_at:'2026-11-22T10:00:00Z'}],
      feed_sales:[{id:5,total_amount:'1400.00',created_at:'2026-11-22T10:05:00Z',voided:false,items:[{product_name:'कंपाउंड फीड',quantity:'50.000',unit:'KG'}]}]}]},
    baselines:new Map()};
  const esc=x=>String(x??'').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const f=new Function('state','$','esc','navigator','document','vagueFor',section+'; return {buildTodayGroups,renderToday};');
  const api=f(state,k=>dom[k],esc,{onLine:true},{createElement:()=>({})},()=>null);
  return {state,dom,api};
}
{
 const {state,dom,api}=boot();
 const groups=api.buildTodayGroups();
 assert.equal(groups.length,1);
 assert.equal(groups[0].milk.size,1);
 assert.equal(groups[0].feed.length,1);
 api.renderToday();
 assert(dom['#todayRecords'].innerHTML.includes('कंपाउंड फीड'));
 assert(dom['#todayRecords'].innerHTML.includes('दूध नोंद'));
 assert(!dom['#todayRecords'].innerHTML.includes('सर्व्हरवर जतन'));
 assert(dom['#todayRecords'].innerHTML.includes('data-edit-today="47"'));
 assert.equal(dom['#todayTotals'].innerHTML.includes('1400.00'), false); // totals show counts, never sum deductions
 state.todayFilter='feed';api.renderToday();
 assert(dom['#todayRecords'].innerHTML.includes('कंपाउंड फीड'));
 assert(!dom['#todayRecords'].innerHTML.includes('दूध नोंद ·'));
 state.todayFilter='milk';api.renderToday();
 assert(!dom['#todayRecords'].innerHTML.includes('कंपाउंड फीड'));
 assert(dom['#todayRecords'].innerHTML.includes('दूध नोंद ·'));
}
{
 const {state,dom,api}=boot();
 state.todayProgress.farmers[0].entries[0].editable=false;
 state.todayProgress.farmers[0].entries[0].status='PRICED';
 api.renderToday();
 assert(!dom['#todayRecords'].innerHTML.includes('data-edit-today='));
 assert(dom['#todayRecords'].innerHTML.includes('अंतिम · लॉक'));
}
{
 const {state,dom,api}=boot();
 state.queueItems=[{farmer_id:47,code:'101',collection_date:'2026-11-22',shift:'evening',milk_type:'cow',
   quantity_litres:'100.000',collector_fat:'4.100',collector_snf:'8.500',status:'QUEUED'}];
 api.renderToday();
 assert(dom['#todayRecords'].innerHTML.includes('100.000'));
 assert(!dom['#todayRecords'].innerHTML.includes('फोनमध्ये जतन'));
 assert.equal(dom['#pendingTabCount'].hidden,true);
 state.queueItems[0].status='REVIEW';api.renderToday();
 assert.equal(dom['#pendingTabCount'].hidden,false);
 assert(dom['#todayRecords'].innerHTML.includes('तपासणी आवश्यक'));
}
console.log('Collector three tabs: 3 UI regression cases passed');
