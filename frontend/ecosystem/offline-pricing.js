/* Current chart only. Scoped, bounded advisory cache; never stores a write or bill. */
(function(root){
 'use strict';
 const MAX=2*1024*1024, TTL=120000, DB='dairyai-current-pricing';
 const tick=v=>{
  const s=String(v??'');if(!/^-?\d+(?:\.\d{1,4})?$/.test(s))throw Error('Invalid precision');
  const [whole,frac='']=s.replace('-','').split('.');
  return (s[0]==='-'?-1n:1n)*(BigInt(whole)*10000n+BigInt(frac.padEnd(4,'0')));
 };
 const abs=x=>x<0n?-x:x;
 const round=(n,d)=>(n<0n?-1n:1n)*((abs(n)*2n+d)/(2n*d));
 const decimal=(n,p)=>{const s=abs(n).toString().padStart(p+1,'0');return (n<0n?'-':'')+s.slice(0,-p)+'.'+s.slice(-p);};
 const indiaDay=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).reduce((a,p)=>(a[p.type]=p.value,a),{});
 const today=()=>{const d=indiaDay();return d.year+'-'+d.month+'-'+d.day;};
 function range(axis,x){
  let lo=-1,hi=-1;for(let i=0;i<axis.length;i++){if(axis[i]<=x)lo=i;if(hi<0&&axis[i]>=x)hi=i;}
  return [lo,hi];
 }
 function rate(chart,fat,snf){
  if(chart.chart_type==='FIXED_RATE'){if(chart.fixed_rate==null)throw Error('Missing rate');return BigInt(chart.fixed_rate);}
  const f=tick(fat),matrix=chart.chart_type==='FAT_SNF_MATRIX',s=matrix?tick(snf):0n;
  if(f<=0n||f>150000n||(matrix&&(s<=0n||s>200000n)))throw Error('Invalid quality');
  const fa=chart.fats.map(BigInt),sa=matrix?chart.snfs.map(BigInt):[0n],p=chart.match_policy;
  const [fl,fh]=range(fa,f),[sl,sh]=range(sa,s);
  const cell=(i,j)=>{const v=chart.rates[i*sa.length+j];if(v==null)throw Error('Missing cell');return BigInt(v);};
  if(p==='EXACT_MATCH'){if(fl!==fh||sl!==sh||fl<0||sl<0)throw Error('No exact rate');return cell(fl,sl);}
  if(p==='NEAREST_LOWER'){if(fl<0||sl<0)throw Error('No lower rate');return cell(fl,sl);}
  if(p==='NEAREST'){
   // Rectangular matrices: nearest coordinate is independently nearest on each
   // sorted axis, matching normalized squared distance and lower tie break.
   const nearest=(axis,x)=>axis.reduce((best,v,i)=>abs(v-x)<abs(axis[best]-x)?i:best,0);
   const i=nearest(fa,f),j=nearest(sa,s);
   return cell(i,j);
  }
  if(!['INTERPOLATE','BILINEAR_INTERPOLATION'].includes(p)||Math.min(fl,fh,sl,sh)<0)throw Error('Outside chart');
  const fd=fa[fh]-fa[fl]||1n,sd=sa[sh]-sa[sl]||1n,fx=f-fa[fl],sx=s-sa[sl];
  const low=cell(fl,sl)*(sd-sx)+cell(fl,sh)*sx,high=cell(fh,sl)*(sd-sx)+cell(fh,sh)*sx;
  return round(low*(fd-fx)+high*fx,fd*sd);
 }
 // Input validation is separate from pricing; never reinterpret an existing bill.
 // A multi-point published axis defines the allowed range. For fixed/single-point
 // nearest charts use the existing quality bands, not an invented litre limit.
 function qualityIssues(bundle,args,basis){
  const day=args.collection_date||args.dispatch_date||args.date||args.day,purpose=args.purpose||'PURCHASE';
  const chart=bundle?.charts?.find(c=>c.purpose===purpose&&c.milk_type===args.milk_type&&day>=bundle.valid_from&&day<=bundle.valid_until&&day>=c.effective_from&&(!c.effective_to||day<=c.effective_to)&&(basis===undefined||Number(basis?.chart_id)===Number(c.id)));
  const issues={};
  for(const [key,fallback,limit] of [['fat',[2,10],15],['snf',[6,12],20]]){
   const value=args[key],number=Number(value),axis=(key==='fat'&&chart?.chart_type!=='FIXED_RATE'?chart?.fats:key==='snf'&&chart?.chart_type==='FAT_SNF_MATRIX'?chart?.snfs:null)||[];
   const bounds=axis.length>1?[Number(axis[0])/10000,Number(axis.at(-1))/10000]:axis.length===1&&['EXACT_MATCH','INTERPOLATE','BILINEAR_INTERPOLATION'].includes(chart.match_policy)?[Number(axis[0])/10000,Number(axis[0])/10000]:fallback;
   // A configured single-point nearest rate may itself be outside the advisory band.
   if(axis.length===1){bounds[0]=Math.min(bounds[0],Number(axis[0])/10000);bounds[1]=Math.max(bounds[1],Number(axis[0])/10000);}
   if(value==null||String(value).trim()===''||!Number.isFinite(number)||number<=0||number>limit||number<bounds[0]||number>bounds[1])issues[key]=bounds;
  }
  if(chart&&!Object.keys(issues).length){try{rate(chart,args.fat,args.snf);}catch{issues[chart.chart_type==='FAT_ONLY'?'fat':'snf']='chart';}}
  return issues;
 }
 function qualityMessage(issues,english=false){
  return Object.entries(issues).map(([k,v])=>k.toUpperCase()+' '+(Array.isArray(v)?(english?'allowed ':'मान्य ')+v.map(n=>n.toFixed(1)).join('–'):(english?'not in rate chart':'दरपत्रकात नाही'))).join(' · ');
 }
 function markQuality(fields,issues,english=false){
  for(const key of ['fat','snf']){const el=fields[key];if(!el)continue;const invalid=!!issues[key]&&String(el.value??'').trim()!=='';
   el.classList?.toggle('v515-invalid',invalid);el.setAttribute?.('aria-invalid',String(invalid));
   el.setCustomValidity?.(invalid?qualityMessage({[key]:issues[key]},english):'');
  }
  return !Object.keys(issues).length;
 }
 function shiftFor(date=new Date()){return Number(new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',hour:'2-digit',hourCycle:'h23'}).format(date))<14?'morning':'evening';}
 function quote(bundle,args,basis){
  try{
   if(!bundle||bundle.schema!==1||!bundle.rules)return null;
   const day=args.collection_date||args.dispatch_date||args.date||args.day,purpose=args.purpose||'PURCHASE';
   if(day<bundle.valid_from||day>bundle.valid_until||!/^\d{4}-\d{2}-\d{2}$/.test(day||''))return null;
   const chart=bundle.charts.find(c=>c.purpose===purpose&&c.milk_type===args.milk_type);
   if(!chart||day<chart.effective_from||(chart.effective_to&&day>chart.effective_to))return null;
   if(basis!==undefined&&(!basis||Number(basis.chart_id)!==Number(chart.id)))return null;
   const qty=tick(args.quantity??args.litres);if(qty<=0n)return null;
   let adjustment=0,withheld=0;
   if(purpose==='PURCHASE'){
    const intervals=bundle.rules[String(args.farmer_id)];
    if(!intervals)return null;
    if(basis){({adjustment,withheld}=basis);}
    else if(args.milk_type==='cow'){const item=intervals.filter(r=>r[0]<=day).at(-1);if(!item)return null;[,adjustment,withheld]=item;}
    if(adjustment==null||withheld==null)return null;
   }
   const r=rate(chart,args.fat,args.snf)+BigInt(adjustment),a=round(r*qty,1000000n),held=round(BigInt(withheld)*qty,1000000n);
   if(r<0n||held>a)return null;
   return {chart_id:chart.id,chart_version:chart.version,rate_per_litre:decimal(r,4),amount:decimal(a,2),local:true,as_of:bundle.as_of};
  }catch(_){return null;}
 }
 function open(){
  return new Promise((resolve,reject)=>{
   if(!root?.indexedDB)return reject(Error('No IndexedDB'));
   const r=root.indexedDB.open(DB,1);
   r.onupgradeneeded=()=>r.result.createObjectStore('bundles',{keyPath:'scope'});
   r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);r.onblocked=()=>reject(Error('Cache blocked'));
  });
 }
 async function read(scope){
  const db=await open();
  try{return await new Promise((resolve,reject)=>{const r=db.transaction('bundles').objectStore('bundles').get(scope);r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});}
  finally{db.close();}
 }
 async function store(scope,bundle){
  const size=bundle?new TextEncoder().encode(JSON.stringify(bundle)).length:0;
  if(size>MAX)throw Error('Rate cache too large');
  const db=await open();
  try{await new Promise((resolve,reject)=>{
   const tx=db.transaction('bundles','readwrite'),os=tx.objectStore('bundles');tx.oncomplete=resolve;tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error);
   if(!bundle){os.delete(scope);return;}
   const r=os.getAll();r.onsuccess=()=>{
    // Keep at most 2 MiB of payload across *all* account scopes on the device.
    let remaining=MAX-size;
    for(const row of r.result.filter(x=>x.scope!==scope).sort((a,b)=>b.savedAt-a.savedAt)){
     if(row.size<=remaining)remaining-=row.size;else os.delete(row.scope);
    }
    os.put({scope,bundle,size,savedAt:Date.now()});
   };
  });}finally{db.close();}
 }
 function createClient({scope,get}){
  let key='',bundle=null,savedAt=0,loading=null,epoch=0,retryAt=0,refreshAgain=false;
  function sync(){const k=scope()||'';if(k!==key){key=k;bundle=null;savedAt=0;loading=null;epoch++;retryAt=0;refreshAgain=false;}return k;}
  function current(){sync();return bundle;}
  function refresh(force=false){
   const k=sync();if(!k)return Promise.resolve(null);
   if(loading){if(force)refreshAgain=true;return loading;}
   if(!force&&(Date.now()<retryAt||bundle&&Date.now()-savedAt<TTL&&bundle.as_of===today()))return Promise.resolve(bundle);
   const revision=epoch,valid=()=>sync()===k&&epoch===revision;
   const task=(async()=>{
    if(!bundle){try{const cached=await read(k);if(!valid())return null;if(cached){bundle=cached.bundle;savedAt=cached.savedAt;}}catch{}}
    if(!valid())return null;
    if(root?.navigator?.onLine===false){retryAt=Date.now()+TTL;return bundle;}
    if(!force&&bundle&&Date.now()-savedAt<TTL&&bundle.as_of===today())return bundle;
    try{
     const value=await get();if(!valid())return null;
     if(value?.schema!==1||!Array.isArray(value.charts)||new TextEncoder().encode(JSON.stringify(value)).length>MAX)throw Error('Invalid current pricing bundle');
     // If a publication arrived while this fetch was in flight, do not persist
     // the response as fresh: a second coalesced read gets the new chart.
     if(!refreshAgain){bundle=value;savedAt=Date.now();retryAt=0;await store(k,value).catch(()=>{});}
    }catch(e){
     if(valid()){retryAt=Date.now()+TTL;
      if([401,403,413].includes(e.status)){bundle=null;savedAt=0;await store(k,null).catch(()=>{});}
     }
    }
    return valid()?bundle:null;
   })();
   loading=task;task.finally(()=>{if(loading===task){loading=null;if(refreshAgain){refreshAgain=false;void refresh(true);}}});return task;
  }
  return {current,refresh,quote:(args,basis)=>quote(current(),args,basis),clear:()=>{bundle=null;savedAt=0;key='';loading=null;epoch++;retryAt=0;refreshAgain=false;}};
 }
 const api={createClient,quote,rate,today,qualityIssues,qualityMessage,markQuality,shiftFor};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 if(root)root.DairyAIOfflinePricing=api;
})(typeof window!=='undefined'?window:null);
