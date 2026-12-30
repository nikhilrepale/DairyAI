/* v459: role-scoped session transport. No PIN or refresh credential in JS storage.
 * Access JWT is kept in the existing sessionStorage slots for compatibility.
 * The in-memory bearer can rotate without invalidating an in-flight register. */
(function(root){
 'use strict';
 const role=()=>{const p=root.location.pathname;return p.startsWith('/collector/')||p.endsWith('/collector.html')?'collector':p.startsWith('/farmer/')||p.endsWith('/farmer.html')?'farmer':'owner'};
 const accountRole=role();
 if(accountRole==='farmer')return; // Farmers use the verified invitation refresh cookie.
 const keys={owner:['dairyai_token','dairyai-v3-token'],collector:['dairyai-collector-token'],farmer:['dairyai-farmer-token']};
 const slot=keys[accountRole],activityKey='dairyai-activity-v459-'+accountRole,blockedKey='dairyai-locked-v459-'+accountRole;
 const IDLE=30*60*1000;
 const nativeFetch=root.fetch.bind(root);
 const read=(storage,k)=>{try{return storage.getItem(k)}catch{return null}};
 const write=(storage,k,v)=>{try{if(v==null)storage.removeItem(k);else storage.setItem(k,String(v))}catch{}};
 const claims=t=>{try{const b=t.split('.')[1].replace(/-/g,'+').replace(/_/g,'/');return JSON.parse(atob(b+'='.repeat((4-b.length%4)%4)))}catch{return null}};
 const sameAccount=(a,b)=>!!a&&!!b&&String(a.sub)===String(b.sub)&&String(a.dairy_id)===String(b.dairy_id);
 let current=read(sessionStorage,slot[0]), anchor=current, pending=null, lockPromise=null, last=Number(read(localStorage,activityKey)||0), revision=0;
 const direct=read(sessionStorage,'dairyai-direct-admin')==='1';
 const endpoint=()=>'/api/auth/device-session/'+accountRole;
 const isBlocked=()=>read(localStorage,blockedKey)==='1';
 function mark(token,{newLogin=false}={}){
   if(!claims(token))return;
   if(newLogin||!anchor){revision++;anchor=token;last=Date.now();write(localStorage,activityKey,last);write(localStorage,blockedKey,null)}
   current=token;for(const k of slot)write(sessionStorage,k,token);
 }
 function expiredIdle(){return !!last&&Date.now()-last>=IDLE}
 function clear(){
   revision++;current=null;anchor=null;last=0;pending=null;
   if(!direct){write(localStorage,blockedKey,'1');write(localStorage,activityKey,null)}for(const k of slot)write(sessionStorage,k,null);
 }
 async function logout(){clear();if(direct){root.close();root.location.replace('/platform-admin/');return}try{await nativeFetch(endpoint()+'/logout',{method:'POST',credentials:'same-origin',cache:'no-store',keepalive:true})}catch{}}
 async function json(path,body){
   const r=await nativeFetch(path,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store',signal:root.AbortSignal?.timeout?.(15000)});
   const out=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(Error(typeof out.detail==='string'?out.detail:'HTTP '+r.status),{status:r.status});return out;
 }
 async function renew(expected){
   if(isBlocked()||expiredIdle())throw Object.assign(Error('PIN required'),{status:401});
   if(pending)return pending;
   const epoch=revision;
   const perform=async()=>{
     let result;
     for(let i=0;i<3;i++){
       try{result=await json(endpoint()+'/refresh',{});break}
       catch(e){if(e.status!==409||i===2)throw e;await new Promise(r=>setTimeout(r,300))}
     }
     if(epoch!==revision||isBlocked())throw Object.assign(Error('Session changed'),{status:401});
     if(expected&&!sameAccount(claims(expected),claims(result.access_token)))throw Object.assign(Error('Account changed'),{status:401});
     if((accountRole==='owner'&&!['OWNER','MANAGER','OPERATOR'].includes(result.role))||(accountRole!=='owner'&&result.role!==accountRole.toUpperCase()))throw Object.assign(Error('Wrong account'),{status:401});
     mark(result.access_token);return result.access_token;
   };
   const job=root.navigator.locks?.request?root.navigator.locks.request('dairyai-session-'+accountRole,perform):perform();
   pending=job;try{return await job}finally{if(pending===job)pending=null}
 }
 async function resume(){
   if(direct)return claims(read(sessionStorage,slot[0]))?.platform_actor?read(sessionStorage,slot[0]):null;
   if(isBlocked()||expiredIdle()){clear();return null}
   const token=read(sessionStorage,slot[0]);
   if(token){if(!current||!sameAccount(claims(current),claims(token)))mark(token,{newLogin:true});else current=token;if(!last&&claims(token)?.sid){last=Date.now();write(localStorage,activityKey,last)}return token}
   // A recently suspended/killed PWA may lose sessionStorage. A valid HttpOnly
   // cookie can rehydrate it, but a fresh or locked app always requires PIN.
   if((!last&&accountRole!=='collector')||navigator.onLine===false)return null;
   try{return await renew(null)}catch(e){if(e.status===401||e.status===403)clear();return null}
 }
 function lock(){
   if(lockPromise)return lockPromise;
   const old=anchor||current;
   if(!old||!root.document.body)return Promise.reject(Object.assign(Error('PIN required'),{status:401}));
   write(localStorage,blockedKey,'1');
   const gate=document.createElement('div');gate.className='d459-lock-screen';gate.setAttribute('role','dialog');gate.setAttribute('aria-modal','true');
   gate.innerHTML='<section class="d459-auth-card"><img alt="" src="/icons/'+accountRole+'-192.png" width="64" height="64"><h2>तुमचा PIN टाका</h2><form><input type="password" inputmode="numeric" autocomplete="current-password" aria-label="PIN" required maxlength="6" pattern="[0-9]{4}|[0-9]{6}"><button type="submit">लॉगिन करा</button><p role="alert" hidden></p></form><button type="button" class="d459-link">PIN विसरलात?</button></section>';
   const content=[...document.body.children];const prev=content.map(n=>[n,n.inert]);content.forEach(n=>n.inert=true);
   document.body.append(gate);const input=gate.querySelector('input'),form=gate.querySelector('form'),submit=form.querySelector('button'),error=form.querySelector('p');input.focus();
   lockPromise=new Promise((resolve,reject)=>{
     const close=()=>{gate.remove();prev.forEach(([n,v])=>n.inert=v);lockPromise=null};
     form.onsubmit=async e=>{e.preventDefault();if(submit.disabled)return;submit.disabled=true;error.hidden=true;
       try{const result=await json('/api/auth/device-pin-login',{role:accountRole,pin:input.value});
         if(!sameAccount(claims(old),claims(result.access_token))){await logout();throw Error('खाते बदलले आहे. पुन्हा ॲप उघडा.')}
         // Keep the original identity anchor so existing field values and the
         // current register remain intact, even though the session ID changed.
         revision++;current=result.access_token;last=Date.now();write(localStorage,activityKey,last);write(localStorage,blockedKey,null);
         for(const k of slot)write(sessionStorage,k,current);input.value='';close();resolve(current);
       }catch(e){error.textContent=e.status===429?'खूप प्रयत्न झाले. थोड्या वेळाने प्रयत्न करा.':e.status===401?'PIN चुकीचा आहे. पुन्हा टाका.':e.message;error.hidden=false;input.value='';input.focus()}finally{submit.disabled=false}};
     gate.querySelector('.d459-link').onclick=async()=>{await logout();close();reject(Object.assign(Error('PIN required'),{status:401}));location.replace('/'+accountRole+'/')};
   });
   return lockPromise;
 }
 // Respect the role and identity of each caller. Never attach the access token
 // to third-party URLs or to platform-admin endpoints; retry only 401 once.
 root.fetch=async function(input,options){
   const url=typeof input==='string'?input:input?.url;
   const path=url?new URL(url,root.location.href):null;
   const headers=new Headers(options?.headers||{});
   const authorization=headers.get('Authorization');
   if(!path||path.origin!==root.location.origin||!path.pathname.startsWith('/api/')||path.pathname.startsWith('/api/platform')||!authorization?.startsWith('Bearer ')||!options)
     return nativeFetch(input,options);
   const supplied=authorization.slice(7),identity=claims(supplied);
   if(!identity||!identity.sid)return nativeFetch(input,options);
   // Explicit login/dairy switches can update the app's token slots.
   if(!anchor||!sameAccount(identity,claims(anchor))){if(read(sessionStorage,slot[0])!==supplied&&(!slot[1]||read(sessionStorage,slot[1])!==supplied))return nativeFetch(input,options);mark(supplied,{newLogin:true})}
   if(supplied!==anchor&&supplied!==current&&claims(anchor)?.sid!==identity.sid&&claims(current)?.sid!==identity.sid)
     return nativeFetch(input,options);
   if(isBlocked()||expiredIdle())await lock();
   let token=current||supplied;
   if(Number(claims(token)?.exp||0)*1000-Date.now()<30000){
     try{token=await renew(token)}catch(e){if(e.status===401||e.status===403)token=await lock();else throw e}
   }
   const send=t=>{if(options.signal?.aborted)throw new DOMException('Aborted','AbortError');headers.set('Authorization','Bearer '+t);return nativeFetch(input,{...options,headers})};
   let response=await send(token);
   if(response.status===401&&!options.signal?.aborted){
     try{const next=current!==token?current:await renew(token);response=await send(next)}
     catch(e){if(e.status===401||e.status===403){const unlocked=await lock();response=await send(unlocked)}else throw e}
   }
   return response;
 };
 function touch(event){
   if(!current||!claims(current)?.sid||lockPromise)return;
   if(isBlocked()||expiredIdle()){event?.preventDefault?.();event?.stopImmediatePropagation?.();void lock().catch(()=>{});return}
   const instant=Date.now();if(instant-last>1000){last=instant;write(localStorage,activityKey,last)}
 }
 for(const e of ['pointerdown','keydown','touchstart','input'])document.addEventListener(e,touch,{capture:true,passive:false});
 document.addEventListener('visibilitychange',()=>{if(!document.hidden&&current&&claims(current)?.sid&&(isBlocked()||expiredIdle()))void lock().catch(()=>{})});
 root.addEventListener('storage',e=>{if(direct)return;if(e.key===activityKey&&e.newValue)last=Math.max(last,Number(e.newValue)||0);if(e.key===blockedKey&&e.newValue==='1'&&current&&!document.hidden&&!lockPromise)void lock().catch(()=>{})});
 setInterval(()=>{if(!document.hidden&&navigator.onLine&&current&&claims(current)?.sid&&!isBlocked()&&!expiredIdle()&&Date.now()-last<10*60*1000&&Number(claims(current).exp)*1000-Date.now()<90000)void renew(current).catch(()=>{})},60000);
 if(direct){const leave=()=>{for(const k of slot)write(sessionStorage,k,null);root.close();root.location.replace('/platform-admin/');};const mount=()=>{const b=document.createElement('button');b.type='button';b.textContent='Admin ↗';b.setAttribute('aria-label','Return to admin');b.style.cssText='position:fixed;right:8px;bottom:80px;z-index:9000;border:1px solid #bdd2c4;border-radius:4px;background:#eef6f0;color:#174b37;padding:8px;font-size:12px';b.onclick=leave;document.body.append(b);};if(document.body)mount();else document.addEventListener('DOMContentLoaded',mount,{once:true});}
 root.DairyAISession=Object.freeze({role:accountRole,markLogin:t=>{const c=claims(t);if(c&&((accountRole==='farmer'&&c.role==='FARMER')||(accountRole==='collector'&&c.role==='COLLECTOR')||(accountRole==='owner'&&['OWNER','MANAGER','OPERATOR'].includes(c.role))))mark(t,{newLogin:true})},resume,renew,logout,clear,claims});
})(window);
