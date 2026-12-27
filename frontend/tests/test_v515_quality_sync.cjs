const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {IDBFactory,IDBKeyRange}=require('../../scripts/ci/node_modules/fake-indexeddb');
const {webcrypto,randomUUID}=require('node:crypto');
const pricing=require('../ecosystem/offline-pricing.js');
const chart={id:7,version:2,purpose:'PURCHASE',milk_type:'cow',chart_type:'FAT_SNF_MATRIX',match_policy:'BILINEAR_INTERPOLATION',effective_from:'2026-12-21',effective_to:'2026-12-31',fats:[30000,40000],snfs:[80000,90000],rates:[400000,440000,420000,460000]};
const bundle={schema:1,valid_from:'2026-12-21',valid_until:'2026-12-31',charts:[chart],rules:{'11':[['2026-12-21',0,0]]}};
const args={farmer_id:11,milk_type:'cow',collection_date:'2026-12-25',quantity:'250',fat:'3.5',snf:'8.5'};
test('cached chart blocks invalid FAT/SNF immediately, permits high litres and preserves exact bill quote',()=>{
 assert.deepEqual(pricing.qualityIssues(bundle,args),{});
 assert.deepEqual(pricing.qualityIssues(bundle,{...args,fat:'2',snf:'5'}),{fat:[3,4],snf:[8,9]});
 assert.equal(pricing.quote(bundle,args).amount,'10750.00');
 assert.deepEqual(pricing.qualityIssues(null,{...args,snf:'5'}),{snf:[6,12]});
 assert.deepEqual(pricing.qualityIssues(bundle,{...args,milk_type:'buffalo'}),{});
 assert.equal(pricing.qualityIssues({...bundle,charts:[{...chart,match_policy:'EXACT_MATCH'}]},args).snf,'chart');
});
test('invalid numeric input blocks both keyboard and button validity, correction removes flag',()=>{
 const {JSDOM}=require('../../scripts/ci/node_modules/jsdom');
 for(const width of [320,390,1280]){
  const dom=new JSDOM('<form><input id="fat" required><input id="snf" required><button>Save</button></form>');
  Object.defineProperty(dom.window,'innerWidth',{value:width});const f=dom.window.document.querySelector('form'),fat=f.querySelector('#fat'),snf=f.querySelector('#snf');
  fat.value='3.5';snf.value='5';let readings={...args,fat:fat.value,snf:snf.value};
  assert.equal(pricing.markQuality({fat,snf},pricing.qualityIssues(bundle,readings)),false);
  assert.equal(f.checkValidity(),false);assert.equal(snf.getAttribute('aria-invalid'),'true');
  snf.value='8.5';readings.snf=snf.value;assert.equal(pricing.markQuality({fat,snf},pricing.qualityIssues(bundle,readings)),true);
  assert.equal(f.checkValidity(),true);assert.equal(snf.getAttribute('aria-invalid'),'false');
  dom.window.close();
 }
});
test('India shift selection independent of PC or phone timezone',()=>{
 assert.equal(pricing.shiftFor(new Date('2026-12-26T08:29:00Z')),'morning');
 assert.equal(pricing.shiftFor(new Date('2026-12-26T08:30:00Z')),'evening');
 assert.equal(pricing.shiftFor(new Date('2026-12-26T19:00:00Z')),'morning');
});
test('rejected entries are removed only on definitive quality response, with scoped original preserved',async()=>{
 const ctx={indexedDB:new IDBFactory(),IDBKeyRange,TextEncoder,Date,crypto:webcrypto,navigator:{},console,setTimeout,clearTimeout};ctx.window=ctx;
 for(const p of ['collector-offline.js','sync-policy.js'])vm.runInNewContext(fs.readFileSync(require.resolve('../ecosystem/'+p),'utf8'),ctx);
 const store=ctx.DairyAICollectorOffline,policy=ctx.DairyAISyncPolicy,scope='1:2:3';
 for(const error of ['Conflict','No active cow rate chart is configured','Temporary outage'])assert.equal(policy.definitiveQualityRejection({state:'invalid',status_code:422,error}),false);
 assert.equal(policy.definitiveQualityRejection({state:'conflict',status_code:409,error:'Invalid milk quality: SNF'}),false);
 assert.equal(policy.definitiveQualityRejection({state:'invalid',status_code:422,error:'Invalid milk quality: SNF 8.0–9.0'}),true);
 const row={key:store.rowKey(scope,'2026-12-25','morning',11),scope,farmer_id:11,collection_date:'2026-12-25',shift:'morning',milk_type:'cow',quantity_litres:'20.000',collector_fat:'3.0',collector_snf:'5.0',client_request_id:randomUUID(),status:'QUEUED',operation:'CREATE',quality_policy:515};
 const other={...row,key:store.rowKey('4:5:6','2026-12-25','morning',11),scope:'4:5:6',client_request_id:randomUUID()};
 await store.enqueue(row);await store.enqueue(other);
 const stored=(await store.pending(scope))[0];assert.equal(await store.archiveRejected({...stored,quantity_litres:'3'},'stale'),false);
 assert.equal(await store.archiveRejected(stored,'Invalid milk quality: SNF'),true);
 assert.equal((await store.pending(scope)).length,0);assert.equal((await store.pending(other.scope)).length,1);
 const recovery=await store.recoverySnapshot(scope);assert.equal(recovery.archives.length,1);
 assert.equal(recovery.archives[0].source.client_request_id,row.client_request_id);
 assert.equal(recovery.archives[0].source.collector_snf,'5.0');
});
