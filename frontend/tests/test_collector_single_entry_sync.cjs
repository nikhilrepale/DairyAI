const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');

const source=fs.readFileSync(path.join(__dirname,'../ecosystem/collector-fast.js'),'utf8');
const begin=source.indexOf(' async function syncQueue()');
const end=source.indexOf(' async function recoverBackup(',begin);
assert(begin>=0&&end>begin,'syncQueue implementation should remain extractable for its integration regression');
const syncQueueSource=source.slice(begin,end);


function fixture({failFirstBatch=false,view='milk',reconcileState='confirmed',legacyCorrection=false}={}){
  const pending={key:'d:1:2026-12-10:morning:7',scope:'d:1:2',farmer_id:7,client_request_id:'request-7',
    collection_date:'2026-12-10',shift:'morning',milk_type:'cow',quantity_litres:'8.000',operation:legacyCorrection?'CORRECT':'CREATE',status:'QUEUED',sync_attempted:legacyCorrection};
  let clock=Date.now();class Clock extends Date{static now(){return clock}}
  const policyWindow={};require('node:vm').runInNewContext(fs.readFileSync(path.join(__dirname,'../ecosystem/sync-policy.js'),'utf8'),{window:policyWindow,Date:Clock,Math});;
  const calls=[];let fail=failFirstBatch,confirmed=0,progressReads=0,visibleProgress=0;
  const store={
    async withSyncLock(_scope,run){return run(async()=>true)},
    async markAttempt(_scope,chunk){Object.assign(pending,{sync_attempted:true,sync_protocol:2,retry_count:(pending.retry_count||0)+1});return chunk.map(()=>({...pending}))},
    async allDrafts(){return[];},
    async pending(){return pending.status==='QUEUED'?[{...pending}]:[];},
    async put(storeName,value){assert.equal(storeName,'pending');Object.assign(pending,value);},
    async remove(storeName){assert.equal(storeName,'pending');pending.status='CONFIRMED';},
  };
  const state={syncing:false,scope:'d:1:2',cacheAvailable:true,token:'collector',authRequired:false,server:'online',
    date:'2026-12-10',shift:'morning',todayKey:'2026-12-10|morning',todayProgress:null,view,rows:[],queueItems:[pending],
    draftMap:new Map(),queueMap:new Map([[7,pending]])};
  const record={id:91,version:1,litres:'8.000',status:'RECEIVED',collector_fat:null,collector_snf:null};
  async function api(url,_method,body){
    calls.push({url,body});
    if(url.endsWith('/collections/batch')){
      if(fail){fail=false;throw new Error('connection lost after request');}
      return {confirmed:1,needs_review:0,results:[{client_request_id:'request-7',state:'confirmed',record}]};
    }
    if(url.endsWith('/collections/reconcile'))
      return {results:[{client_request_id:'request-7',state:reconcileState,...(reconcileState==='confirmed'?{record}:{})}]};
    throw new Error(`Unexpected API call: ${url}`);
  }
  const run=new Function('state','store','navigator','demo','api','confirmLocal','flagReview','updateOnline','refreshToday','showReceipt','notification','updateStats','renderToday','paintStatus','$','syncPayload','refreshLocal','scheduleMilkSync','retryDelay','window','Date','setTimeout','v486CollectorProgress',
    `let milkTimer=null;const MILK_BATCH=15,MAX_SYNC_RETRIES=12;
${syncQueueSource}\nreturn syncQueue;`)(
      state,store,{onLine:true},false,api,
      async()=>{confirmed++;await store.remove('pending');state.queueItems=[];state.queueMap.clear();},
      async()=>{throw new Error('unexpected review state');},()=>{},async()=>{progressReads++;},async()=>{},()=>{},()=>{},()=>{},()=>{},
      ()=>null,p=>({client_request_id:p.client_request_id,farmer_id:p.farmer_id,collection_date:p.collection_date,shift:p.shift,
        milk_type:p.milk_type,quantity_litres:p.quantity_litres,operation:p.operation}),async()=>{},()=>{},()=>2000,{DairyAISyncPolicy:{...policyWindow.DairyAISyncPolicy,batchDelay:()=>0}},Clock,cb=>cb(),()=>{visibleProgress++;});
  return {run,advance:()=>clock+=10000,calls:()=>calls,pending,counts:()=>({confirmed,progressReads,visibleProgress}),state};
}

(async()=>{
  const first=fixture();
  await first.run();
  assert.deepEqual(first.calls().map(x=>x.url),['/api/v3/collector/collections/batch'],
    'a new single entry should sync with one POST and no unnecessary reconcile or progress fetch');
  assert.equal(first.counts().confirmed,1);
  assert.equal(first.counts().progressReads,0,'do not refresh hidden Today data after a Milk-view save');
  assert.equal(first.counts().visibleProgress,1,'refresh the visible progress counter, not the hidden shift register');

  const uncertain=fixture({failFirstBatch:true});
  await uncertain.run();
  assert.deepEqual(uncertain.calls().map(x=>x.url),['/api/v3/collector/collections/batch']);
  assert.equal(uncertain.pending.sync_attempted,true,'persist attempt state before sending, for lost-response recovery');
  await uncertain.run();
  assert.equal(uncertain.calls().length,1,'respect persisted backoff');
  uncertain.advance();await uncertain.run();
  assert.deepEqual(uncertain.calls().map(x=>x.url),[
    '/api/v3/collector/collections/batch','/api/v3/collector/collections/batch'],
    'receipt-protected retries use the same batch request ID');
  assert.equal(uncertain.calls()[0].body.entries[0].client_request_id,uncertain.calls()[1].body.entries[0].client_request_id);
  assert.equal(uncertain.counts().confirmed,1);
  const legacy=fixture({legacyCorrection:true});
  await legacy.run();
  assert.deepEqual(legacy.calls().map(x=>x.url),['/api/v3/collector/collections/reconcile'],
    'pre-receipt corrections must reconcile once without resending');
  assert.equal(legacy.counts().confirmed,1);
  console.log('Collector single-entry sync integration checks passed');
})().catch(error=>{console.error(error);process.exit(1)});
