/* Farmer installs from a verified private link, with no PIN or typed code. */
(()=>{
 'use strict';
 const invite=new URLSearchParams((location.hash||'').slice(1)).get('invite')||new URLSearchParams(location.search).get('invite')||'';
 if(invite&&location.pathname==='/onboarding/join.html'){location.replace('/farmer/activate?invite=1#invite='+encodeURIComponent(invite));return}
 if((!invite||invite==='1')&&location.pathname==='/farmer/activate'){location.replace('/farmer/');return}
 if(!invite){document.getElementById('welcome').textContent='डेअरीकडून आलेली वैयक्तिक लिंक उघडा.';return}
 void window.DairyAIActivation.invitation('farmer',invite);
})();
