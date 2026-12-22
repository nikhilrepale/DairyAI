/* Staff invite stays in the fragment; only the one-time handoff may cross apps. */
(async()=>{
 'use strict';
 const invite=new URLSearchParams(location.hash.slice(1)).get('invite')||'';
 let role=location.pathname.startsWith('/collector/')?'collector':location.pathname.startsWith('/owner/')?'owner':null;
 if(!invite&&role==='collector'){location.replace('/collector/');return}
 if(!invite){document.getElementById('staffWelcome').textContent='योग्य WhatsApp निमंत्रण लिंक उघडा.';return}
 if(!role){
   try{const info=await window.DairyAIActivation.api('/api/staff-activation/info',{invite});role=info.role==='COLLECTOR'?'collector':'owner';
       location.replace('/'+role+'/activate?invite=1#invite='+encodeURIComponent(invite));return}
   catch{document.getElementById('staffWelcome').textContent='ही लिंक वैध नाही. नवीन लिंक मागा.';return}
 }
 await window.DairyAIActivation.invitation(role,invite);
})();
