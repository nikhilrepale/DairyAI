/* v488: separate configuration workspace; never touches entry/register handlers. */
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
async function mount(host,{api,base='/api/v2/rules',admin=false}){
 host.classList.add('br-workspace');host.innerHTML='<p>माहिती येत आहे…</p>';
 let d,selected=new Set(),tab='rules',editing=null,previewResult=null,previewSeq=0,previewTimer=null;
 const request=(path='',method='GET',body)=>api(base+path,method,body);
 try{d=await request()}catch(e){host.textContent=e.message;return}
 if(!host.isConnected)return;
 selected=new Set(latest(d.rules,d.open_start).filter(r=>r.definition.enabled).map(r=>r.id));
 const tabs={rules:'नियम',preview:'बिल नमुना',...(admin?{}:{farmers:'शेतकरी गट',accounts:'बाकी / वाटप',settings:'बिल मांडणी',audit:'इतिहास'})};
 const render=()=>{if(!host.isConnected)return;host.innerHTML=`<nav class="br-tabs" aria-label="कपात नियम">${Object.entries(tabs).map(([key,label])=>btn(label,'tab:'+key,`aria-pressed="${tab===key}"`)).join('')}</nav><p data-br-status class="br-status" role="status"></p><div data-br-content></div>`;
 const content=host.querySelector('[data-br-content]');
 if(tab==='rules')renderRules(content);
 if(tab==='preview')renderPreview(content);
 if(tab==='farmers')renderGroups(content);
 if(tab==='accounts')void renderAccounts(content);
 if(tab==='settings')renderSettings(content);
 if(tab==='audit')void renderAudit(content);
 };
 const refresh=async()=>{d=await request();render()};
 function renderRules(h){
 const active=latest(d.rules),drafts=d.rules.filter(r=>r.status==='DRAFT');
 h.innerHTML=section('डेअरीचे नियम',`<p class="br-note">अनामत, उचल, व्याज व डिजिटल सेवा शुल्क आधीप्रमाणे. नवीन नियम स्वतंत्र आहेत. अनामत नियम लागू असल्यास तो जुन्या दराऐवजी वापरला जातो. जुनी लिटर घट / बक्षीस पुन्हा सेट करू नका.</p>${btn('＋ नवीन नियम','new')}${active.map(r=>card(r)).join('')||'<p>अजून स्वतंत्र नियम नाहीत.</p>'}${drafts.length?'<h4>मंजुरी बाकी</h4>'+drafts.map(card).join(''):''}<details><summary>सर्व आवृत्त्या</summary>${d.rules.map(r=>`<p>${esc(r.definition.name)} · v${r.revision} · ${esc(r.effective_from)} · ${r.status==='ACTIVE'?'मंजूर':r.status==='DISCARDED'?'रद्द':'मसुदा'}</p>`).join('')||'—'}</details>`)+ '<div data-br-editor></div>';
 if(editing)editor(h.querySelector('[data-br-editor]'),editing);
 }
 function card(r){return `<div class="br-rule"><div><b>${esc(r.definition.name)}</b><small>${kinds[r.definition.kind]} · ${esc(r.definition.amount)} · ${esc(operators[r.definition.operator])}</small><small>${esc(r.effective_from)} · v${r.revision}</small></div><span class="br-tag ${r.status==='DRAFT'?'pending':''}">${r.status==='DRAFT'?'मसुदा':r.definition.enabled?(r.effective_from>d.today?'नियोजित':'सक्रिय'):'बंद'}</span><div class="br-actions">${btn('बदल','edit:'+r.id)}${btn('बिल पहा','pick:'+r.id)}${!admin&&r.status==='DRAFT'?btn('रद्द','discard:'+r.id):''}</div></div>`}
 function editor(h,r){
 const s=r.definition||{name:'',kind:'DEDUCTION',operator:'PER_LITRE',amount:'0',enabled:true,allow_override:true};
 h.innerHTML=section(r.id?'नियमाची नवीन आवृत्ती':'नवीन कपात / जमा',`<form data-br-form="rule">
 <div class="br-grid">${input('name','नियमाचे नाव',s.name,'text','required maxlength="100"')}${select('kind','कशाचा नियम?',kinds,s.kind)}
 ${select('operator','गणना',operators,s.operator)}${num('amount','दर / रक्कम / घट',s.amount)}
 <span data-br-ratio class="br-grid">${num('base_litres','प्रति लिटर',s.base_litres||100)}${check('blocks','पूर्ण गटानुसार',s.blocks)}</span>
 ${dates(d,r.effective_from)}${select('frequency','कधी?',{BILL:'प्रति बिल',ENTRY:'प्रति नोंद',MONTH:'महिना अखेर (ठराविक शुल्क)'},s.frequency||'BILL')}
 ${select('basis','आधार',{ACTUAL:'प्रत्यक्ष दूध',BILLABLE:'घटीनंतर दूध'},s.basis||'ACTUAL')}</div>
 <div data-br-rate class="br-grid">${select('chart_basis','दरपत्रक',{BASE:'मूळ दर + बक्षीस',GROSS:'दरात बक्षीस समाविष्ट'},s.chart_basis||'BASE')}${select('payout','बक्षीस वाटप',payouts,s.payout||'IMMEDIATE')}
 ${d.groups.map(g=>select('mode_'+g.id,esc(g.name),{'':'मूळ पर्याय',...payouts},s.group_modes?.[g.id]||'')).join('')}${input('distribution_note','वाटपाची नोंद',s.distribution_note||'')}</div><p data-br-rate-note class="br-note">नियमित बक्षीस दूध दरात दिसते. नंतरचे बक्षीस नियमित बिलात कपात म्हणून दाखवले जात नाही.</p>
 <details><summary>कोणाला लागू? · अटी व मर्यादा</summary><div class="br-grid">${select('milk_type','दूध',{all:'सर्व',cow:'गाय',buffalo:'म्हैस'},s.milk_type||'all')}${select('shift','वेळ',{all:'दोन्ही',morning:'सकाळ',evening:'संध्याकाळ'},s.shift||'all')}
 ${multi('group_ids','गट',d.groups,s.group_ids)}${multi('center_ids','केंद्र',d.centers,s.center_ids)}${multi('farmer_ids','विशिष्ट शेतकरी',d.farmers,s.farmer_ids)}
 ${num('cap','प्रति बिल कमाल (ऐच्छिक)',s.cap??'')}${num('lifetime_cap','एकूण कमाल (ऐच्छिक)',s.lifetime_cap??'')}${num('recovery_order','वसुली क्रम (सामान्य कपातीनंतर)',s.recovery_order??100)}${select('shortfall','रक्कम कमी असल्यास',{CARRY:'बाकी पुढे',WAIVE:'उरलेली रद्द'},s.shortfall||'CARRY')}${select('condition_match','अटी',{ALL:'सर्व अटी',ANY:'कोणतीही अट'},s.condition_match||'ALL')}</div><div data-br-conditions></div>${btn('＋ अट','condition')}</details>
 <details><summary>बिलावर कसे दिसेल?</summary><div class="br-grid">${input('label','बिलावर नाव',s.label||s.name,'text','maxlength="100"')}${select('display','तपशील',{DETAIL:'नाव व दर',AMOUNT:'फक्त नाव व रक्कम'},s.display||'DETAIL')}${num('display_order','बिलातील क्रम',s.display_order??100)}${check('show_zero','शून्य रक्कम दाखवा',s.show_zero)}</div></details>
 <div class="br-grid">${check('allow_override','शेतकरीनुसार बदल',s.allow_override!==false)}${check('enabled','नियम लागू',s.enabled!==false)}</div><div class="br-actions"><button type="submit">मसुदा जतन करा</button>${btn('रद्द','cancel')}</div></form>`);
 const f=h.querySelector('form'),k=f.elements.kind,o=f.elements.operator;
 if(r.id)k.disabled=true;
 function adapt(){const kind=k.value,valid=kind==='QUANTITY'?['RATIO']:['RATE','ANAMAT'].includes(kind)?['PER_LITRE']:['PER_LITRE','FIXED','PERCENT'];for(const opt of o.options)opt.disabled=!valid.includes(opt.value);if(!valid.includes(o.value))o.value=valid[0];f.querySelector('[data-br-ratio]').hidden=kind!=='QUANTITY';f.querySelector('[data-br-rate]').hidden=kind!=='RATE';f.querySelector('[data-br-rate-note]').hidden=kind!=='RATE';}
 k.onchange=adapt;adapt();(s.conditions||[]).forEach(c=>condition(f,c));
 h.scrollIntoView({block:'nearest'});
 }
 function condition(f,c={}){
 const el=document.createElement('div');el.className='br-condition';
 el.innerHTML=select('field','घटक',{FAT:'FAT',SNF:'SNF',LITRES:'लिटर',MONTH:'महिना'},c.field||'FAT')+select('op','अट',{GTE:'किमान',LTE:'कमाल',EQ:'समान',BETWEEN:'दरम्यान'},c.op||'GTE')+num('value','मूल्य',c.value??'')+num('maximum','कमाल (दरम्यान)',c.maximum??'')+btn('×','remove-condition','aria-label="अट काढा"');
 f.querySelector('[data-br-conditions]').append(el);
 }
 function renderPreview(h){
 const all=d.rules.filter(r=>r.status==='DRAFT'||latest(d.rules,d.open_start).some(a=>a.id===r.id)||latest(d.rules).some(a=>a.id===r.id)||selected.has(r.id));
 h.innerHTML=section('एकच १० दिवसांचे नमुना बिल',`<form data-br-form="preview"><p class="br-note">काल्पनिक दूध नोंदी. प्रत्यक्ष दूध, पैसे, बिल किंवा संदेश तयार होत नाहीत. नियम निवडा आणि बदल पहा.</p>
 <div class="br-grid">${select('chart_id','दरपत्रक',{'':'नमुना ₹42/L',...obj(d.charts)},'')}${select('farmer_id','शेतकरी नियम तपासा',{'':'नमुना शेतकरी',...obj(d.farmers)},'')}${select('group_id','गट',{'':'मूळ गट',...obj(d.groups)},'')}${select('milk_type','दूध',{cow:'गाय',buffalo:'म्हैस'},'cow')}${num('fat','FAT',3.5)}${num('snf','SNF',8.5)}${num('litres','प्रति वेळ लिटर',5)}${num('standard_anamat','जुनी अनामत ₹/लि. (नमुना)',0)}${num('demo_debt','वसुलीसाठी नमुना बाकी ₹',850)}</div>
 <div class="br-checklist">${all.map(r=>`<label class="br-check"><input type="checkbox" name="version_ids" value="${r.id}" ${selected.has(r.id)?'checked':''}> <span>${esc(r.definition.name)} <small>v${r.revision} · ${r.status==='DRAFT'?'मसुदा':'मंजूर'}</small></span></label>`).join('')||'<p>नियम निवडलेले नाहीत.</p>'}</div><button type="submit">बिल पहा</button></form>`)+ '<div data-br-preview></div>';
 const f=h.querySelector('form');f.addEventListener('change',e=>{if(e.target.name==='version_ids'){const r=d.rules.find(r=>r.id===Number(e.target.value));if(e.target.checked){for(const box of f.querySelectorAll('[name=version_ids]:checked'))if(box!==e.target&&d.rules.find(x=>x.id===Number(box.value))?.rule_key===r?.rule_key)box.checked=false;}selected=new Set([...f.querySelectorAll('[name=version_ids]:checked')].map(b=>Number(b.value)));}previewResult=null;previewSeq++;h.querySelector('[data-br-preview]').innerHTML='';clearTimeout(previewTimer);previewTimer=setTimeout(()=>{if(f.isConnected)void runPreview(f).catch(e=>error(host,e));},250);});
 void runPreview(f).catch(e=>error(host,e));
 }
 async function runPreview(f){
 const h=host.querySelector('[data-br-preview]');if(!h)return;const seq=++previewSeq;clearTimeout(previewTimer);
 const v=formValues(f);selected=new Set([...f.querySelectorAll('[name=version_ids]:checked')].map(x=>Number(x.value)));
 const body={version_ids:[...selected],...Object.fromEntries(['chart_id','farmer_id','group_id'].filter(k=>v[k]).map(k=>[k,Number(v[k])])),milk_type:v.milk_type,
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
 if(action==='condition'){condition(b.closest('form'));return}
 if(action==='remove-condition'){b.closest('.br-condition').remove();return}
 if(action==='pick'){const r=d.rules.find(r=>r.id===Number(id));selected=new Set([...selected].filter(i=>d.rules.find(x=>x.id===i)?.rule_key!==r.rule_key));selected.add(r.id);tab='preview';render();return}
 b.disabled=true;
 if(action==='activate'){if(!previewResult?.activation_digests[id]||!confirm('या नियमाची गणना आणि लागू तारीख तपासली आहे? मंजूर केल्यावर खुल्या बिलांवर लागू होईल.'))return;
 await request('/activate/'+id,'POST',{digest:previewResult.activation_digests[id]});previewResult=null;tab='rules';await refresh();}
 if(action==='discard'){if(!confirm('हा मसुदा रद्द करायचा?'))return;await request('/draft/'+id,'DELETE');selected.delete(Number(id));await refresh();}
 if(action==='grant'||action==='revoke'){await request('/support','PUT',{days:action==='grant'?7:0});await refresh();}
 }catch(e){error(host,e)}finally{b.disabled=false}};
 host.onsubmit=async e=>{const f=e.target;if(!f.matches('[data-br-form]'))return;e.preventDefault();const v=formValues(f),b=f.querySelector('button[type=submit],button:not([type])');if(b?.disabled)return;if(b)b.disabled=true;
 try{const action=f.dataset.brForm;
 if(action==='rule'){
 const kind=f.elements.kind.value,definition={name:v.name,label:v.label||null,kind,operator:v.operator,amount:v.amount,base_litres:v.base_litres||100,blocks:!!v.blocks,frequency:v.frequency,basis:v.basis,milk_type:v.milk_type,shift:v.shift,
 group_ids:new FormData(f).getAll('group_ids').map(Number),center_ids:new FormData(f).getAll('center_ids').map(Number),farmer_ids:new FormData(f).getAll('farmer_ids').map(Number),
 cap:v.cap||null,lifetime_cap:v.lifetime_cap||null,shortfall:v.shortfall,recovery_order:Number(v.recovery_order||100),condition_match:v.condition_match,conditions:[...f.querySelectorAll('.br-condition')].map(c=>({field:c.querySelector('[name=field]').value,op:c.querySelector('[name=op]').value,value:c.querySelector('[name=value]').value,maximum:c.querySelector('[name=maximum]').value||null})), display:v.display,display_order:Number(v.display_order||100),show_zero:!!v.show_zero,allow_override:!!v.allow_override,enabled:!!v.enabled,
 ...(kind==='RATE'?{payout:v.payout,chart_basis:v.chart_basis,distribution_note:v.distribution_note,group_modes:Object.fromEntries(d.groups.filter(g=>v['mode_'+g.id]).map(g=>[g.id,v['mode_'+g.id]]))}:{})};
 const r=await request('/draft','POST',{rule_key:editing?.rule_key||null,effective_from:v.effective_from,definition});
 selected=new Set([...selected].filter(id=>d.rules.find(x=>x.id===id)?.rule_key!==r.rule_key));selected.add(r.id);editing=null;tab='preview';await refresh();
 }else if(action==='preview'){await runPreview(f);return}
 else if(action==='group'){await request('/groups','POST',{name:v.name});await refresh()}
 else if(action==='assign'){await request('/assignments','PUT',{farmer_ids:new FormData(f).getAll('farmer_ids').map(Number),group_id:Number(v.group_id)||null,effective_from:v.effective_from});await refresh()}
 else if(action==='account'){if(!confirm('रक्कम आणि शेतकरी तपासले?'))return;await request('/'+v.action,v.action==='release'?'PUT':'POST',{rule_key:v.rule_key,farmer_id:Number(v.farmer_id),amount:v.amount,effective_from:v.effective_from,request_id:f.dataset.requestId||(f.dataset.requestId=globalThis.crypto?.randomUUID?.()||'rule-'+Date.now()+'-'+Math.random().toString(36).slice(2))});await refresh()}
 else if(action==='presentation'){await request('/presentation','PUT',{effective_from:v.effective_from,standard:Object.fromEntries(Object.keys(d.standard_labels).map(k=>[k,{label:v['label_'+k],display:v['display_'+k],order:Number(v['order_'+k]),show_zero:!!v['zero_'+k]}]))});await refresh()}
 }catch(e){error(host,e)}finally{if(b)b.disabled=false}};
 render();
}
async function farmer(host,{api,farmerId}){
 host.classList.add('br-workspace');host.innerHTML='<p>नियम येत आहेत…</p>';
 const base='/api/v2/rules',url=base+'/farmers/'+farmerId;
 try{const d=await api(url);if(!host.isConnected)return;
 const day=d.open_start,rs=latest(d.rules).filter(r=>r.definition.enabled&&r.definition.allow_override);
 const a=d.assignments.filter(r=>r.effective_from<=day).at(-1);
 host.innerHTML=`<p class="br-note">बदल फक्त पुढील खुल्या बिलांसाठी. जुनी अनामत / बक्षीस सेटिंग स्वतंत्रपणे जतन होते.</p><form data-br-farmer-group>${select('group_id','नियम गट',{'':'गट नाही',...obj(d.groups)},a?.group_id||'')}${dates(d)}<button type="submit">गट जतन करा</button></form>${rs.map(r=>{const o=d.overrides.filter(o=>o.rule_key===r.rule_key&&o.effective_from<=day).at(-1)||{};return `<details><summary>${esc(r.definition.name)} · ${esc(o.amount??r.definition.amount)}</summary><form data-br-override="${r.rule_key}">${select('mode','नियम',{INHERIT:'डेअरीचा नियम',OVERRIDE:'वेगळा दर',EXEMPT:'लागू नाही'},o.mode||'INHERIT')}${num('amount','वेगळी रक्कम (रिकामे = मूळ)',o.amount??'')}${r.definition.kind==='RATE'?select('payout','वाटप',{'':'मूळ पर्याय',...payouts},o.payout||''):''}${dates(d,r.effective_from>day?r.effective_from:day)}<button type="submit">नियम जतन करा</button></form></details>`}).join('')}<p data-br-status role="status"></p>`;
 host.onsubmit=async e=>{const f=e.target;if(!f.matches('[data-br-farmer-group],[data-br-override]'))return;e.preventDefault();e.stopPropagation();const v=formValues(f),b=f.querySelector('button');b.disabled=true;try{if(f.hasAttribute('data-br-farmer-group'))await api(base+'/assignments','PUT',{farmer_ids:[farmerId],group_id:Number(v.group_id)||null,effective_from:v.effective_from});else await api(url+'/override','PUT',{rule_key:f.dataset.brOverride,effective_from:v.effective_from,mode:v.mode,amount:v.amount||null,payout:v.payout||null});host.querySelector('[data-br-status]').textContent='जतन झाले';}catch(e){error(host,e)}finally{b.disabled=false}};
 host.addEventListener('input',e=>e.stopPropagation());host.addEventListener('change',e=>e.stopPropagation());
 }catch(e){host.textContent=e.message}
}
root.DairyAIRules=Object.freeze({mount,farmer});
})(window);
