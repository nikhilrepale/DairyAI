/* Initial test parameters. Change here only with staging measurements; bump
   the PWA version after changing the deployment policy. */
(() => {
  const config={batchSize:15,maxRetries:12,coalesceMs:1500,spacingMs:1500,reconnectJitterMs:3000};
  function summarize(queue, start) {
    const times=queue.map(r=>Date.parse(r.created_at||r.updated_at)||Number(r.at)||Date.now());
    return {pending:queue.length,oldest_age_seconds:Math.min(31536000,Math.max(0,Math.round((Date.now()-times.reduce((a,b)=>Math.min(a,b),Date.now()))/1000))),
      retries:Math.min(1000000,queue.reduce((n,r)=>n+Number(r.retry_count||0),0)),
      failed:queue.filter(r=>r.status==='REVIEW'||r.error).length,
      drain_seconds:start?Math.min(86400,Math.round((Date.now()-start)/1000)):0};
  }
  function batchDelay(){return config.spacingMs+Math.random()*300;}
  function reconnectDelay(){return Math.random()*config.reconnectJitterMs;}
  function retryDelay(header,attempts){
    const seconds=Number(header), retry=header?(Number.isFinite(seconds)?seconds*1000:Date.parse(header)-Date.now()):0;
    return Math.max(Number.isFinite(retry)?retry:0,Math.min(300000,2000*2**Math.min(8,Math.max(0,attempts-1))))+Math.random()*1000;
  }
  // Only durable, idempotent operations use this policy. No global POST retry.
  function classify(error){
    const status=Number(error?.status ?? error?.status_code ?? 0);
    if(status===401||status===403)return 'auth';
    return !status||status===408||status===425||status===429||status>=500?'retry':'review';
  }
  // Only positive per-record rejection is evidence of a non-committed invalid reading.
  // Missing charts, network loss, version and duplicate conflicts are never auto-discarded.
  function definitiveQualityRejection(out){
    return out?.state==='invalid'&&Number(out.status_code)===422&&/^(Invalid milk quality: |No exact (?:FAT\/SNF|FAT|SNF) rate entry exists$|No lower (?:FAT\/SNF|FAT|SNF) rate entry is available$|Interpolation value is outside the configured matrix$)/.test(String(out.error||''));
  }
  function deferred(row,error,now=Date.now()){
    return {...row,next_attempt_at:now+retryDelay(error?.retryAfter,row.retry_count||1),
      retry_exhausted:false,last_error:'',error:null};
  }
  // Upgrade only known v435 exhausted transient retries. Preserve real conflicts.
  function recover(row){
    if(!row.retry_exhausted)return row;
    return {...row,...(row.status==='REVIEW'?{status:'QUEUED'}:{}),
      retry_exhausted:false,error:null,last_error:'',next_attempt_at:Math.max(Date.now(),row.next_attempt_at||0)};
  }
  // Missing version is the original v1 wire contract. Never rewrite an unknown version.
  const payloadSchemaVersion=1;
  const supported=row=>row.payload_schema_version===undefined||row.payload_schema_version===payloadSchemaVersion||
    (row.payload_schema_version===2&&row.path==='/api/v3/owner/workflow/manual'&&row.body?.submission_mode==='REVIEW');
  function wire(row,body){
    if(!supported(row))throw Object.assign(Error('Unsupported offline payload version; keep original'),{status:422});
    return {...body,payload_schema_version:row.payload_schema_version??payloadSchemaVersion};
  }
  function ownerWire(row){
    if(row.path==='/api/v3/owner/workflow/manual')return {...wire(row,row.body),offline_replay:true};
    if(row.path==='/api/feed/sales')return wire(row,row.body);
    if(row.path==='/api/feed/sales/bulk')return {...row.body,sales:row.body.sales.map(body=>wire(row,body))};
    throw Object.assign(Error('Unsupported offline endpoint; keep original'),{status:422});
  }
  // A single malformed old entry can fail Pydantic validation before the
  // per-row handler. Split only on 422; never on ambiguous network failures.
  async function isolate422(send,items,key){
    try{return await send(items);}
    catch(error){
      if(error.status!==422)throw error;
      if(items.length===1)return {results:[{[key]:items[0][key],state:'invalid',status_code:422,error:error.message}]};
      const middle=Math.ceil(items.length/2);
      const first=await isolate422(send,items.slice(0,middle),key);
      const second=await isolate422(send,items.slice(middle),key);
      return {results:[...(first.results||[]),...(second.results||[])]};
    }
  }
  function downloadRecovery(snapshot,role){
    const blob=new Blob([JSON.stringify(snapshot,null,2)],{type:'application/json'});
    const url=URL.createObjectURL(blob),a=document.createElement('a');
    a.href=url;a.download='DairyAI-'+role+'-pending-'+new Date().toISOString().slice(0,10)+'.json';
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
  window.DairyAISyncPolicy=Object.freeze({...config,summarize,batchDelay,reconnectDelay,retryDelay,classify,definitiveQualityRejection,deferred,recover,payloadSchemaVersion,supported,wire,ownerWire,isolate422,downloadRecovery});
})();
