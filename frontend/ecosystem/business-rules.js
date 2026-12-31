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
 const b=data.bill,l=root.DairyAIBillLayout||{},breakdown=b.bill_breakdown||{};
 const money=typeof l.number==='function'?l.number:v=>Number(v||0).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2});
 // Old installed owner shells can control /platform-admin and deliver a
 // previous bill-layout object. Render the server's payable directly if the
 // helper is absent; never recompute amounts in the browser.
 const amount=breakdown.payable??b.payable;
 const payable=typeof l.payableSummary==='function'?l.payableSummary(breakdown,b):
  (amount==null?'':`<div class="v483-bill-payable"><small>मिळणारी रक्कम</small><strong>₹${esc(money(Math.max(0,Number(amount))))}</strong><span>${esc(b.litres)} लि.</span></div>`);
 const milk=typeof l.milkTable==='function'?l.milkTable(b.milk_lines,b.start,b.end):
  `<div class="receipt-table-wrap"><table aria-label="दूध नोंदी"><thead><tr><th>दि.</th><th>वेळ</th><th>लि.</th><th>FAT</th><th>SNF</th><th>दर ₹</th><th>रक्कम ₹</th></tr></thead><tbody>${(b.milk_lines||[]).map(r=>`<tr><td>${esc(r.date)}</td><td>${r.session==='evening'?'संध्या.':'सकाळ'}</td><td>${esc(r.litres)}</td><td>${esc(r.fat)}</td><td>${esc(r.snf)}</td><td>${esc(money(r.rate))}</td><td>${esc(money(r.amount))}</td></tr>`).join('')}</tbody></table></div>`;
 const deductions=breakdown.finance_deductions||(breakdown.deductions||[]).map(([label,recovered])=>({label,recovered,outstanding:0}));
 const finances=typeof l.financeTable==='function'?l.financeTable(breakdown,b):
  `<div class="v458-finance"><table class="v458-finance-table"><thead><tr><th>तपशील</th><th>जमा / कपात ₹</th><th>येणे बाकी ₹</th></tr></thead><tbody>${(breakdown.credits||[]).map(([label,value])=>`<tr><th>${esc(label)}</th><td>${esc(money(value))}</td><td></td></tr>`).join('')}${deductions.map(r=>`<tr><th>${esc(r.label)}</th><td>${Number(r.recovered)>0?'−':''}${esc(money(Math.abs(Number(r.recovered||0))))}</td><td>${esc(money(r.outstanding))}</td></tr>`).join('')}<tr><th>एकूण देय / बाकी</th><td>${esc(money(Math.max(0,Number(breakdown.payable))))}</td><td>${esc(money(breakdown.total_outstanding||0))}</td></tr></tbody></table></div>`;
 return `<div class="br-receipt"><div class="br-receipt-head"><b>दूध बिल · नमुना</b><span>${esc(b.start)} – ${esc(b.end)}</span><small>${esc(data.chart_name)}</small></div>${payable}
 <div class="br-grid br-summary"><div>मूळ दूध रक्कम<br><b>₹${esc(money(data.original_amount))}</b></div><div>बदलानंतर देय<br><b>₹${esc(money(Math.max(0,Number(b.payable))))}</b></div></div>${milk}
 <p class="br-total">एकूण दूध <b>${esc(b.litres)} लि.</b></p>${b.billable_litres!=null&&Number(b.billable_litres)!==Number(b.litres)?`<p class="br-total">देय दूध <b>${esc(b.billable_litres)} लि.</b></p>`:''}${finances}</div>${Number(data.owner_reserve)?`<p class="br-note">फक्त मालकासाठी · राखीव ₹${esc(money(data.owner_reserve))} (शेतकऱ्याच्या नियमित बिलात दाखवले जात नाही)</p>`:''}`;
}
function rateProof(x){
 const rate=v=>Number(v).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:4});
 if(x.chart_rate==null)return '';
 const delta=(x.rate_difference||[]).map(v=>(Number(v)>0?'+':'')+rate(v)).join(' / ');
 const actual=(x.rates||[]).map(rate).join(' / ');
 return `<div class="br-rate-proof"><div><small>दरपत्रक ₹/लि.</small><b>₹${esc(rate(x.chart_rate))}</b></div><div><small>बिलातील दर ₹/लि.</small><b>₹${esc(actual)}</b></div><div><small>दरातील बदल</small><b>${esc(delta)}</b></div></div>${Number(x.reserve)>0?`<p class="br-reserve-note">मालकासाठी राखीव ₹${esc(rate(x.reserve))}</p>`:''}${x.rate_applications?.length===0&&x.mode==='NONE'?'<small class="br-applied-rule">या नमुन्यावर अतिरिक्त दर लागू नाही.</small>':''}${(x.rate_applications||[]).map(a=>`<small class="br-applied-rule">${esc(a.name)} · ${esc(payouts[a.payout]||a.payout)} · ₹${esc(rate(a.amount))}</small>`).join('')}`;
}
function currentRateView(r){
 const money=v=>v==null?'—':Number(v).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:4});
 return `<section class="br-card br-current-rate"><h4>चालू बिल · रोल ${esc(r.code)}</h4><p class="br-note">${esc(r.start)} – ${esc(r.end)} · फक्त मंजूर दूध नोंदी. बिल बदललेले नाही.</p>
 ${r.rows.length?`<div class="br-current-table"><table><thead><tr><th>दिनांक / पाळी</th><th>लि.</th><th>FAT</th><th>SNF</th><th>मूळ दर ₹</th><th>बिल दर ₹</th><th>फरक ₹</th></tr></thead><tbody>${r.rows.map(x=>`<tr><td>${esc(x.date)} · ${x.session==='evening'?'संध्या.':'सकाळ'}</td><td>${esc(x.litres)}</td><td>${esc(x.fat)}</td><td>${esc(x.snf)}</td><td>${esc(money(x.chart_rate))}</td><td><b>${esc(money(x.rate))}</b></td><td>${x.difference!=null&&Number(x.difference)>0?'+':''}${esc(money(x.difference))}</td></tr>`).join('')}</tbody></table></div><small>मूळ दर — : जुन्या नोंदीचे दरपत्रक उपलब्ध नाही.</small>`:'<p>या टर्ममध्ये मंजूर दूध नोंदी नाहीत.</p>'}
 ${Number(r.reserve)>0?`<p class="br-reserve-note">फक्त मालकासाठी राखीव ₹${esc(money(r.reserve))}</p>`:''}
 ${(r.applications||[]).map(a=>`<small class="br-applied-rule">${esc(a.name)} · ${esc(payouts[a.payout]||a.payout)} · ₹${esc(money(a.amount))}</small>`).join('')}</section>`;
}
function migrationView(m,effective,labels){
 if(!m)return '';
 const c=m.counts||{}, modes={IMMEDIATE:'नियमित बिल',DEFERRED:'दिवाळी',NONE:'लागू नाही'};
 const retained=Object.entries(m.custom_compatibility||{});
 return `<section class="br-migration"><h4>जुने शेतकरी नियम · स्थलांतर</h4><p class="br-note">${esc(effective)} पासूनच लागू. सध्याच्या बिलावर बदल नाही.</p>
 <div class="br-migration-count"><b>${esc(m.farmers)}</b> शेतकरी · ${esc(m.inherited)} पूर्वीचे अनामत दर जतन</div>
 <div class="br-grid"><div><small>अनामत असलेले / शून्य दर</small><b>${c.anamat||0} / ${c.anamat_zero||0}</b></div><div><small>फरक / लिटर घट</small><b>${c.difference||0} / ${c.quantity||0}</b></div><div><small>व्याजाचा वेगळा दर</small><b>${c.interest_override||0}</b></div><div><small>अॅडव्हान्स बाकी असलेले</small><b>${c.advance||0}</b></div></div>
 <table class="br-migration-table"><thead><tr><th>मूळ बक्षीस पसंती</th><th>पूर्वी</th><th>पुढील बिल</th></tr></thead><tbody>${Object.entries(modes).map(([key,label])=>`<tr><td>${label}</td><td>${m.bonus_before[key]||0}</td><td>${m.bonus_after[key]||0}</td></tr>`).join('')}</tbody></table>
 ${m.counts.bonus_changed?`<p class="br-warning">${m.counts.bonus_changed} शेतकऱ्यांचा बक्षीस प्रकार बदलणार. जुने प्रकार ठेवण्यासाठी शेतकऱ्यानुसार पर्याय निवडा.</p>`:''}
 ${retained.length?`<p class="br-note">पूर्वीचे स्वतंत्र नियम व त्यांची बाकी जशीच्या तशी: ${retained.map(([key,names])=>esc(labels[key]||key)+' · '+names.map(esc).join(', ')).join(' | ')}. त्यांची दुसरी कपात तयार होणार नाही. दूध दराचे नियम नमुन्यात तपासले आहेत; इतर स्वतंत्र कपातींचा पूर्ण नमुना अधिक नियमांत पहा.</p>`:''}
 ${m.dairy_rate_changes?.length?`<p class="br-warning">डेअरीचे दर बदलणार: ${m.dairy_rate_changes.map(k=>esc(labels[k]||k)).join(', ')}</p>`:''}
 ${m.disabled_existing?.length?`<p class="br-warning">पुढील बिलात बंद होणारे जुने नियम: ${m.disabled_existing.map(k=>esc(labels[k]||k)).join(', ')}. कृपया तपासा.</p>`:''}
 <p class="br-note">जुनी अॅडव्हान्स, व्याज, शुल्क करार, स्वतंत्र नियम व जमा बाकी त्यांच्या मूळ नोंदींशी जोडलेली राहतील.</p></section>`;
}
// Owner policy is a dated, read-only summary; payouts stay in Accounts.
function ownerPolicyView(d){
 const k=d.kapat||{};
 const render=(sp,day,legacy,interest)=>{
  const keys=sp?.enabled||['anamat','difference','interest','quantity','advance','digital'];
  const bonus=sp?.enabled.includes('bonus')?sp.bonus_rate:!sp?legacy?.rate:null;
  const items=keys.filter(key=>key!=='bonus').map(key=>[d.basic_rules[key],({
    anamat:'शेतकऱ्यानुसार ₹/लि.',difference:'शेतकऱ्यानुसार ₹/लि.',
    interest:interest?.enabled?interest.rate+'% / '+(interest.basis==='ANNUAL'?'वर्ष':'बिल (जुना नियम)'):'०% / वर्ष',
    quantity:'शेतकऱ्यानुसार',advance:'अॅडव्हान्स खात्यानुसार',digital:'मंजूर शुल्क'
  })[key]||'लागू']);
  if(Number(bonus)>0)items.push(['बक्षीस','₹'+bonus+' / लि.',sp?.bonus_mode==='AUTO_ANAMAT'?'अनामत असल्यास दिवाळीला; नसल्यास दूध दरात.':({ALL_IMMEDIATE:'सर्वांना दूध दरात',ALL_DEFERRED:'सर्वांना दिवाळीला',MANUAL:'शेतकऱ्यानुसार'})[sp?.bonus_mode]||'पूर्वीचा शेतकरीनुसार नियम']);
  for(const r of latest(d.rules,day).filter(r=>r.definition.enabled)){const x=r.definition;items.push([x.name,x.kind==='RATE'?'₹'+x.amount+' / लि.':x.amount+' · '+(operators[x.operator]||''),x.kind==='RATE'?payouts[x.payout]:null]);}
  return items.map(([label,value,note])=>'<div class="br-owner-row"><div><b>'+esc(label)+'</b>'+(note?'<small>'+esc(note)+'</small>':'')+'</div><strong>'+esc(value)+'</strong></div>').join('')||'<p class="br-note">कपात नियम सक्रिय नाहीत.</p>';
 };
 const current=render(k.current,d.today,k.legacy_bonus,k.interest_current),next=render(k.next_definition,k.next_start,k.legacy_bonus_next,k.interest_next);
 return '<section class="br-card br-owner-policy"><h3>डेअरीची कपात</h3><p class="br-note">नियम प्रशासक ठरवतो. अनामत, फरक, वार्षिक व्याज, हप्ता व लिटर घट शेतकरी → कपात येथे बदला.</p>'+(next!==current?'<p class="br-note"><b>पुढील बिलापासून · '+esc(k.next_start)+'</b></p>'+next+'<details class="br-owner-next"><summary>चालू बिलाचे नियम</summary>'+current+'</details>':current)+'</section>';
}
function v541ProposalView(d){
 const p=d.kapat?.proposal;if(!p)return '';
 const money=v=>Number(v||0).toLocaleString('en-IN',{maximumFractionDigits:1});
 const old=p.current,newSpec=p.preview.definition,labels=d.basic_rules||{},modes={AUTO_ANAMAT:'अनामत असल्यास दिवाळी; नसेल तर दूध दरात',ALL_DEFERRED:'सर्वांना दिवाळी',ALL_IMMEDIATE:'सर्वांना दूध दरात',MANUAL:'शेतकऱ्यानुसार'};
 const render=sp=>sp?'<ul>'+((sp.enabled||[]).map(key=>'<li>'+esc(labels[key]||key)+(key==='bonus'?' · ₹'+esc(sp.bonus_rate)+'/लि. · '+esc(modes[sp.bonus_mode]):key==='interest'?' · '+esc(sp.interest_rate)+'% / वर्ष':'')+'</li>').join('')||'<li>कपात नाही</li>')+'</ul>':'<p>पूर्वीचे शेतकरीनुसार नियम</p>';
 return `<section class="br-card v541-proposal"><h3>नवीन कपात नियम · मंजुरी बाकी</h3><p class="br-note">प्रस्तावित लागू तारीख: ${esc(p.effective_from)}. मंजुरी होईपर्यंत सध्याचे नियम कायम.</p><div class="v541-rule-compare"><div><h4>सध्याचे</h4>${render(old)}</div><div><h4>प्रस्तावित</h4>${render(newSpec)}</div></div><p class="br-note">प्रशासकाची नोंद: ${esc(p.request.approval_note)}</p>${migrationView(p.preview.migration,p.effective_from,labels)}${p.before_preview?'<div class="v541-rule-compare"><div><h4>सध्याचे नमुना देय</h4>'+p.before_preview.samples.map(x=>'<p>'+esc(x.name)+' · ₹'+esc(money(x.payable))+'</p>').join('')+'</div><div><h4>नवीन नमुना देय</h4>'+p.preview.samples.map(x=>'<p>'+esc(x.name)+' · ₹'+esc(money(x.payable))+'</p>').join('')+'</div></div>':'<p class="br-note">पूर्वीच्या स्वतंत्र नियमांचा अचूक तुलनात्मक नमुना उपलब्ध नाही; खाली प्रस्तावित बिल पहा.</p>'}<details><summary>संपूर्ण नमुना बिल पहा · १०० लिटर</summary><div class="br-preview-grid">${p.preview.samples.map(x=>'<div class="br-sample-bill"><h4>'+esc(x.name)+'</h4>'+rateProof(x)+billView({bill:x.bill,chart_name:p.preview.chart_name,original_amount:x.original_amount,owner_reserve:x.reserve})+'</div>').join('')}</div></details><div class="v541-proposal-actions"><button type="button" data-v541-decision="accept">नवीन नियम मंजूर करा</button><button type="button" class="br-secondary" data-v541-decision="reject">बदल नाकारा / चर्चा करा</button></div><p role="status" data-v541-decision-status></p></section>`;
}
async function mount(host,{api,base='/api/v2/rules',admin=false,initialTab='rules',legacyPolicy=null,onPolicyChanged=null}){
 host.classList.add('br-workspace');host.innerHTML='<p>माहिती येत आहे…</p>';
 let d,selected=new Set(),tab=initialTab,editing=null,previewResult=null,previewSeq=0,previewTimer=null;
 const request=(path='',method='GET',body)=>api(base+path,method,body);
 try{d=await request();if(admin&&d.kapat?.next_start)d.open_start=d.kapat.next_start}catch(e){host.textContent=e.message;return}
 if(!host.isConnected)return;
 if(!admin&&initialTab!=='accounts'){host.classList.add('br-owner-view');host.innerHTML=v541ProposalView(d)+ownerPolicyView(d);
  if(d.kapat?.proposal)host.querySelectorAll('[data-v541-decision]').forEach(button=>button.onclick=async()=>{
   const accept=button.dataset.v541Decision==='accept',status=host.querySelector('[data-v541-decision-status]'),buttons=host.querySelectorAll('[data-v541-decision]');
   if(!confirm(accept?'नवीन नियम मंजूर करायचे? जुनी बिले बदलणार नाहीत.':'प्रस्ताव नाकारायचा? सध्याचे नियम कायम राहतील.'))return;
   buttons.forEach(b=>b.disabled=true);
   try{await request('/kapat/decision','POST',{proposal_id:d.kapat.proposal.id,accept});await mount(host,{api,base,admin,initialTab});}
   catch(e){status.textContent=e.message;buttons.forEach(b=>b.disabled=false);}
  });return;}
 selected=new Set(latest(d.rules,d.open_start).filter(r=>r.definition.enabled).map(r=>r.id));
 const tabs=admin?{rules:'नियम',preview:'बिल नमुना',farmers:'गट',settings:'बिल मांडणी'}:{accounts:'बाकी / वाटप'};
 const render=()=>{if(!host.isConnected)return;host.innerHTML=`${admin?`<nav class="br-tabs" aria-label="कपात नियम">${Object.entries(tabs).map(([key,label])=>btn(label,'tab:'+key,`aria-pressed="${tab===key}"`)).join('')}</nav>`:''}<p data-br-status class="br-status" role="status"></p><div data-br-content></div>`;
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
 const refresh=async()=>{d=await request();if(admin&&d.kapat?.next_start)d.open_start=d.kapat.next_start;render()};
 function renderRules(h){
 const active=latest(d.rules),drafts=d.rules.filter(r=>r.status==='DRAFT');
 if(editing){h.innerHTML='<div data-br-editor></div>';editor(h.firstElementChild,editing);return}
 h.innerHTML=section('डेअरीचे नियम',`<div class="br-actions br-top-actions">${btn('＋ नवीन नियम','new')}${!admin?btn('मूलभूत नियम निवडा','tab:setup'):''}</div>
 ${!admin?`<div class="br-basic-chips">${(d.ui?.basic||[]).map(k=>'<span>'+esc(d.basic_rules[k])+'</span>').join('')||'मूलभूत नियम निवडलेले नाहीत'}</div>`:''}
 ${active.map(card).join('')||'<p class="br-note">नवीन नियम जोडा किंवा आधीचे मूलभूत नियम निवडा.</p>'}
 ${drafts.length?'<h4>मंजुरी बाकी</h4>'+drafts.map(card).join(''):''}
 <details><summary>अधिक पर्याय</summary><div class="br-actions">${!admin?btn('बिल मांडणी व मदत','tab:settings')+btn('इतिहास','tab:audit')+(d.groups.length?btn('जुने शेतकरी गट','tab:farmers'):''):''}</div><details><summary>सर्व आवृत्त्या</summary>${d.rules.map(r=>`<p>${esc(r.definition.name)} · v${r.revision} · ${esc(r.effective_from)} · ${r.status==='ACTIVE'?'मंजूर':r.status==='DISCARDED'?'रद्द':'मसुदा'}</p>`).join('')||'—'}</details></details>`);
 }
 function card(r){const sp=r.definition;return `<div class="br-rule"><div><b>${esc(sp.name)}</b><small>${sp.assignment_required?'निवडक शेतकरी':'डेअरी नियम'} · ${esc(sp.amount)} · ${esc(operators[sp.operator])}</small>${Object.keys(sp.variants||{}).length?`<small>${Object.values(sp.variants).map(v=>esc(v.name)).join(' · ')}</small>`:''}</div><span class="br-tag ${r.status==='DRAFT'?'pending':''}">${r.status==='DRAFT'?'मसुदा':sp.enabled?(r.effective_from>d.today?'नियोजित':'सक्रिय'):'बंद'}</span><div class="br-actions">${btn('बदल','edit:'+r.id)}${btn('बिल पहा','pick:'+r.id)}${!admin&&r.status==='ACTIVE'&&sp.enabled&&sp.allow_override?btn('शेतकरी निवडा','types:'+r.id):''}${admin&&r.status==='DRAFT'?btn('रद्द','discard:'+r.id):''}</div></div>`}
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
 h.innerHTML=billView(result)+(admin?Object.keys(result.activation_digests).map(id=>`<div class="br-approval"><b>${esc(d.rules.find(r=>r.id===Number(id))?.definition.name)}</b>${btn('नियम मंजूर करा','activate:'+id)}</div>`).join(''):'');
 }
 function renderGroups(h){h.innerHTML=section('शेतकरी गट',`<form data-br-form="group" class="br-inline">${input('name','नवीन गटाचे नाव','','text','required')}<button>जोडा</button></form><p>${d.groups.map(g=>esc(g.name)).join(' · ')||'गट नाहीत'}</p><form data-br-form="assign">${select('group_id','गट',{'':'गट काढा',...obj(d.groups)},'')}${multi('farmer_ids','शेतकरी रोल',d.farmers)}${dates(d)}<button>गट जतन करा</button></form>`);}
 async function renderAccounts(h){
 h.textContent='माहिती येत आहे…';try{const data=await request('/accounts');if(!h.isConnected)return;
 const rs=latest(d.rules).filter(r=>['RATE','RESERVE','RECOVERY'].includes(r.definition.kind));
 h.innerHTML=section('राखीव / बाकी',`<div class="br-account-list">${data.accounts.map(a=>`<div class="br-rule"><b>${esc(d.farmers.find(f=>f.id===a.farmer_id)?.name||a.farmer_id)}</b><small>${esc(rs.find(r=>r.rule_key===a.rule_key)?.definition.name||'नियम')}</small><span>राखीव ₹${esc(a.reserve||0)} · बाकी ₹${esc(a.debt||0)}</span></div>`).join('')||'आत्तापर्यंत नोंदी नाहीत.'}</div><form data-br-form="account"><div class="br-grid">${select('action','प्रकार',{debt:'बाकी नोंदवा',release:'राखीव वाटप'},'debt')}${select('rule_key','नियम',Object.fromEntries(rs.map(r=>[r.rule_key,r.definition.name])),'')}${select('farmer_id','शेतकरी',obj(d.farmers),'')}${num('amount','रक्कम ₹','')}${dates(d)}</div><button>जतन करा</button></form><p class="br-note">वाटप पुढील निवडलेल्या बिलात जमा होईल. शून्य रक्कम जतन करून प्रलंबित वाटप रद्द करता येईल.</p>${data.releases.map(r=>`<p>${esc(d.farmers.find(f=>f.id===r.farmer_id)?.name)} · ${esc(r.term_end)} · ₹${esc(r.amount)}</p>`).join('')}`);
 }catch(e){h.textContent=e.message}
 }
 async function renderAudit(h){try{const data=await request('/audit');if(!h.isConnected)return;
 const actions={RULE_DRAFT:'मसुदा',RULE_ACTIVATE:'मंजुरी',RULE_DISCARD:'मसुदा रद्द',RULE_ASSIGN:'गट बदल',RULE_GROUP:'नवीन गट',RULE_OVERRIDE:'शेतकरी नियम बदल',RULE_PRESENTATION:'बिल मांडणी',RULE_SUPPORT:'मदत परवानगी',RULE_DEBT:'बाकी नोंद',RULE_RELEASE_DRAFT:'वाटप प्रस्ताव'};
 h.innerHTML=section('अलीकडील बदल',data.events.map(e=>'<details><summary>'+esc(actions[e.action]||e.action)+' · '+esc(e.date.slice(0,10))+'</summary><small>वापरकर्ता #'+esc(e.user_id)+'</small><p>'+esc(e.details?.definition?.name||e.details?.name||e.details?.rule_key||'')+'</p><p>#'+esc(e.entity_id)+'</p></details>').join('')||'<p>अजून बदल नाहीत.</p>');}catch(e){h.textContent=e.message}}
 function renderSettings(h){h.innerHTML=section('सामान्य कपातींची बिल मांडणी',`<form data-br-form="presentation">${Object.entries(d.standard_labels).map(([key,label])=>{const s=d.presentation.standard?.[key]||{};return `<details><summary>${esc(label)}</summary><div class="br-grid">${input('label_'+key,'बिलावर नाव',s.label||label)}${select('display_'+key,'तपशील',{DETAIL:'नाव व तपशील',AMOUNT:'फक्त रक्कम'},s.display||'DETAIL')}${num('order_'+key,'क्रम',s.order??100)}${check('zero_'+key,'शून्य दाखवा',s.show_zero)}</div></details>`}).join('')}${dates(d)}<button>मांडणी जतन करा</button></form>`);}

 host.onclick=async e=>{const b=e.target.closest('[data-br]');if(!b||!host.contains(b)||b.disabled)return;const [action,id]=b.dataset.br.split(':');try{
 if(action==='tab'){if(!Object.hasOwn(tabs,id))return;tab=id;editing=null;render();return}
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
 const approval_note=prompt('मालकाची मंजुरी संदर्भ / नोंद');if(!approval_note||approval_note.trim().length<5)return;await request('/activate/'+id,'POST',{digest:previewResult.activation_digests[id],approval_note});previewResult=null;tab='rules';await refresh();if(onPolicyChanged)await onPolicyChanged();}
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
 else if(action==='kapat-interest'){await request('/kapat/interest','PUT',{rate:v.rate});await refresh()}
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
 const day=d.open_start,reference=day,current=latest(d.rules,reference),rs=current.filter(r=>r.definition.enabled&&r.definition.allow_override&&!(r.definition.kind==='RATE'&&d.kapat?.current?.enabled.includes('bonus')));
 const a=(d.assignments||[]).filter(r=>r.effective_from<=reference).at(-1);
 const overrides=d.overrides||[];
 host.innerHTML=rs.length?`<div class="br-profile-head"><b>शेतकरी प्रकार</b></div><form data-br-profile-rules>${rs.map(r=>{
  const sp=r.definition,asOf=r.effective_from>reference?r.effective_from:reference,o=overrides.filter(o=>o.rule_key===r.rule_key&&o.effective_from<=asOf).at(-1)||{},choices=ruleTypeOptions(sp);
  const choice=typeChoice(sp,o),legacyCustom=choice==='OVERRIDE'&&!choices.OVERRIDE;
  if(legacyCustom)choices.OVERRIDE='पूर्वीचा वेगळा दर';
  const selected=choice in choices?choice:Object.keys(choices)[0];
  const effective=[day,r.effective_from].sort().at(-1);
  const future=overrides.filter(o=>o.rule_key===r.rule_key&&o.effective_from>asOf).at(-1);
  return `<div class="br-profile-rule" data-br-profile-rule="${esc(r.rule_key)}" data-br-initial="${esc(selected)}"><div class="br-profile-row">${select('choice',esc(sp.name),choices,selected)}</div>
  <div class="br-grid" data-br-individual ${selected==='OVERRIDE'?'':'hidden'}>${num('amount',ruleAmountLabel(sp),o.amount??'')}${sp.kind==='QUANTITY'?num('base_litres','प्रति (लि.)',o.base_litres??''):''}${sp.kind==='RATE'?select('payout','वाटप',{'':'मूळ पर्याय',...payouts},o.payout||''):''}</div>
  ${(sp.farmer_ids?.length||sp.center_ids?.length||sp.group_ids?.length)?'<small>जुनी व्याप्ती कायम.</small>':''}<small data-br-type-summary></small>${future?`<small>नियोजित बदल: ${esc(future.effective_from)}</small>`:''}
  <input type="hidden" name="effective_from" value="${esc(effective)}"></div>`;
 }).join('')}${embedded?'': '<button type="submit">बदल जतन करा</button>'}</form>` :'';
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
 host.insertAdjacentHTML('beforeend','<p data-br-status role="status"></p>');
 host.onsubmit=async e=>{e.preventDefault();e.stopPropagation();if(embedded)return;const f=e.target,b=f.querySelector('button');if(b)b.disabled=true;try{if(f.hasAttribute('data-br-farmer-group')){const v=formValues(f);await api(base+'/assignments','PUT',{farmer_ids:[farmerId],group_id:Number(v.group_id)||null,effective_from:v.effective_from});}else {const changes=host.collectRuleChanges();if(changes.length)await api(url+'/overrides','PUT',{changes});}host.querySelector('[data-br-status]').textContent='जतन झाले';for(const row of host.querySelectorAll('[data-br-profile-rule]'))initial.set(row.dataset.brProfileRule,JSON.stringify(collectRow(row)));changed.clear();}catch(e){error(host,e)}finally{if(b)b.disabled=false}};
 }catch(e){host.textContent=e.message}
}
async function adminSetup(host,{api,base,onApproved=null}){
 host.classList.add('br-workspace','br-admin-setup');
 const request=(path,method='GET',body)=>api(base+path,method,body);
 let d=await request(''),k=d.kapat,sp=k.next_definition||k.definition||k.migration?.suggestion||{enabled:[],anamat_rate:0,bonus_rate:0,bonus_mode:'AUTO_ANAMAT',chart_basis:'BASE',interest_rate:0,interest_basis:'ANNUAL',interest_method:'REDUCING_BALANCE',day_count:'ACTUAL_365',anamat_distribution:''};
 if(k.pending&&!k.definition&&!d.farmers.length)sp={...sp,enabled:[],bonus_rate:0,interest_rate:0};
 let result=null,reviewed=null;
 const configured=latest(d.rules,k.next_start).filter(r=>r.definition.enabled);
 const future=[...new Map(d.rules.filter(r=>r.status==='ACTIVE'&&r.effective_from>k.next_start).sort((a,b)=>a.revision-b.revision).map(r=>[r.rule_key+'|'+r.effective_from,r])).values()].filter(r=>r.definition.enabled);
 const conflicts={...k.migration?.custom_compatibility};
 for(const r of future.concat(configured)){
  const key={RATE:'bonus',ANAMAT:'anamat',QUANTITY:'quantity'}[r.definition.kind];if(key)conflicts[key]=[...new Set([...(conflicts[key]||[]),r.definition.name])];
 }
 const rateRules=[...new Map(future.filter(r=>r.definition.kind==='RATE').concat(configured.filter(r=>r.definition.kind==='RATE')).map(r=>[r.rule_key,r])).values()];
 const rateDetails=rateRules.map(r=>{const sp=r.definition;return `<div class="br-rate-rule"><div><strong>${esc(sp.name)}</strong><span class="br-tag">${r.effective_from>k.next_start?'नियोजित':'सक्रिय'}</span></div><b>₹${esc(sp.amount)} / लि.</b><small>${sp.chart_basis==='BASE'?'मूळ दरावर':'दरात आधीच समाविष्ट'} · ${esc(payouts[sp.payout])} · ${esc(r.effective_from)}</small>${Object.values(sp.variants||{}).map(v=>`<small>${esc(v.name)} · ₹${esc(v.amount??sp.amount)}/लि. · ${esc(payouts[v.payout||sp.payout])}</small>`).join('')}<label class="br-check"><input name="replace_bonus_keys" type="checkbox" value="${esc(r.rule_key)}">पुढील बिलापासून हा जुना नियम बंद करा</label></div>`;}).join('');

 const modes={AUTO_ANAMAT:'अनामत असेल तर दिवाळी; नसेल तर नियमित दर',MANUAL:'शेतकऱ्यानुसार प्रकार',ALL_IMMEDIATE:'सर्वांना नियमित दर',ALL_DEFERRED:'सर्वांना दिवाळी'};
 host.innerHTML=`<div class="br-admin-heading"><h3>${k.pending?'नवीन डेअरी · नियम मंजुरी':'डेअरी · कपात सेटअप'}</h3><p class="br-note">${k.pending?'कपात नसल्यास कोणताही नियम निवडू नका. प्रत्यक्ष दरपत्रक नंतरही जोडता येईल.':'मालकाच्या मंजुरीनंतरच बदल लागू होतील. जुनी बिले तशीच राहतील.'} · ${esc(k.next_start)}</p></div>
 ${k.migration?.available?`<div class="br-migration"><b>जुने शेतकरी नियम आपोआप आणले जातील</b><p class="br-note">शेतकऱ्यांची अनामत, फरक व लिटर घट कायम. बक्षीस पद्धतीचा बदल नमुन्यात तपासून मंजूर करा.</p>${k.definition?'<button type="button" data-use-legacy>पूर्वीचे डेअरी दर आणा</button>':''}</div>`:''}
 ${k.proposal?'<div class="br-migration"><b>मालकाची मंजुरी बाकी</b><p>प्रस्तावित नियम लागू झालेले नाहीत. नवीन प्रस्ताव पाठवल्यास जुना प्रस्ताव बदलला जाईल.</p></div>':''}<form id="kapatConfig"><div class="br-admin-columns"><section class="br-card br-admin-chart"><h4>दरपत्रक व नमुना</h4>
 ${select('chart_id','दूध खरेदी दरपत्रक',{'':'फक्त नमुना दर',...obj(d.charts)},d.charts.find(c=>!c.effective_from||c.effective_from<=k.next_start&&(!c.effective_to||c.effective_to>=k.next_start)&&(!c.status||c.status==='ACTIVE'))?.id||'')}
 ${k.pending?`<details><summary>खरेदी दरपत्रक जोडा</summary><div class="br-grid">${select('milk_type','दूध प्रकार',{cow:'गाय',buffalo:'म्हैस'},'cow')}${select('chart_type','दरपत्रक प्रकार',{FIXED_RATE:'ठराविक दर',FAT_ONLY:'FAT',FAT_SNF_MATRIX:'FAT / SNF'},'FIXED_RATE')}${num('fixed_rate','ठराविक दर ₹/लि.','')}${num('fat_increment','FAT पायरी','0.1')}${num('snf_increment','SNF पायरी','0.1')}</div><label>दरपत्रक CSV (FAT,SNF,दर; FAT-only साठी SNF रिकामे)<textarea name="chart_rows" rows="4" placeholder="3.5,8.5,42"></textarea></label><button type="button" data-add-chart>दरपत्रक जतन करा</button></details>`:''}
 <div class="br-grid">${num('fat','नमुना FAT','3.5')}${num('snf','नमुना SNF','8.5')}${num('sample_rate','नमुना दर ₹/लि.','42')}${select('sample_shift','नमुना पाळी',{morning:'सकाळ',evening:'संध्याकाळ'},'morning')}</div>
 </section><section class="br-card br-admin-options"><h4>लागू कपात</h4>${k.pending?'<p class="br-note">कपात नाही: सर्व नियम रिकामे ठेवा.</p>':''}<div class="br-checklist">${Object.entries(d.basic_rules).map(([key,label])=>conflicts[key]&&key!=='bonus'?`<div class="br-managed-rule"><span aria-hidden="true">✓</span><b>${esc(label)}</b><small>स्वतंत्र दर / कपात</small></div>`:`<label class="br-check"><input type="checkbox" name="enabled" value="${key}" ${sp.enabled.includes(key)?'checked':''}>${esc(label)}</label>`).join('')}</div></section></div>
 ${conflicts.bonus?`<section class="br-card br-existing-rate"><h4>बक्षीस · डेअरीचा दर नियम</h4>${rateDetails||'<p class="br-note">नियम पुढील तारखेस नियोजित आहे.</p>'}<button type="button" class="br-secondary" data-edit-rate>जुन्या नियमाचा तपशील</button><p class="br-note">नवीन बक्षीस निवडल्यावर बदलण्यासाठी वरील जुना नियम निवडा. जुनी बिले आणि जमा बक्षीस कायम राहतील.</p></section>`:''}
 <div class="br-admin-columns br-admin-values">
 <div class="br-card" data-kapat-fields="anamat"><h4>अनामत</h4><div class="br-grid"><p class="br-note">रक्कम मालक प्रत्येक शेतकऱ्याच्या कपातीत ठरवेल. नवीन शेतकरी ₹०.</p>${input('anamat_distribution','अनामत वाटप कधी? (ऐच्छिक नोंद; दर नाही)',sp.anamat_distribution,'text','placeholder="उदा. दिवाळीत"')}</div></div>
 <div class="br-card" data-kapat-fields="bonus"><h4>बक्षीस</h4><div class="br-grid">${num('bonus_rate','बक्षीस ₹/लि.',sp.bonus_rate)}${select('bonus_mode','वाटप',modes,k.managed?sp.bonus_mode:'AUTO_ANAMAT')}${select('chart_basis','दरपत्रकात बक्षीस',{BASE:'समाविष्ट नाही',GROSS:'आधीच समाविष्ट'},sp.chart_basis)}</div>${k.migration?.legacy_bonus_future?check('replace_legacy_bonus','पूर्वीचा नियोजित बक्षीस दर पुढील बिलापासून बदला',false):''}</div>
 <div class="br-card" data-kapat-fields="interest"><h4>अॅडव्हान्स व्याज</h4><div class="br-grid">${num('interest_rate','वार्षिक अॅडव्हान्स व्याज दर (%)',sp.interest_basis==='PER_TERM'?'':sp.interest_rate)}${sp.interest_basis==='PER_TERM'?'<p class="br-note">जुना प्रति बिल दर: '+esc(sp.interest_rate)+'%. नवीन वार्षिक दर स्वतंत्रपणे भरा.</p>':''}${select('interest_method','हिशोब',{REDUCING_BALANCE:'बाकी रकमेवर',SIMPLE:'मूळ रकमेवर'},sp.interest_method)}${select('day_count','वार्षिक दिवस',{ACTUAL_365:'365',ACTUAL_360:'360'},sp.day_count)}</div></div>
 </div><p class="br-note">फरक व लिटर घट शेतकऱ्यानुसार; अॅडव्हान्स हप्ता अॅडव्हान्स खात्यातून; डिजिटल शुल्क मंजूर शुल्क करारानुसार.</p>
 <section class="br-card br-sample-tools"><h4>बिल नमुना तपासा</h4>
 ${select('sample_farmer_id','प्रत्यक्ष दर तपासण्यासाठी शेतकरी (ऐच्छिक)',{'':'फक्त नमुना प्रकार',...Object.fromEntries(d.farmers.map(f=>[f.id,f.code+' · '+(d.centers.find(c=>c.id===f.center_id)?.name||'')]))},'')}
 <button type="button" class="br-secondary" data-current-rate>चालू बिलातील दर पहा</button><div data-current-result></div><small>नमुना १० दिवस, १०० लिटर. निवडलेला रोल असल्यास त्याचे दर नियमही तपासले जातील; अनामत आणि दर शेतकऱ्यानुसार; इतर कपात नमुना आहे. स्वतंत्र दर नियमांचे नमुना प्रकार खाली दिसतील.</small>
 <details><summary>नमुना शेतकऱ्याची कपात</summary><div class="br-grid">${num('sample_anamat','अनामत ₹/लि. (दुसरा नमुना)','2')}${input('difference','फरक ₹/लि.','0','number','min="-100" max="100" step=".0001"')}${num('base_litres','प्रति लिटर','100')}${num('deduction_litres','लिटर घट','0')}${num('advance','नमुना अॅडव्हान्स ₹','0')}${num('installment','हप्ता ₹','0')}${num('fee','मंजूर डिजिटल शुल्क ₹','0')}</div></details>
 <button type="submit">बिल नमुना तपासा</button>${k.pending?'<button type="button" class="br-secondary" data-v541-no-rules>कपात नाही · नियम मंजूर करा</button>':''}</section></form><p role="status" data-br-status class="br-status"></p><div data-kapat-preview></div>
 <details class="br-advanced-admin" ${k.pending?'hidden':''}><summary>अधिक नियम (Admin)</summary><div data-custom-rules></div></details>`;
 const f=host.querySelector('#kapatConfig'),pv=host.querySelector('[data-kapat-preview]');
 function values(){const v=formValues(f);return {definition:{enabled:new FormData(f).getAll('enabled'),anamat_rate:0,anamat_distribution:v.anamat_distribution||'',bonus_rate:v.bonus_rate||0,bonus_mode:v.bonus_mode,chart_basis:v.chart_basis,interest_rate:v.interest_rate||0,interest_basis:'ANNUAL',interest_method:v.interest_method,day_count:v.day_count},replace_bonus_keys:new FormData(f).getAll('replace_bonus_keys'),replace_legacy_bonus:!!v.replace_legacy_bonus,chart_id:Number(v.chart_id)||null,sample_farmer_id:Number(v.sample_farmer_id)||null,sample_shift:v.sample_shift||'morning',fat:v.fat||0,snf:v.snf||0,sample_rate:v.sample_rate||0,sample_anamat:v.sample_anamat||null,difference:v.difference||0,base_litres:v.base_litres||100,deduction_litres:v.deduction_litres||0,advance:v.advance||0,installment:v.installment||0,fee:v.fee||0}}
 function adapt(){const enabled=new FormData(f).getAll('enabled');if(f.elements?.interest_rate){f.elements.interest_rate.required=enabled.includes('interest');f.elements.interest_rate.disabled=!enabled.includes('interest');}for(const el of f.querySelectorAll('[data-kapat-fields]'))el.hidden=!enabled.includes(el.dataset.kapatFields)}
 const currentHost=host.querySelector('[data-current-result]');
 host.querySelector('[data-current-rate]')?.addEventListener('click',async e=>{
  const id=Number(f.elements.sample_farmer_id.value),b=e.currentTarget;
  if(!id){currentHost.textContent='प्रथम शेतकरी निवडा.';return;}
  b.disabled=true;currentHost.textContent='चालू नोंदी तपासत आहे…';
  try{const r=await request('/kapat/current-rate?farmer_id='+id);if(String(id)===f.elements.sample_farmer_id.value)currentHost.innerHTML=currentRateView(r);}
  catch(err){if(String(id)===f.elements.sample_farmer_id.value)currentHost.textContent=err.message;}
  finally{b.disabled=false;}
 });
 f.elements?.sample_farmer_id?.addEventListener('change',()=>currentHost.replaceChildren());
 adapt();f.oninput=()=>{adapt();result=null;pv.replaceChildren();host.querySelector('[data-br-status]').textContent=''};f.onchange=e=>{if(e.target.name==='replace_bonus_keys'&&e.target.checked){const box=f.querySelector('[name=enabled][value=bonus]');if(box)box.checked=true;f.elements.bonus_mode.value='AUTO_ANAMAT';const r=rateRules.find(r=>r.rule_key===e.target.value);if(r&&rateRules.length===1&&!Number(f.elements.bonus_rate.value)){f.elements.bonus_rate.value=r.definition.amount;f.elements.chart_basis.value=r.definition.chart_basis||'BASE';}}f.oninput()};
 host.querySelector('[data-use-legacy]')?.addEventListener('click',()=>{const legacy=k.migration.suggestion;for(const el of f.querySelectorAll('[name=enabled]'))el.checked=legacy.enabled.includes(el.value);for(const key of ['anamat_rate','bonus_rate','bonus_mode','chart_basis','interest_rate','interest_basis','interest_method','day_count'])if(f.elements[key])f.elements[key].value=legacy[key];f.oninput()});
 f.querySelector('[data-add-chart]')?.addEventListener('click',async e=>{const b=e.currentTarget;b.disabled=true;try{const v=formValues(f),fixed=v.chart_type==='FIXED_RATE',entries=fixed?[]:v.chart_rows.trim().split(/\r?\n/).filter(Boolean).map(line=>{const [fat,snf,rate]=line.split(',').map(x=>x.trim());if(!fat||!rate)throw Error('CSV मध्ये FAT,SNF,दर द्या');return {fat_value:fat,snf_value:snf||null,rate}});const saved=await request('/kapat/chart','POST',{name:v.milk_type==='cow'?'गाय दरपत्रक':'म्हैस दरपत्रक',milk_type:v.milk_type,chart_type:v.chart_type,effective_from:k.next_start,fixed_rate:fixed?v.fixed_rate:null,fat_increment:fixed?null:v.fat_increment,snf_increment:v.chart_type==='FAT_SNF_MATRIX'?v.snf_increment:null,entries});const data=await request('');f.elements.chart_id.replaceChildren(new Option('फक्त नमुना दर',''),...data.charts.map(c=>new Option(c.name,c.id)));f.elements.chart_id.value=String(saved.id);host.querySelector('[data-br-status]').textContent='दरपत्रक जतन झाले';result=null;pv.replaceChildren()}catch(err){error(host,err)}finally{b.disabled=false}});
 f.querySelector('[data-v541-no-rules]')?.addEventListener('click',async e=>{
  const b=e.currentTarget;
  if(new FormData(f).getAll('enabled').length){error(host,Error('कपात नाही निवडण्यासाठी आधी सर्व कपात नियम काढा.'));return;}
  if(!confirm('या डेअरीसाठी कोणतेही कपात नियम लागू करायचे नाहीत. मंजूर करायचे?'))return;
  b.disabled=true;
  try{const reviewed=values(),r=await request('/kapat/preview','POST',reviewed);
   if(r.retirement?.length||r.preserved_anamat||r.migration?.disabled_existing?.length||r.migration?.counts?.bonus_changed||r.migration?.dairy_rate_changes?.length){error(host,Error('पूर्वीच्या नियमांचे बदल नमुना बिलातून तपासून मंजूर करा.'));return;}
   const published=await request('/kapat/publish','POST',{...reviewed,digest:r.digest,owner_confirmed:false,setup_confirmed:true,approval_note:'कपात नाही · प्रशासक मंजुरी'});
   if(onApproved){await onApproved(published);return;}
   await adminSetup(host,{api,base,onApproved});host.querySelector('[data-br-status]').textContent='डेअरीचे नियम मंजूर झाले. WhatsApp निमंत्रण पाठवा.';
  }catch(err){error(host,err)}finally{b.disabled=false;}
 });
 f.onsubmit=async e=>{e.preventDefault();const b=f.querySelector('[type=submit]');b.disabled=true;try{host.querySelector('[data-br-status]').textContent='';reviewed=values();result=await request('/kapat/preview','POST',reviewed);if(JSON.stringify(reviewed)!==JSON.stringify(values())){result=null;return;}pv.innerHTML=`${migrationView(result.migration,result.effective_from,d.basic_rules)}${result.retirement?.length?'<div class="br-migration"><b>जुना नियम बंद होईल</b><p>'+result.retirement.map(r=>esc(r.name)+' · '+esc(r.effective_from)).join('<br>')+'</p><small>जुनी बिले व जमा रक्कम कायम.</small></div>':''}<h4>१० दिवस · १०० लिटर · ${esc(result.chart_name)}</h4><p class="br-note">दरातील बदल हा बिलात प्रत्यक्ष दिसणारा दर आहे. निवडक केंद्र, गट किंवा शेतकऱ्याचा दर तपासण्यासाठी वर रोल निवडा.</p><div class="br-preview-grid">${result.samples.map(x=>`<div class="br-sample-bill"><h4>${esc(x.name)}</h4>${rateProof(x)}${billView({bill:x.bill,chart_name:result.chart_name,original_amount:x.original_amount,owner_reserve:x.reserve})}</div>`).join('')}</div><p class="br-note">₹१०,००० अॅडव्हान्सवर १० दिवस व्याज नमुना: ₹${esc(result.interest_example)}. हे फक्त नमुना बिल आहे; कोणतीही नोंद तयार होत नाही.</p><form data-publish>${(result.retirement?.length||reviewed.replace_legacy_bonus||result.preserved_anamat||result.migration&&(result.migration.counts.bonus_changed||result.migration.disabled_existing?.length||result.migration.dairy_rate_changes?.length))?check('migration_changes_confirmed','वरील बदल मला मान्य आहेत',false):''}${k.pending?check('setup_confirmed','डेअरीचे निवडलेले नियम व नमुना तपासले',false):''}${input('approval_note','मंजुरी संदर्भ / नोंद','','text','required minlength="5" maxlength="500"')}<button>${k.pending?'डेअरीचे नियम मंजूर करा':'मालकाच्या मंजुरीसाठी पाठवा'}</button><p data-v541-publish-status role="status"></p></form>`;
 pv.querySelector('[data-publish]').onsubmit=async ev=>{ev.preventDefault();const form=ev.target,btn=form.querySelector('button');btn.disabled=true;try{const v=formValues(form);const published=await request('/kapat/publish','POST',{...reviewed,digest:result.digest,owner_confirmed:!!v.owner_confirmed,setup_confirmed:!!v.setup_confirmed,migration_changes_confirmed:!!v.migration_changes_confirmed,approval_note:v.approval_note});if(k.pending&&published.pending)throw Error('बिलिंग सेटअप अद्याप बाकी आहे. खरेदी दरपत्रक व अंतिम मंजुरी तपासा.');if(k.pending&&onApproved){await onApproved(published);return;}await adminSetup(host,{api,base,onApproved});host.querySelector('[data-br-status]').textContent=k.pending?'डेअरीचे नियम मंजूर झाले. WhatsApp निमंत्रण पाठवा.':'प्रस्ताव पाठवला. मालकाच्या मंजुरीपर्यंत सध्याचे नियम लागू.'}catch(err){const msg=form.querySelector('[data-v541-publish-status]');if(msg)msg.textContent=err.message;error(host,err)}finally{btn.disabled=false}};
 }catch(err){error(host,err)}finally{b.disabled=false}};
 const custom=host.querySelector('[data-custom-rules]');if(custom)void mount(custom,{api,base,admin:true,onPolicyChanged:()=>adminSetup(host,{api,base})});
 host.querySelector('[data-edit-rate]')?.addEventListener('click',()=>{const details=host.querySelector('.br-advanced-admin');details.open=true;details.scrollIntoView({block:'start',behavior:'smooth'});});
}
root.DairyAIRules=Object.freeze({mount,farmer,adminSetup});
})(window);
