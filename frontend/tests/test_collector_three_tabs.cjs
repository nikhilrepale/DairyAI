/* Exercise the actual V359 rendering functions without browser dependencies. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const src = fs.readFileSync(path.join(__dirname,'../ecosystem/collector-fast.js'),'utf8');
const qualityHelper=src.slice(src.indexOf(' const qualityFmt='),src.indexOf(' const fmt='));
const shared=(()=>{const w={};require('node:vm').runInNewContext(require('node:fs').readFileSync(require('node:path').join(__dirname,'../ecosystem/register-v486.js'),'utf8'),{window:w});return w.DairyAIRegister486;})();
const deleteButton=src.slice(src.indexOf(' function v486CollectorDeleteButton'),src.indexOf(' async function v486CollectorRefresh'));
const section = src.slice(src.indexOf(' function buildTodayGroups(){'),src.indexOf(' function feedFarmers(){'));
assert(section.startsWith(' function buildTodayGroups()'));
const expectedTabs = ['data-collector-view="milk"','data-collector-view="feed"','data-collector-view="today"'];
for(const tab of expectedTabs)assert(src.includes(tab),`Missing top tab ${tab}`);
assert(src.includes('await store.enqueueFeed(pending)'), 'Feed records are stored durably before confirmation');

function boot() {
  const dom = Object.fromEntries(['#todayRecords','#todayTotals','#pendingTabCount','#todaySearch','#syncBanner','#historyPager','#recent'].map(k=>[k,{innerHTML:'',value:'',hidden:false,prepend(){},insertAdjacentHTML(){}}]));
  const state = {date:'2026-11-22',shift:'evening',todayKey:'2026-11-22|evening',todayFilter:'all',
    feedQueue:[],todayExpanded:new Set(),todayExpansionInitialized:false,queueItems:[],draftMap:new Map(),rows:[],
    directory:[{id:47,code:'101',name:'गणेश पाटील',milk_category:'COW1'}],
    todayProgress:{farmers:[{farmer_id:47,code:'101',name:'गणेश पाटील',entries:[
      {milk_type:'cow',status:'RECEIVED',editable:true,litres:'10.000',collector_fat:'4.200',collector_snf:'8.600',created_at:'2026-11-22T10:00:00Z'}],
      feed_sales:[{id:5,total_amount:'1400.00',created_at:'2026-11-22T10:05:00Z',voided:false,items:[{product_name:'कंपाउंड फीड',quantity:'50.000',unit:'KG'}]}]}]},
    baselines:new Map()};
  const esc=x=>String(x??'').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const f=new Function('state','$','esc','navigator','document','vagueFor','pageSize','matches','fmt','editable','DairyAIRegister486','collectorPricing',qualityHelper+deleteButton+src.slice(src.indexOf(' function v487FeedAction'),src.indexOf(' function v487FeedRow'))+section+'; return {buildTodayGroups,renderToday};');
  const api=f(state,k=>dom[k],esc,{onLine:true},{createElement:()=>({})},()=>null,7,(f,q)=>!q||String(f.code)===q||f.name.includes(q),v=>v==null?'—':String(Number(v)),r=>r.editable!==false&&(!r.collection_id||r.status==='RECEIVED'),shared,null);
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
 assert(dom['#todayRecords'].innerHTML.includes('v471-single-row'));
 assert(dom['#todayRecords'].innerHTML.includes('4.2'));
 assert(!dom['#todayRecords'].innerHTML.includes('सर्व्हरवर जतन'));
 assert(!dom['#todayRecords'].innerHTML.includes('data-edit-today="47"')); // history is read-only
 assert.equal(dom['#todayTotals'].innerHTML.includes('1400.00'), false); // totals show counts, never sum deductions
 state.todayFilter='feed';api.renderToday();
 assert(dom['#todayRecords'].innerHTML.includes('कंपाउंड फीड'));
 assert(!dom['#todayRecords'].innerHTML.includes('data-edit-today='));
 state.todayFilter='milk';api.renderToday();
 assert(!dom['#todayRecords'].innerHTML.includes('कंपाउंड फीड'));
 assert(!dom['#todayRecords'].innerHTML.includes('data-edit-today='));
}
{
 const {state,dom,api}=boot();
 state.todayProgress.farmers[0].entries[0].editable=false;
 state.todayProgress.farmers[0].entries[0].status='PRICED';
 api.renderToday();
 assert(!dom['#todayRecords'].innerHTML.includes('data-edit-today='));
 assert(!dom['#todayRecords'].innerHTML.includes('अंतिम · लॉक'));
}
{
 const {state,dom,api}=boot();
 state.queueItems=[{farmer_id:47,code:'101',collection_date:'2026-11-22',shift:'evening',milk_type:'cow',
   quantity_litres:'100.000',collector_fat:'4.100',collector_snf:'8.500',status:'QUEUED'}];
 api.renderToday();
 assert(dom['#todayRecords'].innerHTML.includes('100'));
 assert(!dom['#todayRecords'].innerHTML.includes('फोनमध्ये जतन'));
 assert(!dom['#todayRecords'].innerHTML.includes('data-edit-today='));
 state.queueItems[0].status='REVIEW';api.renderToday();
 assert(!dom['#todayRecords'].innerHTML.includes('data-edit-today='));
}
console.log('Collector three tabs: 3 UI regression cases passed');
