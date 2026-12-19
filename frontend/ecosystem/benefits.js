/* Public and farmer calculators: no network, storage or account data. */
(function(root){
 const number=v=>Math.max(0,Number(v)||0), money=v=>new Intl.NumberFormat('en-IN',{maximumFractionDigits:2}).format(v);
 function owner(x){const f=number(x.farmers), adoption=Math.min(100,number(x.digital))/100, sheets=Math.ceil(f/2)*36, paper=number(x.paper)/500, ink=number(x.ink), volume=f*number(x.messages)*365, printing=sheets*(paper+ink), other=number(x.extra)*12*(paper+ink), messaging=volume*number(x.rate), repair=number(x.repair), repairSaved=repair*Math.min(100,number(x.repairPct))/100, api=(volume*(number(x.apiRate)+number(x.markup))+12*number(x.provider))* (1+number(x.tax)/100);return {sheets,volume,paperCost:sheets*paper,inkCost:sheets*ink,printing,other,messaging,repair,repairSaved,printSaved:(printing+other)*adoption,messageSaved:messaging*adoption,api,hours:f*2*number(x.seconds)*365/3600,minutes:f*2*number(x.seconds)/60,covered:(printing+other+messaging)*adoption+repairSaved>=12*number(x.fee)};}
 function farmer(ml,rate,days){const litres=number(ml)/1000*number(days);return {litres,amount:litres*number(rate)};}
 const defaults={farmers:250,paper:320,ink:.5,extra:50,repair:3000,repairPct:50,messages:2,rate:.1,digital:80,seconds:5,fee:300,apiRate:.115,markup:0,provider:0,tax:18};
 const fields=[['paper','५०० कागदांची किंमत (₹)'],['ink','प्रति पान शाई (₹)'],['extra','इतर छपाई पाने / महिना'],['repair','वार्षिक संगणक खर्च (₹)'],['repairPct','टाळता येणारा संगणक खर्च (%)'],['messages','दररोज प्रति शेतकरी सशुल्क संदेश'],['rate','प्रति सशुल्क संदेश (₹)'],['digital','डिजिटल वापर (%)'],['seconds','दुबार नोंदीचे सेकंद'],['fee','मासिक मालक शुल्क (₹)'],['apiRate','उदाहरणार्थ API दर (₹)'],['markup','प्रदाता अतिरिक्त प्रति संदेश (₹)'],['provider','प्रदाता मासिक शुल्क (₹)'],['tax','कर (%)']];
 function mountOwner(el){
  if(!el||el.dataset.ready)return;el.dataset.ready='1';
  const configured=el.dataset.ownerFee;
  const initial={...defaults,fee:configured===undefined?defaults.fee:number(configured)};
  const rs=v=>'₹'+money(v), rounded=v=>'₹'+money(Math.round(v));
  el.innerHTML=`<h2>आपली अंदाजित बचत</h2><label>शेतकऱ्यांची संख्या <strong data-count></strong><input name="farmers" type="range" min="25" max="1000" step="25" value="250"></label>
   <div data-results aria-live="polite"></div><details class="benefit-details"><summary>खर्च कसा मोजला?</summary><div data-costs></div><details><summary>API प्रदात्याचा उदाहरणार्थ खर्च</summary><div data-api-cost></div></details></details>
   <details class="benefit-details"><summary>आपल्या खर्चानुसार आकडे बदला</summary><div class="benefit-fields">${fields.filter(([k])=>configured===undefined||k!=='fee').map(([k,l])=>`<label>${l}<input name="${k}" type="number" min="0" step="any" value="${initial[k]}"></label>`).join('')}</div></details>
   <p class="benefit-note" data-assumptions></p>`;
  const row=(label,value)=>`<div class="benefit-line"><span>${label}</span><b>${value}</b></div>`;
  const render=()=>{
   const x={...initial};el.querySelectorAll('input').forEach(i=>x[i.name]=i.value);
   const r=owner(x), gross=r.printSaved+r.messageSaved+r.repairSaved, net=gross-12*number(x.fee);
   el.querySelector('[data-count]').textContent=money(number(x.farmers));
   el.querySelector('[data-results]').innerHTML=`<div class="benefit-breakdown">${row('कागद व शाई',rounded(r.printSaved/12))}${row('सशुल्क संदेश',rounded(r.messageSaved/12))}${row('संगणक देखभाल',rounded(r.repairSaved/12))}</div><div class="benefit-net"><span>${net>=0?'शुल्क वजा करून अंदाजित बचत':'शुल्क वजा केल्यावर अतिरिक्त खर्च'}</span><strong>${rounded(Math.abs(net)/12)} / महिना</strong><small>${rounded(Math.abs(net))} / वर्ष</small></div><p class="benefit-time">दुबार नोंदी टाळल्यास अंदाजे ${money(r.minutes)} मिनिटे / दिवस</p>`;
   el.querySelector('[data-costs]').innerHTML=`<h3>सध्याचा वार्षिक खर्च</h3>${row(`कागद (${money(r.sheets)} पाने × ${rs(number(x.paper)/500)})`,rs(r.paperCost))}${row(`शाई (प्रति पान ${rs(number(x.ink))})`,rs(r.inkCost))}${row(`इतर छपाई (${money(number(x.extra)*12)} पाने)`,rs(r.other))}${row(`संदेश (${money(r.volume)} × ${rs(number(x.rate))})`,rs(r.messaging))}${row('संगणक देखभाल',rs(r.repair))}<p class="benefit-note">५०,००० संदेश = ₹५,००० (एका डेअरीचे उदाहरण). ५०० कागदांची किंमत ${rs(number(x.paper))}.</p><h3>वार्षिक अंदाजित बचत</h3>${row('कागद व शाई',rs(r.printSaved))}${row('संदेश',rs(r.messageSaved))}${row('देखभाल',rs(r.repairSaved))}${row('एकूण बचत',rs(gross))}${row('DairyAI मालक शुल्क','−'+rs(12*number(x.fee)))}${row(net>=0?'निव्वळ बचत':'अतिरिक्त खर्च',rs(Math.abs(net)))}`;
   el.querySelector('[data-api-cost]').innerHTML=`<p>${money(r.volume)} संदेश × (${rs(number(x.apiRate))} + ${rs(number(x.markup))}) + मासिक शुल्क ${rs(number(x.provider))} × १२; कर ${money(number(x.tax))}%.</p><strong>${rs(r.api)} / वर्ष</strong><p class="benefit-note">हा संपादनयोग्य नमुना दर आहे, प्रदात्याची ऑफर नाही. ॲप सूचना WhatsApp नाहीत; इंटरनेट व सूचना परवानगी आवश्यक.</p>`;
   el.querySelector('[data-assumptions]').textContent=`दरमहा अंदाज · ${money(Math.min(100,number(x.digital)))}% डिजिटल वापर · वर्षाला ३६ बिले, दोन बिले/पान, ३६५ दिवस. शेतकऱ्यांचे स्वतंत्र शुल्क यात नाही. सशुल्क संदेश नसल्यास संख्या शून्य करा. प्रत्यक्ष बचतीची हमी नाही.`;
  };
  el.addEventListener('input',render);render();
 }
 function mountFarmer(el){if(!el||el.dataset.ready)return;el.dataset.ready='1';el.innerHTML=`<h2>प्रत्येक थेंबाचा स्पष्ट हिशोब</h2><label>दररोज संभाव्य फरक (मि.ली.) <output></output><input type="range" min="0" max="500" step="25" value="100"></label><label>दूध दर (₹/लि.) <output></output><input type="range" min="25" max="80" value="40"></label><label>दूध देण्याचे दिवस <output></output><input type="range" min="1" max="365" value="365"></label><div class="benefit-net" aria-live="polite" data-result></div><small>हा संभाव्य फरक आहे, हमखास बचत नाही. मोजणी उपकरणांची अचूकता स्वतंत्र आहे.</small>`;
  const render=()=>{const values=[...el.querySelectorAll('input')].map(i=>Number(i.value));el.querySelectorAll('output').forEach((o,i)=>o.textContent=money(values[i]));const r=farmer(...values);el.querySelector('[data-result]').innerHTML=`<span>संभाव्य आर्थिक फरक</span><strong>₹${money(r.amount)} / ${money(values[2])} दिवस</strong><small>${money(r.litres)} लिटर दूध</small>`;};el.addEventListener('input',render);render();
 }
 function mountReferralTabs(doc){
  const tabs=[...doc.querySelectorAll('[data-ref-tab]')], panels=[...doc.querySelectorAll('[data-ref-panel]')];
  if(!tabs.length)return;
  const select=role=>{tabs.forEach(tab=>tab.setAttribute('aria-pressed',String(tab.dataset.refTab===role)));panels.forEach(panel=>panel.hidden=panel.dataset.refPanel!==role);};
  tabs.forEach(tab=>tab.addEventListener('click',()=>select(tab.dataset.refTab)));
  select('owner');
 }
 root.DairyAIBenefits={owner,farmer,mountOwner,mountFarmer,mountReferralTabs};if(typeof document!=='undefined'){const init=()=>{mountReferralTabs(document);mountOwner(document.querySelector('[data-owner-benefits]'));mountFarmer(document.querySelector('[data-public-farmer-benefits]'));};if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();}
})(typeof window==='undefined'?globalThis:window);
