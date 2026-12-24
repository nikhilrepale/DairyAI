/* v489: separate configuration workspace; never touches entry/register handlers. */
(function(root){
'use strict';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const kinds={QUANTITY:'लिटर घट',RATE:'दूध दर / बक्षीस',ANAMAT:'अनामत',DEDUCTION:'कपात / शुल्क',CREDIT:'अतिरिक्त जमा',RESERVE:'राखीव रक्कम',RECOVERY:'बाकी वसुली'};
const operators={RATIO:'प्रति लिटर प्रमाण',PER_LITRE:'₹ प्रति लिटर',FIXED:'ठराविक ₹',PERCENT:'रक्कमेच्या %'};
const payouts={IMMEDIATE:'नियमित बिल',DEFERRED:'नंतर वाटप',NONE:'लागू नाही'};
const options=(items,selected)=>Object.entries(items).map(([k,v])=>`<option value="${esc(k)}" ${String(k)===String(selected)?'selected':''}>${esc(v)}</option>`).join('');
const select=(name,label,items,value)=>`<label>${label}<select name="${name}">${options(items,value)}</select></label>`;
const input=(name,label,value='',type='text',attrs='')=>`<label>${label}<input name="${name}" type="${type}" value="${esc(value)}" ${attrs}></label>`;
const check=(name,label,value)=>`<label class="br-check"><input type="checkbox" name="${name}" ${value?'checked':''}> ${label}</label>`;
const btn=(label,action,extra='')=>`<button type="button" data-br="${action}" ${extra}>${label}</button>`;
const obj=(rows,label='name')=>Object.fromEntries(rows.map(r=>[r.id,r[label]]));
const latest=(rows,day)=>{const m=new Map();for(const r of rows.filter(r=>r.status==='ACTIVE'&&(!day||r.effective_from<=day)).sort((a,b)=>a.effective_from.localeCompare(b.effective_from)||a.revision-b.revision))m.set(r.rule_key,r);return [...m.values()]};
const dates=(d,v)=>input('effective_from','लागू तारीख',v||d.open_start,'date',`min="${esc(d.open_start)}" required`);
const num=(name,label,v)=>input(name,label,v,'number','min="0" step="0.0001" autocomplete="off"');
const ruleTypeOptions=s=>({...(!s.assignment_required?{INHERIT:'डेअरीचा नियम'}:{}),EXEMPT:s.kind==='RATE'&&s.chart_basis==='GROSS'?'दरपत्रकाचा दर (नियम बंद)':'लागू नाही',...Object.fromEntries(Object.entries(s.variants||{}).map(([key,v])=>['type:'+key,v.name])),...(!Object.keys(s.variants||{}).length?{OVERRIDE:s.assignment_required?'लागू आहे':'वेगळा दर'}:{})});
const typeChoice=(s,o={})=>o.mode==='EXEMPT'?'EXEMPT':o.mode==='OVERRIDE'?(o.variant_key?'type:'+o.variant_key:'OVERRIDE'):s.assignment_required?'EXEMPT':'INHERIT';
const ruleAmountLabel=s=>s.kind==='QUANTITY'?'घट (लि.)':s.operator==='FIXED'?'रक्कम ₹':s.operator==='PERCENT'?'टक्के %':'दर ₹/लि.';
const multi=(name,label,rows,vals=[])=>`<label>${label}<select name="${name}" multiple size="${Math.min(4,Math.max(2,rows.length))}">${rows.map(r=>`<option value="${r.id}" ${vals.includes(r.id)?'selected':''}>${esc(r.code?r.code+' · '+r.name:r.name)}</option>`).join('')}</select><small>रिकामे = सर्व</small></label>`;
function formValues(f){return Object.fromEntries(new FormData(f))}
function error(host,e){const el=host.querySelector('[data-br-status]');if(el)el.textContent=e.message||String(e);}
function section(title,body){return `<section class="br-card"><h3>${title}</h3>${body}</section>`}
function billView(data){
const b=data.bill,l=root.DairyAIBillLayout;
return `<div class="br-receipt"><div class="br-receipt-head"><b>दूध बिल · नमुना</b><span>${esc(b.start)} – ${esc(b.end)}</span><small>${esc(data.chart_name)}</small></div>${l.payableSummary(b.bill_breakdown,b)}
<div class="br-grid br-summary"><div>मूळ दूध रक्कम<br><b>₹${l.number(data.original_amount)}</b></div><div>बदलानंतर देय<br><b>₹${l.number(b.payable)}</b></div></div>${l.milkTable(b.milk_lines,b.start,b.end)}
<p class="br-total">एकूण दूध <b>${esc(b.litres)} लि.</b></p>${Number(b.billable_litres)!==Number(b.litres)?`<p class="br-total">देय दूध <b>${esc(b.billable_litres)} लि.</b></p>`:''}${l.financeTable(b.bill_breakdown,b)}</div>${Number(data.owner_reserve)?`<p class="br-note">फक्त मालकासाठी · राखीव ₹${l.number(data.owner_reserve)} (शेतकऱ्याच्या नियमित बिलात दाखवले जात नाही)</p>`:''}`;
}
async function mount(host,{api,base='/api/v2/rules',admin=false,initialTab='rules'}){
 host.classList.add('br-workspace');host.innerHTML='<p>माहिती येत आहे…</p>';
 let d,selected=new Set(),tab=initialTab,editing=null,previewResult=null,previewSeq=0,previewTimer=null;
 const request=(path='',method='GET',body)=>api(base+path,method,body);
 try{d=await request()}catch(e){host.textContent=e.message;return}
 if(!host.isConnected)return;
 selected=new Set(latest(d.rules,d.open_start).filter(r=>r.definition.enabled).map(r=>r.id));
 const tabs={rules:'नियम',preview:'बिल नमुना',...(admin?{}:{accounts:'बाकी / वाटप'})};
 const render=()=>{if(!host.isConnected)return;host.innerHTML=`<nav class="br-tabs" aria-label="कपात नियम">${Object.entries(tabs).map(([key,label])=>btn(label,'tab:'+key,`aria-pressed="${tab===key}"`)).join('')}</nav><p data-br-status class="br-status" role="status"></p><div data-br-content></div>`;
 const content=host.querySelector('[data-br-content]');
 if(tab==='rules')renderRules(content);
 if(tab==='preview')renderPreview(content);
 if(tab==='farmers')renderGroups(content);
 if(tab==='accounts')void renderAccounts(content);
 if(tab==='settings')renderSettings(content);
 if(tab==='audit')void renderAudit(content);
 if(tab==='setup')renderSetup(content);
 if(tab==='types')renderTypes(content);
 };
 const refresh=async()=>{d=await request();render()};
 function renderRules(h){
 const active=latest(d.rules),drafts=d.rules.filter(r=>r.status==='DRAFT');
 if(editing){h.innerHTML='<div data-br-editor></div>';editor(h.firstElementChild,editing);return}
 h.innerHTML=section('डेअरीचे नियम',`<div class="br-actions br-top-actions">${btn('＋ नवीन नियम','new')}${!admin?btn('मूलभूत नियम निवडा','tab:setup'):''}</div>
 ${!admin?`<div class="br-basic-chips">${(d.ui?.basic||[]).map(k=>'<span>'+esc(d.basic_rules[k])+'</span>').join('')||'मूलभूत नियम निवडलेले नाहीत'}</div>`:''}
 ${active.map(card).join('')||'<p class="br-note">नवीन नियम जोडा किंवा आधीचे मूलभूत नियम निवडा.</p>'}
 ${drafts.length?'<h4>मंजुरी बाकी</h4>'+drafts.map(card).join(''):''}
 <details><summary>अधिक पर्याय</summary><div class="br-actions">${!admin?btn('बिल मांडणी व मदत','tab:settings')+btn('इतिहास','tab:audit')+(d.groups.length?btn('जुने शेतकरी गट','tab:farmers'):''):''}</div><details><summary>सर्व आवृत्त्या</summary>${d.rules.map(r=>`<p>${esc(r.definition.name)} · v${r.revision} · ${esc(r.effective_from)} · ${r.status==='ACTIVE'?'मंजूर':r.status==='DISCARDED'?'रद्द':'मसुदा'}</p>`).join('')||'—'}</details></details>`);
 }
 function card(r){const sp=r.definition;return `<div class="br-rule"><div><b>${esc(sp.name)}</b><small>${sp.assignment_required?'निवडक शेतकरी':'डेअरी नियम'} · ${esc(sp.amount)} · ${esc(operators[sp.operator])}</small>${Object.keys(sp.variants||{}).length?`<small>${Object.values(sp.variants).map(v=>esc(v.name)).join(' · ')}</small>`:''}</div><span class="br-tag ${r.status==='DRAFT'?'pending':''}">${r.status==='DRAFT'?'मसुदा':sp.enabled?(r.effective_from>d.today?'नियोजित':'सक्रिय'):'बंद'}</span><div class="br-actions">${btn('बदल','edit:'+r.id)}${btn('बिल पहा','pick:'+r.id)}${!admin&&r.status==='ACTIVE'&&sp.enabled&&sp.allow_override?btn('शेतकरी निवडा','types:'+r.id):''}${!admin&&r.status==='DRAFT'?btn('रद्द','discard:'+r.id):''}</div></div>`}
 function renderSetup(h){
 const basic=d.basic_rules||{},prefs=d.ui||{basic:[],mobile:[]},rules=latest(d.rules,d.today).filter(r=>r.definition.enabled);
 h.innerHTML=section('मूलभूत नियम निवडा',`<form data-br-form="workspace"><p class="br-note">डेअरीत वापरले जाणारे नियम निवडा. या निवडीने जुनी कपात किंवा बिलाची गणना बदलत नाही.</p>
 <div class="br-checklist">${Object.entries(basic).map(([k,v])=>`<label class="br-check"><input type="checkbox" name="basic" value="${esc(k)}" ${prefs.basic.includes(k)?'checked':''}>${esc(v)}</label>`).join('')}</div>
 <h4>मोबाईल शेतकरी यादी · जास्तीत जास्त ३</h4><div data-br-columns class="br-checklist"></div>
 <div class="br-basic-preview"><b>शेतकरी यादी · नमुना</b><div data-br-list-sample></div><b>शेतकरी माहिती · नमुना</b><div data-br-profile-sample></div></div>
 <button type="submit">निवड जतन करा</button></form>`)+section('डेअरी सेटअप',`<p class="br-note">नवीन नियम स्वतः तयार करा किंवा DairyAI मदत घ्या. तयार नियमाचे नमुना बिल तपासून मग मंजूर करा.</p><div class="br-actions">${btn('स्वतः सेट करा','new')}${btn('७ दिवस मदत द्या','grant')}</div>`);
 const f=h.querySelector('form'),ch=f.querySelector('[data-br-columns]');let chosen=new Set(prefs.mobile);
 function sample(){
  const cols=[...ch.querySelectorAll('input:checked')];chosen=new Set(cols.map(x=>x.value));
  for(const box of ch.querySelectorAll('input'))box.disabled=!box.checked&&cols.length>=3;
  const examples={anamat:'₹2 / लि.',difference:'₹0 / लि.',interest:'डेअरी दर',bonus:'दिवाळी',quantity:'1 / 100 लि.',advance:'₹100',digital:'डेअरी नियम'};
 f.querySelector('[data-br-profile-sample]').innerHTML=[...f.querySelectorAll('[name=basic]:checked')].map(c=>'<div class="br-example-row"><span>'+esc(basic[c.value])+'</span><b>'+esc(examples[c.value])+'</b></div>').join('')||'<small>मूलभूत नियम नाहीत.</small>';
 f.querySelector('[data-br-list-sample]').innerHTML='<table><thead><tr><th>शेतकरी</th>'+cols.map(c=>'<th>'+esc(c.dataset.label)+'</th>').join('')+'</tr></thead><tbody><tr><td>नमुना शेतकरी</td>'+cols.map(c=>'<td>'+esc(({anamat:'₹2/लि.',difference:'₹0/लि.',interest:'डेअरी दर',bonus:'दिवाळी',quantity:'1/100 लि.',advance:'₹100',digital:'डेअरी नियम'})[c.value]||'डेअरी नियम')+'</td>').join('')+'</tr></tbody></table>';
 }
 function columns(){
  const available=[...f.querySelectorAll('[name=basic]:checked')].map(x=>[x.value,basic[x.value]]).concat(rules.map(r=>[r.rule_key,r.definition.name]));
  ch.innerHTML=available.map(([k,label])=>`<label class="br-check"><input type="checkbox" name="mobile" value="${esc(k)}" data-label="${esc(label)}" ${chosen.has(k)?'checked':''}>${esc(label)}</label>`).join('')||'नियम निवडा.';
  sample();
 }
 f.onchange=e=>e.target.name==='basic'?columns():sample();columns();
 }
 let typeRule=null;
 function renderTypes(h){
 const r=typeRule;if(!r||!r.definition.enabled){tab='rules';render();return}const sp=r.definition;
 h.innerHTML=section(esc(sp.name),`<form data-br-form="bulk-type">${(sp.farmer_ids?.length||sp.center_ids?.length||sp.group_ids?.length)?'<p class="br-note">जुनी व्याप्ती लागू राहील. बाहेरील शेतकऱ्यांना नियम लागू होणार नाही.</p>':''}${select('choice','शेतकरी प्रकार',ruleTypeOptions(sp),sp.assignment_required?'EXEMPT':'INHERIT')}
 <div data-br-bulk-amount hidden class="br-grid">${num('amount',ruleAmountLabel(sp),'')}${sp.kind==='QUANTITY'?num('base_litres','प्रति (लि.)',''):''}</div>
 ${input('filter','शेतकरी शोधा','','search','autocomplete="off"')}<div class="br-checklist" data-br-farmer-list>${d.farmers.map(f=>`<label class="br-check" data-br-search="${esc(f.code+' '+f.name)}"><input type="checkbox" name="farmer_ids" value="${f.id}">${esc(f.code)} · ${esc(f.name)}</label>`).join('')}</div>
 <small data-br-selected>० शेतकरी</small>${dates(d,r.effective_from>d.open_start?r.effective_from:d.open_start)}<button type="submit">निवड जतन करा</button></form>`);
 const f=h.querySelector('form');f.oninput=()=>{const q=f.elements.filter.value.trim().toLowerCase();for(const row of f.querySelectorAll('[data-br-search]'))row.hidden=!row.dataset.brSearch.toLowerCase().includes(q);
 f.querySelector('[data-br-selected]').textContent=f.querySelectorAll('[name=farmer_ids]:checked').length+' शेतकरी';f.querySelector('[data-br-bulk-amount]').hidden=f.elements.choice.value!=='OVERRIDE'};
 }
 function editor(h,r){
 const s=r.definition||{name:'',kind:'DEDUCTION',operator:'PER_LITRE',amount:'0',enabled:true,allow_override:true};
 h.innerHTML=section(r.id?'नियम बदला':'नवीन नियम',`<form data-br-form="rule">
 <div class="br-step" data-br-step="1"><div class="br-progress">१ / २ · नियम आणि शेतकरी</div>
 ${input('name','नियमाचे नाव',s.name,'text','required maxlength="100" autocomplete="off"')}
 ${select('audience','कोणाला लागू?',{all:'सर्व शेतकरी',selected:'निवडक शेतकरी (नंतर निवडा)'},s.assignment_required?'selected':'all')}
 ${(s.farmer_ids?.length||s.group_ids?.length||s.center_ids?.length)?'<p class="br-note">या नियमाला आधीची व्याप्ती आहे. अधिक पर्यायात जतन आहे.</p>':''}<p class="br-note">निवडक असल्यास शेतकऱ्याच्या प्रोफाइलमधून किंवा यादीतून लागू करा.</p>
 ${btn('पुढे →','step-next')}${btn('रद्द','cancel')}</div>
 <div class="br-step" data-br-step="2" hidden><div class="br-progress">२ / २ · गणना</div>
 ${select('kind','कशाचा नियम?',kinds,s.kind)}
 <div class="br-grid"><div data-br-operator>${select('operator','गणना',operators,s.operator)}</div>${num('amount','दर / रक्कम / घट',s.amount)}
 <span data-br-ratio class="br-grid">${num('base_litres','प्रति (लिटर)',s.base_litres||100)}</span></div>
 <div data-br-rate class="br-grid">${select('chart_basis','दरपत्रक',{BASE:'मूळ दर + बक्षीस',GROSS:'दरात बक्षीस समाविष्ट'},s.chart_basis||'BASE')}${select('payout','मूळ बक्षीस वाटप',payouts,s.payout||'IMMEDIATE')}</div>
 <p data-br-rate-note class="br-note">दरात बक्षीस समाविष्ट असेल तर मूळ दराच्या प्रकारासाठी बक्षीस नाही हा प्रकार निवडा. नंतरचे बक्षीस नियमित बिलात कपात म्हणून दिसणार नाही. जुना बक्षीस किंवा लिटर घट नियम असल्यास तो पुन्हा तयार करू नका.</p>
 <div data-br-variant-section><div class="br-variant-title"><b>वेगवेगळे शेतकरी प्रकार?</b><small>सर्वांना समान दर असल्यास नको.</small></div>
 ${btn('＋ प्रकार जोडा','variant-add')}${btn('बक्षीसचे ३ प्रकार','variant-bonus','data-br-bonus hidden')}
 <div data-br-variants></div><div data-br-default></div></div>
 <details><summary>लागू तारीख व अधिक पर्याय</summary><div class="br-grid">${dates(d,r.effective_from&&r.effective_from>=d.open_start?r.effective_from:d.open_start)}${select('frequency','कधी?',{BILL:'प्रति बिल',ENTRY:'प्रति नोंद',MONTH:'महिना अखेर (ठराविक शुल्क)'},s.frequency||'BILL')}
 ${select('basis','आधार',{ACTUAL:'प्रत्यक्ष दूध',BILLABLE:'घटीनंतर दूध'},s.basis||'ACTUAL')}${check('blocks','पूर्ण गटानुसार',s.blocks)}${select('milk_type','दूध',{all:'सर्व',cow:'गाय',buffalo:'म्हैस'},s.milk_type||'all')}${select('shift','वेळ',{all:'दोन्ही',morning:'सकाळ',evening:'संध्याकाळ'},s.shift||'all')}
 ${multi('group_ids','जुने गट',d.groups,s.group_ids)}${multi('center_ids','केंद्र',d.centers,s.center_ids)}${multi('farmer_ids','जुनी शेतकरी व्याप्ती',d.farmers,s.farmer_ids)}
 ${num('cap','प्रति बिल कमाल (ऐच्छिक)',s.cap??'')}${num('lifetime_cap','एकूण कमाल (ऐच्छिक)',s.lifetime_cap??'')}${num('recovery_order','वसुली क्रम',s.recovery_order??100)}${select('shortfall','रक्कम कमी असल्यास',{CARRY:'बाकी पुढे',WAIVE:'उरलेली रद्द'},s.shortfall||'CARRY')}${select('condition_match','अटी',{ALL:'सर्व अटी',ANY:'कोणतीही अट'},s.condition_match||'ALL')}</div>
 <div data-br-legacy-rate>${d.groups.map(g=>select('mode_'+g.id,esc(g.name),{'':'मूळ पर्याय',...payouts},s.group_modes?.[g.id]||'')).join('')}${input('distribution_note','वाटपाची नोंद',s.distribution_note||'')}</div><div data-br-conditions></div>${btn('＋ अट','condition')}${check('allow_override','शेतकरीनुसार बदल',s.allow_override!==false)}${check('enabled','नियम लागू',s.enabled!==false)}</details>
 <details><summary>बिलावर कसे दिसेल?</summary><div class="br-grid">${input('label','बिलावर नाव',s.label||s.name,'text','maxlength="100"')}${select('display','तपशील',{DETAIL:'नाव व दर',AMOUNT:'फक्त नाव व रक्कम'},s.display||'DETAIL')}${num('display_order','बिलातील क्रम',s.display_order??100)}${check('show_zero','शून्य रक्कम दाखवा',s.show_zero)}</div></details>
 <p class="br-note">लागू: ${esc(r.effective_from&&r.effective_from>=d.open_start?r.effective_from:d.open_start)} पासून · मसुदा जतन करून नमुना बिल पाहा.</p>
 <div class="br-actions">${btn('‹ मागे','step-back')}<button type="submit">बिल नमुना पहा</button></div></div></form>`);
 const f=h.querySelector('form'),k=f.elements.kind,o=f.elements.operator;
 if(r.id)k.disabled=true;
 let counter=0;
 function defaults(){
 const box=f.querySelector('[data-br-default]'),value=box.querySelector('select')?.value||s.default_variant;
 const items=Object.fromEntries([...f.querySelectorAll('[data-br-variant]')].map(el=>[el.dataset.brVariant,el.querySelector('[name=variant_name]').value||'प्रकार']));
 box.innerHTML=Object.keys(items).length?select('default_variant','सर्वांसाठी मूळ प्रकार',{'':'प्रकार निवडा',...items},value||''):'';
 box.hidden=f.elements.audience.value==='selected'||!Object.keys(items).length;
 }
 function variant(key,v={},locked=false){
 const el=document.createElement('div');el.className='br-variant';el.dataset.brVariant=key;
 el.innerHTML=`<div class="br-actions">${input('variant_name','प्रकाराचे नाव',v.name||'प्रकार '+(++counter),'text','required maxlength="100"')}${locked?'':btn('×','variant-remove','aria-label="प्रकार काढा"')}</div>
 <div class="br-grid">${num('variant_amount','वेगळा दर (रिकामे = मूळ)',v.amount??'')}<div data-br-variant-ratio>${num('variant_base','प्रति लिटर (रिकामे = मूळ)',v.base_litres??'')}</div><div data-br-variant-payout>${select('variant_payout','वाटप',{'':'मूळ पर्याय',...payouts},v.payout||'')}</div></div>`;
 f.querySelector('[data-br-variants]').append(el);adapt();defaults();
 }
 function adapt(){const kind=k.value,valid=kind==='QUANTITY'?['RATIO']:['RATE','ANAMAT'].includes(kind)?['PER_LITRE']:['PER_LITRE','FIXED','PERCENT'];for(const opt of o.options)opt.disabled=!valid.includes(opt.value);if(!valid.includes(o.value))o.value=valid[0];
 for(const name of ['ratio','variant-ratio'])for(const el of f.querySelectorAll('[data-br-'+name+']'))el.hidden=kind!=='QUANTITY';
 for(const name of ['rate','rate-note','legacy-rate','bonus','variant-payout'])for(const el of f.querySelectorAll('[data-br-'+name+']'))el.hidden=kind!=='RATE';
 f.querySelector('[data-br-operator]').hidden=valid.length===1;
 f.elements.amount.closest('label').firstChild.textContent=ruleAmountLabel({kind,operator:o.value});
 }
 f.addEventListener('input',e=>{if(e.target.name==='variant_name')defaults()});
 f.addEventListener('change',e=>{if(e.target===k||e.target===o)adapt();if(e.target.name==='audience')defaults()});
 f.addVariant=()=>{if(f.querySelectorAll('[data-br-variant]').length>=20)return;variant('type-'+(root.crypto?.randomUUID?.()||Date.now()+'-'+counter));};
 f.addBonus=()=>{if(f.querySelectorAll('[data-br-variant]').length)return;for(const [key,name,payout] of [['regular','नियमित बिल','IMMEDIATE'],['diwali','दिवाळी','DEFERRED'],['none','लागू नाही (मूळ दर)','NONE']])variant(key,{name,payout});};
 f.refreshVariants=defaults;
 for(const [key,v] of Object.entries(s.variants||{}))variant(key,v,!!r.id&&r.status==='ACTIVE');
 adapt();defaults();if(s.default_variant&&f.elements.default_variant)f.elements.default_variant.value=s.default_variant;(s.conditions||[]).forEach(c=>condition(f,c));
 }
 function condition(f,c={}){
 const el=document.createElement('div');el.className='br-condition';
 el.innerHTML=select('field','घटक',{FAT:'FAT',SNF:'SNF',LITRES:'लिटर',MONTH:'महिना'},c.field||'FAT')+select('op','अट',{GTE:'किमान',LTE:'कमाल',EQ:'समान',BETWEEN:'दरम्यान'},c.op||'GTE')+num('value','मूल्य',c.value??'')+num('maximum','कमाल (दरम्यान)',c.maximum??'')+btn('×','remove-condition','aria-label="अट काढा"');
 f.querySelector('[data-br-conditions]').append(el);
 }
 function renderPreview(h){
 const all=d.rules.filter(r=>r.status==='DRAFT'||latest(d.rules,d.open_start).some(a=>a.id===r.id)||latest(d.rules).some(a=>a.id===r.id)||selected.has(r.id));
 h.innerHTML=section('एकच १० दिवसांचे नमुना बिल',`<form data-br-form="preview"><p class="br-note">काल्पनिक दूध नोंदी. प्रत्यक्ष दूध, पैसे, बिल किंवा संदेश तयार होत नाहीत. नियम आणि शेतकरी प्रकार निवडा व बदल पहा.</p>
 <details><summary>दरपत्रक, दूध व नमुना माहिती</summary><div class="br-grid">${select('chart_id','दरपत्रक',{'':'नमुना ₹42/L',...obj(d.charts)},'')}${select('farmer_id','शेतकरी नियम तपासा',{'':'नमुना शेतकरी',...obj(d.farmers)},'')}${select('group_id','गट',{'':'मूळ गट',...obj(d.groups)},'')}${select('milk_type','दूध',{cow:'गाय',buffalo:'म्हैस'},'cow')}${num('fat','FAT',3.5)}${num('snf','SNF',8.5)}${num('litres','प्रति वेळ लिटर',5)}${num('standard_anamat','जुनी अनामत ₹/लि. (नमुना)',0)}${num('demo_debt','वसुलीसाठी नमुना बाकी ₹',850)}</div></details>
 <div class="br-checklist">${all.map(r=>`<label class="br-check"><input type="checkbox" name="version_ids" value="${r.id}" ${selected.has(r.id)?'checked':''}> <span>${esc(r.definition.name)} <small>v${r.revision} · ${r.status==='DRAFT'?'मसुदा':'मंजूर'}</small></span></label>`).join('')||'<p>नियम निवडलेले नाहीत.</p>'}</div>
 <div data-br-preview-types>${all.filter(r=>Object.keys(r.definition.variants||{}).length).map(r=>`<div data-br-type-id="${r.id}" ${selected.has(r.id)?'':'hidden'}>${select('variant_'+r.id,esc(r.definition.name)+' · शेतकरी प्रकार',{'':'मूळ / शेतकरी निवड',...Object.fromEntries(Object.entries(r.definition.variants).map(([k,v])=>[k,v.name]))},r.definition.default_variant||Object.keys(r.definition.variants)[0])}</div>`).join('')}</div><button type="submit">बिल पहा</button></form>`)+ '<div data-br-preview></div>';
 const f=h.querySelector('form');f.addEventListener('change',e=>{if(e.target.name==='version_ids'){const r=d.rules.find(r=>r.id===Number(e.target.value));if(e.target.checked){for(const box of f.querySelectorAll('[name=version_ids]:checked'))if(box!==e.target&&d.rules.find(x=>x.id===Number(box.value))?.rule_key===r?.rule_key)box.checked=false;}selected=new Set([...f.querySelectorAll('[name=version_ids]:checked')].map(b=>Number(b.value)));}for(const el of f.querySelectorAll('[data-br-type-id]'))el.hidden=!selected.has(Number(el.dataset.brTypeId));if(e.target.name==='farmer_id')for(const el of f.querySelectorAll('[data-br-preview-types] select'))el.value='';previewResult=null;previewSeq++;h.querySelector('[data-br-preview]').innerHTML='';clearTimeout(previewTimer);previewTimer=setTimeout(()=>{if(f.isConnected)void runPreview(f).catch(e=>error(host,e));},250);});
 void runPreview(f).catch(e=>error(host,e));
 }
 async function runPreview(f){
 const h=host.querySelector('[data-br-preview]');if(!h)return;const seq=++previewSeq;clearTimeout(previewTimer);
 const v=formValues(f);selected=new Set([...f.querySelectorAll('[name=version_ids]:checked')].map(x=>Number(x.value)));
 const body={version_ids:[...selected],variant_keys:Object.fromEntries(d.rules.filter(r=>selected.has(r.id)&&v['variant_'+r.id]).map(r=>[r.rule_key,v['variant_'+r.id]])),...Object.fromEntries(['chart_id','farmer_id','group_id'].filter(k=>v[k]).map(k=>[k,Number(v[k])])),milk_type:v.milk_type,
 ...Object.fromEntries(['fat','snf','litres','standard_anamat','demo_debt'].map(k=>[k,v[k]]))};
 const result=await request('/preview','POST',body);if(!h.isConnected||seq!==previewSeq)return;previewResult=result;
 h.innerHTML=billView(result)+(!admin?Object.keys(result.activation_digests).map(id=>`<div class="br-approval"><b>${esc(d.rules.find(r=>r.id===Number(id))?.definition.name)}</b>${btn('नियम मंजूर करा','activate:'+id)}</div>`).join(''):'<p class="br-note">अंतिम मंजुरी डेअरी मालक देईल.</p>');
 }
 function renderGroups(h){h.innerHTML=section('शेतकरी गट',`<form data-br-form="group" class="br-inline">${input('name','नवीन गटाचे नाव','','text','required') }<button>जोडा</button></form><p>${d.groups.map(g=>esc(g.name)).join(' · ')||'गट नाहीत'}</p><form data-br-form="assign">${select('group_id','गट',{'':'गट काढा',...obj(d.groups)},'')}${multi('farmer_ids','शेतकरी',d.farmers)}${dates(d)}<button>गट जतन करा</button></form>`)+section('शेतकरीनुसार नियम',`${select('farmer','शेतकरी निवडा',{'':'निवडा',...obj(d.farmers)},'')}<div data-br-farmer></div>`);
 h.querySelector('[name=farmer]').onchange=e=>{const fh=h.querySelector('[data-br-farmer]');if(e.target.value)void farmer(fh,{api,farmerId:Number(e.target.value)});else fh.innerHTML=''};
 }
 async function renderAccounts(h){
 h.textContent='माहिती येत आहे…';try{const data=await request('/accounts');if(!h.isConnected)return;
 const rs=latest(d.rules).filter(r=>['RATE','RESERVE','RECOVERY'].includes(r.definition.kind));
 h.innerHTML=section('राखीव / बाकी',`<div class="br-account-list">${data.accounts.map(a=>`<div class="br-rule"><b>${esc(d.farmers.find(f=>f.id===a.farmer_id)?.name||a.farmer_id)}</b><small>${esc(rs.find(r=>r.rule_key===a.rule_key)?.definition.name||'नियम')}</small><span>राखीव ₹${esc(a.reserve||0)} · बाकी ₹${esc(a.debt||0)}</span></div>`).join('')||'आत्तापर्यंत नोंदी नाहीत.'}</div><form data-br-form="account"><div class="br-grid">${select('action','प्रकार',{debt:'बाकी नोंदवा',release:'राखीव वाटप'},'debt')}${select('rule_key','नियम',Object.fromEntries(rs.map(r=>[r.rule_key,r.definition.name])),'')}${select('farmer_id','शेतकरी',obj(d.farmers),'')}${num('amount','रक्कम ₹','')}${dates(d)}</div><button>जतन करा</button></form><p class="br-note">वाटप पुढील निवडलेल्या बिलात जमा होईल. शून्य रक्कम जतन करून प्रलंबित वाटप रद्द करता येईल.</p>${data.releases.map(r=>`<p>${esc(d.farmers.find(f=>f.id===r.farmer_id)?.name)} · ${esc(r.term_end)} · ₹${esc(r.amount)}</p>`).join('')}`);
 }catch(e){h.textContent=e.message}
 }
 async function renderAudit(h){try{const data=await request('/audit');if(!h.isConnected)return;
 const actions={RULE_DRAFT:'मसुदा',RULE_ACTIVATE:'मंजुरी',RULE_DISCARD:'मसुदा रद्द',RULE_ASSIGN:'गट बदल',RULE_GROUP:'नवीन गट',RULE_OVERRIDE:'शेतकरी नियम बदल',RULE_PRESENTATION:'बिल मांडणी',RULE_SUPPORT:'मदत परवानगी',RULE_DEBT:'बाकी नोंद',RULE_RELEASE_DRAFT:'वाटप प्रस्ताव'};
 h.innerHTML=section('अलीकडील बदल',data.events.map(e=>'<details><summary>'+esc(actions[e.action]||e.action)+' · '+esc(e.date.slice(0,10))+'</summary><small>वापरकर्ता #'+esc(e.user_id)+'</small><p>'+esc(e.details?.definition?.name||e.details?.name||e.details?.rule_key||'')+'</p><p>#'+esc(e.entity_id)+'</p></details>').join('')||'<p>अजून बदल नाहीत.</p>');}catch(e){h.textContent=e.message}}
 function renderSettings(h){h.innerHTML=section('सामान्य कपातींची बिल मांडणी',`<form data-br-form="presentation">${Object.entries(d.standard_labels).map(([key,label])=>{const s=d.presentation.standard?.[key]||{};return `<details><summary>${esc(label)}</summary><div class="br-grid">${input('label_'+key,'बिलावर नाव',s.label||label)}${select('display_'+key,'तपशील',{DETAIL:'नाव व तपशील',AMOUNT:'फक्त रक्कम'},s.display||'DETAIL')}${num('order_'+key,'क्रम',s.order??100)}${check('zero_'+key,'शून्य दाखवा',s.show_zero)}</div></details>`}).join('')}${dates(d)}<button>मांडणी जतन करा</button></form>`)+section('DairyAI मदत',`<p>नियम तयार करण्यासाठी तात्पुरती परवानगी. मंजुरी फक्त मालकाकडे.</p><p>${d.support_until?'परवानगी: '+esc(d.support_until):'परवानगी नाही'}</p>${btn('७ दिवस मदत द्या','grant')}${btn('मदत बंद करा','revoke')}`);
 }
 host.onclick=async e=>{const b=e.target.closest('[data-br]');if(!b||!host.contains(b)||b.disabled)return;const [action,id]=b.dataset.br.split(':');try{
 if(action==='tab'){tab=id;editing=null;render();return}
 if(action==='new'||action==='edit'){editing=action==='new'?{}:d.rules.find(r=>r.id===Number(id));render();return}
 if(action==='cancel'){editing=null;render();return}
 if(action==='types'){typeRule=d.rules.find(r=>r.id===Number(id));tab='types';render();return}
 if(action==='step-next'||action==='step-back'){const f=b.closest('form');if(action==='step-next'&&!f.elements.name.reportValidity())return;f.querySelector('[data-br-step="1"]').hidden=action==='step-next';f.querySelector('[data-br-step="2"]').hidden=action==='step-back';return}
 if(action==='variant-add'){b.closest('form').addVariant();return}
 if(action==='variant-bonus'){b.closest('form').addBonus();return}
 if(action==='variant-remove'){const f=b.closest('form');b.closest('[data-br-variant]').remove();f.refreshVariants();return}
 if(action==='condition'){condition(b.closest('form'));return}
 if(action==='remove-condition'){b.closest('.br-condition').remove();return}
 if(action==='pick'){const r=d.rules.find(r=>r.id===Number(id));selected=new Set([...selected].filter(i=>d.rules.find(x=>x.id===i)?.rule_key!==r.rule_key));selected.add(r.id);tab='preview';render();return}
 b.disabled=true;
 if(action==='activate'){if(!previewResult?.activation_digests[id]||!confirm('या नियमाची गणना आणि लागू तारीख तपासली आहे? मंजूर केल्यावर खुल्या बिलांवर लागू होईल.'))return;
 await request('/activate/'+id,'POST',{digest:previewResult.activation_digests[id]});previewResult=null;tab='rules';await refresh();}
 if(action==='discard'){if(!confirm('हा मसुदा रद्द करायचा?'))return;await request('/draft/'+id,'DELETE');selected.delete(Number(id));await refresh();}
 if(action==='grant'||action==='revoke'){await request('/support','PUT',{days:action==='grant'?7:0});await refresh();host.querySelector('[data-br-status]').textContent=action==='grant'?'DairyAI मदत परवानगी ७ दिवसांसाठी जतन झाली. आणखी नियम तयार करण्यासाठी संपर्क करा.':'मदत बंद केली.';}
 }catch(e){error(host,e)}finally{b.disabled=false}};
 host.onsubmit=async e=>{const f=e.target;if(!f.matches('[data-br-form]'))return;e.preventDefault();const v=formValues(f),b=f.querySelector('button[type=submit],button:not([type])');if(b?.disabled)return;if(b)b.disabled=true;
 try{const action=f.dataset.brForm;
 if(action==='rule'){
 if(!f.querySelector('[data-br-step="1"]').hidden){f.querySelector('[data-br-step="1"]').hidden=true;f.querySelector('[data-br-step="2"]').hidden=false;return}
 const kind=f.elements.kind.value,variants=Object.fromEntries([...f.querySelectorAll('[data-br-variant]')].map(el=>[el.dataset.brVariant,{name:el.querySelector('[name=variant_name]').value,amount:el.querySelector('[name=variant_amount]').value||null,...(kind==='QUANTITY'?{base_litres:el.querySelector('[name=variant_base]').value||null}:{}),...(kind==='RATE'?{payout:el.querySelector('[name=variant_payout]').value||null}:{})}]));
 if(v.audience==='all'&&Object.keys(variants).length&&!v.default_variant)throw Error('सर्वांसाठी मूळ प्रकार निवडा.');
 const definition={name:v.name,label:v.label||null,kind,operator:v.operator,amount:v.amount,base_litres:v.base_litres||100,blocks:!!v.blocks,frequency:v.frequency,basis:v.basis,milk_type:v.milk_type,shift:v.shift,
 assignment_required:v.audience==='selected',variants,default_variant:v.audience==='all'&&Object.keys(variants).length?v.default_variant:null,group_ids:new FormData(f).getAll('group_ids').map(Number),center_ids:new FormData(f).getAll('center_ids').map(Number),farmer_ids:new FormData(f).getAll('farmer_ids').map(Number),
 cap:v.cap||null,lifetime_cap:v.lifetime_cap||null,shortfall:v.shortfall,recovery_order:Number(v.recovery_order||100),condition_match:v.condition_match,conditions:[...f.querySelectorAll('.br-condition')].map(c=>({field:c.querySelector('[name=field]').value,op:c.querySelector('[name=op]').value,value:c.querySelector('[name=value]').value,maximum:c.querySelector('[name=maximum]').value||null})), display:v.display,display_order:Number(v.display_order||100),show_zero:!!v.show_zero,allow_override:v.audience==='selected'||Object.keys(variants).length>0||!!v.allow_override,enabled:!!v.enabled,
 ...(kind==='RATE'?{payout:v.payout,chart_basis:v.chart_basis,distribution_note:v.distribution_note,group_modes:Object.fromEntries(d.groups.filter(g=>v['mode_'+g.id]).map(g=>[g.id,v['mode_'+g.id]]))}:{})};
 const r=await request('/draft','POST',{rule_key:editing?.rule_key||null,effective_from:v.effective_from,definition});
 selected=new Set([...selected].filter(id=>d.rules.find(x=>x.id===id)?.rule_key!==r.rule_key));selected.add(r.id);editing=null;tab='preview';await refresh();
 }else if(action==='preview'){await runPreview(f);return}
 else if(action==='workspace'){await request('/workspace','PUT',{basic:new FormData(f).getAll('basic'),mobile:new FormData(f).getAll('mobile')});tab='rules';await refresh()}
 else if(action==='bulk-type'){const farmer_ids=new FormData(f).getAll('farmer_ids').map(Number);if(!farmer_ids.length)throw Error('शेतकरी निवडा');if(!confirm(farmer_ids.length+' शेतकऱ्यांसाठी नियम बदलायचा?'))return;const choice=v.choice;await request('/farmer-types','PUT',{farmer_ids,change:{rule_key:typeRule.rule_key,effective_from:v.effective_from,mode:choice.startsWith('type:')?'OVERRIDE':choice,variant_key:choice.startsWith('type:')?choice.slice(5):null,amount:choice==='OVERRIDE'?v.amount||null:null,base_litres:choice==='OVERRIDE'?v.base_litres||null:null}});tab='rules';await refresh()}
 else if(action==='group'){await request('/groups','POST',{name:v.name});await refresh()}
 else if(action==='assign'){await request('/assignments','PUT',{farmer_ids:new FormData(f).getAll('farmer_ids').map(Number),group_id:Number(v.group_id)||null,effective_from:v.effective_from});await refresh()}
 else if(action==='account'){if(!confirm('रक्कम आणि शेतकरी तपासले?'))return;await request('/'+v.action,v.action==='release'?'PUT':'POST',{rule_key:v.rule_key,farmer_id:Number(v.farmer_id),amount:v.amount,effective_from:v.effective_from,request_id:f.dataset.requestId||(f.dataset.requestId=globalThis.crypto?.randomUUID?.()||'rule-'+Date.now()+'-'+Math.random().toString(36).slice(2))});await refresh()}
 else if(action==='presentation'){await request('/presentation','PUT',{effective_from:v.effective_from,standard:Object.fromEntries(Object.keys(d.standard_labels).map(k=>[k,{label:v['label_'+k],display:v['display_'+k],order:Number(v['order_'+k]),show_zero:!!v['zero_'+k]}]))});await refresh()}
 }catch(e){error(host,e)}finally{if(b)b.disabled=false}};
 render();
}
async function farmer(host,{api,farmerId,embedded=false,data=null}){
 host.classList.add('br-workspace');host.innerHTML='<p>नियम येत आहेत…</p>';
 const base='/api/v2/rules',url=base+'/farmers/'+farmerId;
 try{
 const d=data||await api(farmerId?url:base+'/profile-options');if(!host.isConnected)return;
 const day=d.open_start,reference=d.today>day?d.today:day,current=latest(d.rules,reference),rs=[...current,...latest(d.rules).filter(r=>!current.some(c=>c.rule_key===r.rule_key))].filter(r=>r.definition.enabled&&r.definition.allow_override);
 const a=(d.assignments||[]).filter(r=>r.effective_from<=reference).at(-1);
 const overrides=d.overrides||[];
 host.innerHTML=rs.length?`<div class="br-profile-head"><b>शेतकरी प्रकार / नियम</b><small>फक्त लागू प्रकार निवडा</small></div><form data-br-profile-rules>${rs.map(r=>{
  const sp=r.definition,asOf=r.effective_from>reference?r.effective_from:reference,o=overrides.filter(o=>o.rule_key===r.rule_key&&o.effective_from<=asOf).at(-1)||{},choices=ruleTypeOptions(sp);
  const choice=typeChoice(sp,o),legacyCustom=choice==='OVERRIDE'&&!choices.OVERRIDE;
  if(legacyCustom)choices.OVERRIDE='पूर्वीचा वेगळा दर';
  const selected=choice in choices?choice:Object.keys(choices)[0];
  const effective=[day,r.effective_from,o.effective_from||day].sort().at(-1);
  const future=overrides.filter(o=>o.rule_key===r.rule_key&&o.effective_from>asOf).at(-1);
  return `<div class="br-profile-rule" data-br-profile-rule="${esc(r.rule_key)}" data-br-initial="${esc(selected)}"><div class="br-profile-row">${select('choice',esc(sp.name),choices,selected)}</div>
  <div class="br-grid" data-br-individual ${selected==='OVERRIDE'?'':'hidden'}>${num('amount',ruleAmountLabel(sp),o.amount??'')}${sp.kind==='QUANTITY'?num('base_litres','प्रति (लि.)',o.base_litres??''):''}${sp.kind==='RATE'?select('payout','वाटप',{'':'मूळ पर्याय',...payouts},o.payout||''):''}</div>
  ${(sp.farmer_ids?.length||sp.center_ids?.length||sp.group_ids?.length)?'<small>जुनी व्याप्ती कायम.</small>':''}<small data-br-type-summary></small>${future?`<small>नियोजित बदल: ${esc(future.effective_from)}</small>`:''}
  <small>लागू: ${esc(effective)}</small><input type="hidden" name="effective_from" value="${esc(effective)}"></div>`;
 }).join('')}${embedded?'': '<button type="submit">बदल जतन करा</button>'}</form>`:'<p class="br-note">स्वतंत्र शेतकरी प्रकार नाहीत.</p>';
 const form=host.querySelector('[data-br-profile-rules]');
 const changed=new Set();
 function adapt(row){
  const r=rs.find(r=>r.rule_key===row.dataset.brProfileRule),sp=r.definition,choice=row.querySelector('[name=choice]').value,variant=choice.startsWith('type:')?sp.variants[choice.slice(5)]:sp.variants?.[sp.default_variant];
  row.querySelector('[data-br-individual]').hidden=choice!=='OVERRIDE';
  const val=n=>row.querySelector('[name='+n+']')?.value||null;const amount=(choice==='OVERRIDE'?val('amount'):null)??variant?.amount??sp.amount,payout=(choice==='OVERRIDE'?val('payout'):null)??variant?.payout??sp.group_modes?.[a?.group_id]??sp.payout,base=(choice==='OVERRIDE'?val('base_litres'):null)??variant?.base_litres??sp.base_litres;
  row.querySelector('[data-br-type-summary]').textContent=choice==='EXEMPT'?'लागू नाही':sp.kind==='RATE'?(payouts[payout]||'')+' · ₹'+amount+'/लि.':sp.kind==='QUANTITY'?amount+' / '+base+' लि.':amount+' · '+operators[sp.operator];
 }
 for(const row of host.querySelectorAll('[data-br-profile-rule]'))adapt(row);
 if(form)form.addEventListener('change',e=>{const row=e.target.closest('[data-br-profile-rule]');if(row){changed.add(row.dataset.brProfileRule);adapt(row)}});
 if(form)form.addEventListener('input',e=>{const row=e.target.closest('[data-br-profile-rule]');if(row){changed.add(row.dataset.brProfileRule);adapt(row)}});
 const collectRow=row=>{
 const get=name=>row.querySelector('[name='+name+']')?.value||'',choice=get('choice');
 return {rule_key:row.dataset.brProfileRule,effective_from:get('effective_from'),mode:choice.startsWith('type:')?'OVERRIDE':choice,variant_key:choice.startsWith('type:')?choice.slice(5):null,amount:choice==='OVERRIDE'?get('amount')||null:null,base_litres:choice==='OVERRIDE'?get('base_litres')||null:null,payout:choice==='OVERRIDE'?get('payout')||null:null};
 };
 const initial=new Map([...host.querySelectorAll('[data-br-profile-rule]')].map(row=>[row.dataset.brProfileRule,JSON.stringify(collectRow(row))]));
 host.collectRuleChanges=()=>[...host.querySelectorAll('[data-br-profile-rule]')].filter(row=>changed.has(row.dataset.brProfileRule)).map(collectRow).filter(c=>JSON.stringify(c)!==initial.get(c.rule_key));
 // Existing v488 global assignments remain accessible only on demand.
 if(farmerId&&d.groups.length){const details=document.createElement('details');details.innerHTML='<summary>जुना नियम गट</summary>'+ (embedded?`<small>${esc(d.groups.find(g=>g.id===a?.group_id)?.name||'गट नाही')} · बदल: कपात व नियम → अधिक पर्याय</small>`:`<form data-br-farmer-group>${select('group_id','गट',{'':'गट नाही',...obj(d.groups)},a?.group_id||'')}${dates(d)}<button type="submit">गट जतन करा</button></form>`);host.append(details)}
 host.insertAdjacentHTML('beforeend','<p data-br-status role="status"></p>');
 host.onsubmit=async e=>{e.preventDefault();e.stopPropagation();if(embedded)return;const f=e.target,b=f.querySelector('button');if(b)b.disabled=true;try{if(f.hasAttribute('data-br-farmer-group')){const v=formValues(f);await api(base+'/assignments','PUT',{farmer_ids:[farmerId],group_id:Number(v.group_id)||null,effective_from:v.effective_from});}else {const changes=host.collectRuleChanges();if(changes.length)await api(url+'/overrides','PUT',{changes});}host.querySelector('[data-br-status]').textContent='जतन झाले';for(const row of host.querySelectorAll('[data-br-profile-rule]'))initial.set(row.dataset.brProfileRule,JSON.stringify(collectRow(row)));changed.clear();}catch(e){error(host,e)}finally{if(b)b.disabled=false}};
 }catch(e){host.textContent=e.message}
}
root.DairyAIRules=Object.freeze({mount,farmer});
})(window);
