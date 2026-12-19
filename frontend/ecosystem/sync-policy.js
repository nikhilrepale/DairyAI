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
  window.DairyAISyncPolicy=Object.freeze({...config,summarize,batchDelay,reconnectDelay,retryDelay,classify,deferred,recover});
})();
