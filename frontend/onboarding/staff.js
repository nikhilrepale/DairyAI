/* WhatsApp invite token stays in memory only. No PIN, code or token in logs. */
(()=>{'use strict';
 const $=id=>document.getElementById(id);
 const raw=new URLSearchParams(location.hash.slice(1));
 const invite=raw.get('invite')||'';
 let activationRole='';
 if(location.hash)history.replaceState(null,'',location.pathname);
 const fields=['staffPin','staffPinConfirm'];
 function clearErrors(){
   $('staffError').hidden=true;$('staffError').textContent='';
   fields.forEach(id=>$(id).removeAttribute('aria-invalid'));
 }
 function fail(message,fieldIds=[]){
   $('staffError').hidden=false;$('staffError').textContent=message;
   fieldIds.forEach(id=>$(id).setAttribute('aria-invalid','true'));
   if(fieldIds.length)$(fieldIds[0]).focus();
 }
 async function api(path,body){
   let response;
   const controller=new AbortController();const deadline=setTimeout(()=>controller.abort(),15000);
   try{response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},
     body:JSON.stringify(body),cache:'no-store',signal:controller.signal});}
   catch(error){const err=Error(error.name==='AbortError'?
     'सर्व्हरने १५ सेकंदांत प्रतिसाद दिला नाही. नेटवर्क किंवा backend तपासा.':
     'सर्व्हरशी संपर्क होत नाही. इंटरनेट किंवा HTTPS लिंक तपासा.');err.status=0;throw err;}
   finally{clearTimeout(deadline);}
   const out=await response.json().catch(()=>({detail:'HTTP '+response.status}));
   if(!response.ok){const err=Error(typeof out.detail==='string'?out.detail:'HTTP '+response.status);
     err.status=response.status;err.requestId=response.headers.get('x-request-id')||out.request_id||'';throw err;}
   return out;
 }
 async function start(){
   if(!invite||invite.length<40){$('staffWelcome').textContent='निमंत्रण उपलब्ध नाही';fail('योग्य WhatsApp निमंत्रण लिंक उघडा.');return;}
   try{const result=await api('/api/staff-activation/info',{invite});
     activationRole=result.role;
     const rolePath=activationRole==='OWNER'?'owner':'collector';
     // Legacy private URLs (and wrong-role URLs) retain their fragment while routing
     // to the correct installable scope. Do not redeem the one-use token here.
     if(location.pathname!=='/'+rolePath+'/activate'&&typeof location.replace==='function'){
       location.replace('/'+rolePath+'/activate?invite=1#invite='+encodeURIComponent(invite));return;
     }
     window.DairyAIInstall?.activationReady(rolePath);
     if(activationRole==='OWNER'){
       $('staffPinLabel').textContent='नवीन ४ अंकी PIN';
       $('staffPin').setAttribute('maxlength','4');
       $('staffPin').setAttribute('pattern','[0-9]{4}');
       $('staffPinConfirm').setAttribute('maxlength','4');
       $('staffPinConfirm').setAttribute('pattern','[0-9]{4}');
     }
     $('staffWelcome').textContent='नमस्कार '+result.name;
     $('staffDairy').textContent=result.dairy_name+' · '+(result.role==='OWNER'?'डेअरी मालक':'दूध संकलक');
     $('staffActivateForm').hidden=false;
   }catch(error){$('staffWelcome').textContent='निमंत्रण सक्रिय नाही';
     fail(error.status===410?'ही लिंक वापरली गेली आहे किंवा २४ तासांची मुदत संपली आहे. प्रशासकाकडून नवीन WhatsApp लिंक मागा.':error.message);}
 }
 fields.forEach(id=>$(id).addEventListener('input',clearErrors));
 $('staffActivateForm').addEventListener('submit',async event=>{
   event.preventDefault();clearErrors();
   const button=$('staffSubmit');if(button.disabled)return;
   const pin=$('staffPin').value,confirm_pin=$('staffPinConfirm').value;
   if(activationRole==='OWNER'&&!/^[0-9]{4}$/.test(pin))return fail('डेअरी मालकाचा PIN नेमका ४ अंकांचा असावा.',['staffPin']);
   if(activationRole!=='OWNER'&&!/^(?:\d{4}|\d{6})$/.test(pin))return fail('PIN फक्त ४ किंवा ६ अंकांचा असावा.',['staffPin']);
   if(pin!==confirm_pin)return fail('पुन्हा टाकलेला PIN जुळत नाही.',['staffPinConfirm']);
   button.disabled=true;button.textContent='खाते सक्रिय करत आहे…';
   try{const result=await api('/api/staff-activation/activate',{invite,pin,confirm_pin});
     // The private invitation has authenticated this account for initial PIN
     // setup. Remember only the account identity, never its PIN or invite token.
     const role=result.role==='COLLECTOR'?'collector':'owner';
     const remembered=window.DairyAIRememberedLogin?.remember(role,{
       identifier:result.phone,dairy_code:result.dairy_code,
       dairy_name:result.dairy_name,display_name:result.name
     });
     $('staffActivateForm').reset();$('staffActivateForm').hidden=true;
     $('staffWelcome').textContent='तुमचे खाते तयार आहे';$('staffDone').hidden=false;
     const destination=new URL(result.login_url,location.origin);
     const identity=window.DairyAIRememberedLogin?.handoff(role,{
       identifier:result.phone,dairy_code:result.dairy_code,
       dairy_name:result.dairy_name,display_name:result.name
     });
     if(identity)destination.hash=identity;
     destination.searchParams.set('welcome','1');
     const link=$('staffLoginLink');link.href=destination.pathname+destination.search+destination.hash;
     link.textContent=result.role==='OWNER'?'डेअरी मालक अ‍ॅप उघडा':'दूध संकलक अ‍ॅप उघडा';
     destination.searchParams.delete('welcome');destination.searchParams.set('install','1');
     $('staffInstallLink').href=destination.pathname+destination.search+destination.hash;
     if(!remembered){const note=$('staffRememberWarning');if(note){note.hidden=false;note.textContent='या ब्राउझरमध्ये खाते लक्षात ठेवता आले नाही. Chrome/Edge मध्ये लिंक उघडून PIN सक्रिय करा; आवश्यक असल्यास नवीन WhatsApp लिंक मागा.';}}
   }catch(error){
     const reference=error.requestId?' · Ref '+error.requestId:'';
     if(error.status===401)fail('ही खासगी निमंत्रण लिंक वैध नाही. नवीन लिंक मागा.'+reference);
     else if(error.status===410)fail('ही लिंक वापरली गेली आहे किंवा मुदत संपली आहे. प्रशासकाकडून नवीन लिंक मागा.'+reference);
     else if(error.status===429)fail('खूप चुकीचे प्रयत्न झाले. प्रशासकाकडून नवीन लिंक मागा.'+reference);
     else if(error.status===422)fail('PIN किंवा भरलेली माहिती ग्राह्य नाही. सलग किंवा खूप सोपा PIN वापरू नका.'+reference,['staffPin']);
     else if(error.status===404)fail('सक्रियता API उपलब्ध नाही. backend चे नवीन version deploy करणे आवश्यक आहे.'+reference);
     else if(error.status>=500)fail('सर्व्हरवर त्रुटी आहे. प्रशासकाने migration आणि backend logs तपासावेत.'+reference);
     else fail(error.message+reference);
   }finally{button.disabled=false;button.textContent='✓ PIN तयार करा आणि खाते सक्रिय करा';}
 });
 start();
})();
