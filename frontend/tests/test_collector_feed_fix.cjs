// Run with: node frontend/tests/test_collector_feed_fix.cjs
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../ecosystem/collector-fast.js'),'utf8');
const fragment=source.slice(source.indexOf(' async function feedModal('),source.indexOf(' async function recent()'));
assert.ok(fragment.includes('async function feedModal(farmer)'));
assert.match(source,/find\(f=>Number\(f\.id\)===id\)/);
assert.doesNotMatch(source,/void feedModal\(Number\(b\.dataset\.feedFarmer\)\)/);

async function fixture({products,failOnce=false}={}){
  const items=products||[{id:6,name:'Cotton feed',unit:'BAG',price:'150',available:'20'}];
  const form={values:{product_id:'6',quantity:'2',payment_mode:'RECEIVED',payment_amount:''},elements:{product_id:{value:'6'},quantity:{value:'2'},payment_mode:{value:'RECEIVED',addEventListener(){}},payment_amount:{value:''}},handlers:{},addEventListener(type,callback){this.handlers[type]=callback;}};
  const nodes={'#feedForm':form,'#feedSubmit':{disabled:false,textContent:''},'#feedFormError':{hidden:true,textContent:''},'#feedEstimate':{textContent:''}};
  let calls=[],queued=[],attempts=[],shown='',closed=0,notice=[],seq=0,estimateAmount;
  const context={
    navigator:{onLine:true},state:{token:'collector-token',date:'2026-11-22',server:'unreachable',todayExpanded:new Set(),cacheAvailable:true,scope:'1:2:3'},demo:false,
    Number,JSON,Map,FormData:class{constructor(target){return Object.entries(target.values)}[Symbol.iterator](){return this.entries[Symbol.iterator]()}get entries(){return Object.entries(form.values)}},
    esc:x=>String(x),uuid:()=>`request-${++seq}`,$:selector=>nodes[selector],
    overlay:html=>{shown=html},closeOverlay:()=>{closed++},notification:(...args)=>notice.push(args),refreshToday:async()=>{},
    store:{put:async()=>{},enqueueFeed:async p=>{attempts.push(p);if(failOnce){failOnce=false;throw Error('Storage unavailable')}queued.push(p)},feedPending:async()=>queued},
    scheduleFeedSync:()=>{},paintFeedSyncStatus:()=>{},v487FeedToday:()=> '2026-11-22',v487RefreshCollectorFeed:async()=>{},window:{},DairyAIRegister486:{advise(){},productChoices(){},paymentChooser(){},paymentAllocation:(total,mode,raw)=>({selected:Number(raw||0).toFixed(2),received_amount:Number(raw||0),bill_amount:Number(total)-Number(raw||0)}),paintPayment(_form,amount){estimateAmount=amount;},lineTotal:(q,r)=>(Number(q)*Number(r)).toFixed(2)},
    async api(url,method,body){calls.push({url,method,body});if(url.includes('feed-products'))return {products:items};throw Error('Unexpected network write')},
  };
  const start=vm.runInNewContext(`(async function test(farmer){${fragment}\nreturn feedModal(farmer);})`,context);
  return {start,form,nodes,queued,attempts,calls:()=>calls,shown:()=>shown,closed:()=>closed,notice:()=>notice,estimateAmount:()=>estimateAmount};
}
(async()=>{
  // Regression: a database ID of 50 is NOT row position 50.
  const run=await fixture();
  await run.start({id:50,code:'TB733AA4B6',name:'Test farmer'});
  assert.match(run.shown(),/TB733AA4B6/);
  assert.equal(run.estimateAmount(),300);
  await run.form.onsubmit({preventDefault(){}});
  assert.equal(run.queued[0].payload.customer_id,50);
  assert.equal(run.queued[0].payload.payment_mode,'RECEIVED');
  assert.equal(run.queued[0].payload.payment_amount,'0.00');
  assert.equal(run.closed(),1);
  assert.equal(run.notice().length,0,'ordinary sale is silent once persisted');
  assert.equal(run.calls().length,1);

  // A failed local transaction must not claim success; retry the same key.
  const retry=await fixture({failOnce:true});
  await retry.start({id:70,code:'70',name:'Second farmer'});
  await retry.form.onsubmit({preventDefault(){}});
  assert.equal(retry.closed(),0);
  assert.match(retry.nodes['#feedFormError'].textContent,/Storage unavailable/);
  const first=retry.attempts.at(-1).payload.idempotency_key;
  await retry.form.onsubmit({preventDefault(){}});
  assert.equal(retry.attempts.at(-1).payload.idempotency_key,first);
  assert.equal(retry.closed(),1);

  // Invalid stock cannot create a request; must show a visible error.
  const unavailable=await fixture();
  await unavailable.start({id:70,code:'70',name:'Another'});
  unavailable.form.values.quantity='40';
  await unavailable.form.onsubmit({preventDefault(){}});
  assert.equal(unavailable.queued.length,0);
  assert.match(unavailable.nodes['#feedFormError'].textContent,/साठा/);

  // No hidden failure when selected farmer cannot be found.
  const missing=await fixture();await missing.start(undefined);
  assert.match(missing.notice().at(-1)[0],/शेतकरी सापडला नाही/);
  console.log('4 collector feed UI regressions passed');
})().catch(error=>{console.error(error);process.exit(1)});
