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
  const form={values:{product_id:'6',quantity:'2'},handlers:{},addEventListener(type,callback){this.handlers[type]=callback;}};
  const nodes={'#feedForm':form,'#feedSubmit':{disabled:false,textContent:''},'#feedFormError':{hidden:true,textContent:''},'#feedEstimate':{textContent:''}};
  let calls=[],shown='',closed=0,notice=[],seq=0;
  const context={
    navigator:{onLine:true},state:{token:'collector-token',date:'2026-11-22',server:'unreachable',todayExpanded:new Set()},demo:false,
    Number,JSON,Map,FormData:class{constructor(target){return Object.entries(target.values)}[Symbol.iterator](){return this.entries[Symbol.iterator]()}get entries(){return Object.entries(form.values)}},
    esc:x=>String(x),uuid:()=>`request-${++seq}`,$:selector=>nodes[selector],
    overlay:html=>{shown=html},closeOverlay:()=>{closed++},notification:(...args)=>notice.push(args),refreshToday:async()=>{},
    async api(url,method,body){calls.push({url,method,body});if(url.includes('feed-products'))return {products:items};
      if(failOnce){failOnce=false;const err=new Error('Connection dropped');err.status=503;throw err}
      return {created:true,total_amount:'300.00',sale_id:998};},
  };
  const start=vm.runInNewContext(`(async function test(farmer){${fragment}\nreturn feedModal(farmer);})`,context);
  return {start,form,nodes,calls:()=>calls,shown:()=>shown,closed:()=>closed,notice:()=>notice};
}
(async()=>{
  // Regression: a database ID of 50 is NOT row position 50.
  const run=await fixture();
  await run.start({id:50,code:'TB733AA4B6',name:'Test farmer'});
  assert.match(run.shown(),/TB733AA4B6/);
  assert.equal(run.nodes['#feedEstimate'].textContent.includes('300.00'),true);
  await run.form.onsubmit({preventDefault(){}});
  assert.equal(run.calls().at(-1).body.customer_id,50);
  assert.equal(run.closed(),1);
  assert.match(run.notice().at(-1)[0],/998/);

  // A network timeout must retry the exact same idempotency key.
  const retry=await fixture({failOnce:true});
  await retry.start({id:70,code:'70',name:'Second farmer'});
  await retry.form.onsubmit({preventDefault(){}});
  assert.equal(retry.closed(),0);
  assert.match(retry.nodes['#feedFormError'].textContent,/Connection dropped/);
  const first=retry.calls().at(-1).body.idempotency_key;
  await retry.form.onsubmit({preventDefault(){}});
  assert.equal(retry.calls().at(-1).body.idempotency_key,first);
  assert.equal(retry.closed(),1);

  // Invalid stock cannot create a request; must show a visible error.
  const unavailable=await fixture();
  await unavailable.start({id:70,code:'70',name:'Another'});
  unavailable.form.values.quantity='40';
  await unavailable.form.onsubmit({preventDefault(){}});
  assert.equal(unavailable.calls().filter(x=>x.method==='POST').length,0);
  assert.match(unavailable.nodes['#feedFormError'].textContent,/साठा/);

  // No hidden failure when selected farmer cannot be found.
  const missing=await fixture();await missing.start(undefined);
  assert.match(missing.notice().at(-1)[0],/शेतकरी सापडला नाही/);
  console.log('4 collector feed UI regressions passed');
})().catch(error=>{console.error(error);process.exit(1)});
