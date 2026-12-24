/* Durable report requests; only poll while a user is waiting for a report.
   No report, bank data or token is cached by this helper. */
(() => {
  'use strict';
  const active = new Map();
  const pause = ms => new Promise(resolve=>setTimeout(resolve,ms));
  function describe(path) {
    const u=new URL(path,location.origin), p=u.searchParams;
    if(u.origin!==location.origin)throw Error('Invalid report origin');
    const field=k=>p.get(k);
    let m;
    if((m=u.pathname.match(/^\/api\/v2\/billing\/(\d+)\/(bills\.pdf|settlement\.xlsx)$/)))
      return {kind:m[2]==='bills.pdf'?'OWNER_BILLS':'SETTLEMENT',period_id:Number(m[1]),...(field('customer_id')?{customer_id:Number(field('customer_id'))}:{}),...(field('customer_ids')?{customer_ids:field('customer_ids').split(',').map(Number)}:{})};
    if((m=u.pathname.match(/^\/api\/v2\/bank\/billing\/(\d+)\/export$/)))
      return {kind:'BANK_EXPORT',period_id:Number(m[1]),payment_date:field('payment_date'),subscription_expected:field('subscription_expected')};
    if((m=u.pathname.match(/^\/api\/v2\/payroll\/runs\/(\d+)\/bank\.xlsx$/)))
      return {kind:'PAYROLL_BANK',run_id:Number(m[1])};
    if((m=u.pathname.match(/^\/api\/v2\/payroll\/runs\/(\d+)\/slips\.pdf$/)))
      return {kind:'PAYROLL_PDF',run_id:Number(m[1]),...(field('line_ids')?{line_ids:field('line_ids').split(',').map(Number)}:{})};
    if(u.pathname==='/api/v3/farmer/bills.pdf')return {kind:'FARMER_BILLS',start:field('start'),end:field('end')};
    if(u.pathname==='/api/v3/farmer/advance-request.pdf')return {kind:'ADVANCE_PDF',amount:field('amount')};
    return null;
  }
  async function getReport(path, token, progress=()=>{}) {
    const body=describe(path);
    if(!body)return fetch(path,{headers:{Authorization:'Bearer '+token},cache:'no-store'});
    // Session-scoped key contains report parameters only, no identity or token.
    // Hash the token in memory to isolate pending jobs of users on a shared device.
    const fingerprint=crypto.subtle?Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(token))),b=>b.toString(16).padStart(2,'0')).join(''):String(JSON.parse(atob(token.split('.')[1].replace(/-/g,'+').replace(/_/g,'/'))).sub)+'-'+String(JSON.parse(atob(token.split('.')[1].replace(/-/g,'+').replace(/_/g,'/'))).dairy_id);
    const key='dairyai-report:'+fingerprint+':'+JSON.stringify(body);
    if(active.has(key))return active.get(key).then(r=>r.clone());
    const operation=(async()=>{
      let id;
      try{id=sessionStorage.getItem(key)}catch(_){}
      id ||= crypto.randomUUID?.() || '10000000-1000-4000-8000-100000000000'.replace(/[018]/g,c=>(Number(c)^crypto.getRandomValues(new Uint8Array(1))[0]&15>>Number(c)/4).toString(16));
      try{sessionStorage.setItem(key,id)}catch(_){}
      const headers={Authorization:'Bearer '+token,'Content-Type':'application/json'};
      const request=async(url,method='GET',payload)=>{
        const res=await fetch(url,{method,headers,body:payload?JSON.stringify(payload):undefined,cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(25000)});
        if(res.status===429||res.status===503){
          const h=res.headers.get('Retry-After');
          const delay=h?Number(h)*1000:5000;
          return {busy:true,delay:Number.isFinite(delay)?Math.max(2000,delay):5000};
        }
        if(!res.ok){const data=await res.json().catch(()=>({}));throw Object.assign(Error(typeof data.detail==='string'?data.detail:'HTTP '+res.status),{status:res.status});}
        return {response:res};
      };
      progress('अहवाल तयार होत आहे…');
      const deadline=Date.now()+180000;
      let job, delay=2000;
      while(Date.now()<deadline){
        const result=await request('/api/v3/report-jobs','POST',{...body,request_id:id});
        if(result.busy){await pause(Math.min(result.delay,30000));continue;}
        job=await result.response.json();break;
      }
      if(!job)throw Error('अहवाल रांगेत आहे. थोड्या वेळाने पुन्हा उघडा.');
      // Retrying a failed job is an explicit second click, not an automatic
      // loop (especially important for bank export validation failures).
      if(job.status==='FAILED'){
        const result=await request('/api/v3/report-jobs/'+id+'/retry','POST');
        if(result.busy)throw Error('अहवाल रांग व्यस्त आहे. पुन्हा प्रयत्न करा.');
        job=await result.response.json();
      }
      while(job.status!=='COMPLETED'&&Date.now()<deadline){
        if(job.status==='FAILED')throw Error(job.error||'अहवाल तयार झाला नाही. पुन्हा प्रयत्न करा.');
        await pause(delay);delay=Math.min(10000,Math.round(delay*1.5));
        const result=await request('/api/v3/report-jobs/'+id);
        if(result.busy){await pause(Math.min(result.delay,30000));continue;}
        job=await result.response.json();
      }
      if(job.status!=='COMPLETED')throw Error('अहवाल रांगेत आहे. थोड्या वेळाने पुन्हा उघडा.');
      const result=await request('/api/v3/report-jobs/'+id+'/file');
      if(result.busy)throw Error('अहवाल तयार आहे. थोड्या वेळाने पुन्हा डाउनलोड करा.');
      // Buffer only the bounded report, so duplicate clicks can share one
      // response without consuming its body twice.
      const response=new Response(await result.response.blob(),{headers:result.response.headers,status:200});
      try{sessionStorage.removeItem(key)}catch(_){}
      return response;
    })();
    active.set(key,operation);
    try{return (await operation).clone();}catch(e){
      if(e.status===404){try{sessionStorage.removeItem(key)}catch(_){}}
      throw e;
    }finally{active.delete(key);}
  }
  window.DairyAIReports=Object.freeze({getReport});
})();
