/* Farmer installs from a verified private link, with no PIN or typed code. */
(()=>{
 'use strict';
 const invite=new URLSearchParams(location.search).get('invite')||'';
 if(invite&&location.pathname==='/onboarding/join.html'){location.replace('/farmer/activate?invite='+encodeURIComponent(invite));return}
 if(!invite){document.getElementById('welcome').textContent='डेअरीकडून आलेली वैयक्तिक लिंक उघडा.';return}
 void window.DairyAIActivation.invitation('farmer',invite);
})();
