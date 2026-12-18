/* Initial test parameters. Change here only with staging measurements; bump
   the PWA version after changing the deployment policy. */
(() => {
  const config={batchSize:15,maxRetries:12,coalesceMs:1500};
  function summarize(queue, start) {
    const times=queue.map(r=>Date.parse(r.created_at||r.updated_at)||Number(r.at)||Date.now());
    return {pending:queue.length,oldest_age_seconds:Math.min(31536000,Math.max(0,Math.round((Date.now()-times.reduce((a,b)=>Math.min(a,b),Date.now()))/1000))),
      retries:Math.min(1000000,queue.reduce((n,r)=>n+Number(r.retry_count||0),0)),
      failed:queue.filter(r=>r.status==='REVIEW'||r.error).length,
      drain_seconds:start?Math.min(86400,Math.round((Date.now()-start)/1000)):0};
  }
  window.DairyAISyncPolicy=Object.freeze({...config,summarize});
})();
