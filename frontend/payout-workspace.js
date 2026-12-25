/* Bank-file handoff. No bank credentials, no automatic bank login, no offline payment writes. */
'use strict';
window.DairyAIPayouts=(()=>{
 const base='/api/v2/payouts',esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const button=(id,label,primary=false,disabled=false)=>'<button type="button" class="btn vp-btn '+(primary?'primary':'outline')+'" data-p="'+id+'" '+(disabled?'disabled':'')+'>'+esc(label)+'</button>';
 const bankName=b=>({ICICI:'ICICI BizPay360',AXIS:'Axis NEO',SBI:'SBI YONO Business',HDFC:'HDFC ENet'}[b]||b);
 async function mountOwner(host,opt){
  const {api,t,money}=opt, root=base+'/'+opt.kind+'/'+opt.id,valid=()=>host.isConnected&&opt.valid();
  let page=0,filter='ALL',offset=0,busy=false,day=opt.date(),ack=false,review=null,batch=null;
  const status=s=>({AWAITING_BANK_UPLOAD:t('बँकेत अपलोड बाकी','Awaiting bank upload'),AWAITING_RESULT:t('बँक निकाल बाकी','Awaiting bank result'),NEEDS_ATTENTION:t('अयशस्वी व्यवहार तपासा','Check failed payments'),PAID:t('बँकेने पुष्टी केली','Bank confirmed'),OWNER_CONFIRMED:t('मालकाने तपासले','Owner confirmed'),FAILED:t('अयशस्वी','Failed'),SUBMITTED:t('बँकेत पाठवले','Submitted'),GENERATED:t('फाईल तयार','File ready')}[s]||s);
  const get=url=>api(url,'GET',null,{fresh:true,persist:false});
  const action=(url,body={})=>api(url,'POST',body,{fresh:true,persist:false});
  const paint=html=>{if(valid())host.innerHTML='<div class="v501-payout">'+html+'<p data-p-error role="alert" hidden></p></div>';};
  const bind=(id,fn)=>{const b=host.querySelector('[data-p="'+id+'"]');if(b)b.onclick=async()=>{if(busy||!valid())return;busy=true;b.disabled=true;try{await fn();}catch(e){error(e);}finally{busy=false;if(b.isConnected)b.disabled=false;}};};
  const error=e=>{if(!valid())return;let p=host.querySelector('[data-p-error]');if(!p){paint('');p=host.querySelector('[data-p-error]');}p.hidden=false;p.className='vp-alert';p.textContent=e.message||String(e);};
  const tools=()=>'<div class="vp-actions">'+(opt.historyOnly?'':button('review',t('या टर्मचे पेमेंट','This period')))+button('history',t('पेमेंट इतिहास','Payment history'))+'</div>';
  const stats=(count,total)=>'<div class="vp-stats"><div><small>'+t('व्यवहार','Transactions')+'</small><b>'+count+'</b></div><div><small>'+t('बँक देय','Bank amount')+'</small><b>'+money(total)+'</b></div></div>';
  const dateField=()=>'<label>'+t('पेमेंट दिनांक','Payment date')+'<input data-p-date type="date" value="'+esc(day)+'" min="'+esc(opt.date())+'"></label>';
  const wireDate=()=>{const i=host.querySelector('[data-p-date]');if(i)i.onchange=()=>day=i.value;};
  const pager=(count,onPage)=>{bind('prev',()=>{page--;return onPage();});bind('next',()=>{page++;return onPage();});};
  const pagerHtml=count=>'<div class="vp-pager">'+button('prev','‹',false,page===0)+'<span>'+Math.min(page*25+1,count)+'–'+Math.min((page+1)*25,count)+' / '+count+'</span>'+button('next','›',false,(page+1)*25>=count)+'</div>';
  const nav=()=>{bind('review',()=>{page=0;return loadReview();});bind('history',()=>{offset=0;return loadHistory();});};
  const list=rows=>rows.length?rows.map(b=>'<button type="button" class="vp-history-row" data-batch="'+b.id+'"><span><b>#'+b.id+' · '+esc(bankName(b.bank))+'</b><small>'+esc(b.payment_date)+' · '+(b.source_kind==='SALARY'?t('पगार','Salary'):t('दूध बिल','Milk bills'))+' · '+esc(status(b.status))+'</small></span><b>'+money(b.total)+' ›</b></button>').join(''):'<p>'+t('पेमेंट इतिहास नाही','No payment history')+'</p>';
  const bindList=()=>host.querySelectorAll('[data-batch]').forEach(b=>b.onclick=async()=>{if(busy)return;busy=true;try{page=0;filter='ALL';await loadBatch(Number(b.dataset.batch));}catch(e){error(e);}finally{busy=false;}});
  async function loadReview(initial=null){
   review=initial||await get(root+'/review?page='+page+'&size=25');if(!valid())return;
   if(review.batches?.length){paint(tools()+'<h3>'+t('या टर्मचे पेमेंट','Payments for this period')+'</h3>'+list(review.batches));nav();bindList();return;}
   if(!review.managed){paint(tools()+'<p>'+t('या टर्मसाठी जुनी बँक प्रक्रिया उपलब्ध आहे.','This period uses the previous bank workflow.')+'</p>');nav();return;}
   if(!review.enabled){paint(tools()+'<p class="vp-alert">'+esc(bankName(review.bank))+' · '+t('बँक सेटअप प्रशासकाकडून मंजूर होणे बाकी.','Bank setup awaits administrator verification.')+'</p>');nav();return;}
   const r=review;
   paint(tools()+'<h3>'+esc(bankName(r.bank))+' · '+t('पेमेंट तपासा','Review payment')+'</h3>'+stats(r.count,r.total)+
    (Number(r.cash_total)>0?'<p>'+t('रोख देय वेगळे','Cash excluded')+' · '+money(r.cash_total)+'</p>':'')+
    (Number(r.subscription_due)>0?'<p>'+t('सदस्यत्व भरणा समाविष्ट','Subscription included')+' · '+money(r.subscription_due)+'</p>':'')+
    (r.missing_count?'<div class="vp-alert"><b>'+r.missing_count+' '+t('खाते तपासा','Bank details need attention')+'</b>'+r.missing.map(m=>'<div>'+esc(m.code)+' · '+esc(m.name)+' — '+esc(m.reason)+(m.customer_id?' <button type="button" class="vp-link" data-fix="'+m.customer_id+'">'+t('बदला','Edit')+'</button>':'')+'</div>').join('')+(opt.kind==='FARMER'?button('debit',t('डेअरी खाते तपासा','Check dairy account')):'')+'</div>':'')+
    (r.warning_count?'<div class="vp-alert"><b>'+r.warning_count+' '+t('एकच खाते अनेक नोंदींमध्ये','Shared beneficiary accounts')+'</b><p>'+r.warnings.map(x=>esc(x.code)+' / '+esc(x.other_code)).join(' · ')+'</p><label class="vp-check"><input type="checkbox" data-p-ack '+(ack?'checked':'')+'> '+t('ही स्वतंत्र देयके मी तपासली','I checked these are separate obligations')+'</label></div>':'')+
    '<div class="vp-table"><table><thead><tr><th>'+t('रोल / नाव','Roll / name')+'</th><th>'+t('खाते / IFSC','Account / IFSC')+'</th><th>'+t('रक्कम','Amount')+'</th></tr></thead><tbody>'+r.rows.map(x=>'<tr><td>'+esc(x.code)+' · '+esc(x.name)+'</td><td>'+esc(x.account_masked)+'<small>'+esc(x.ifsc)+'</small></td><td>'+money(x.amount)+'</td></tr>').join('')+'</tbody></table></div>'+pagerHtml(r.count)+dateField()+
    '<p class="vp-note">'+t('बँक फाईल तयार केल्याने पैसे जात नाहीत.','Creating a file does not transfer money.')+'</p>'+button('create',t('पेमेंट फाईल तयार करा','Create payment batch'),true,!r.can_create));
   nav();wireDate();pager(r.count,loadReview);const a=host.querySelector('[data-p-ack]');if(a)a.onchange=()=>ack=a.checked;
   host.querySelectorAll('[data-fix]').forEach(b=>b.onclick=()=>opt.fixCustomer?.(Number(b.dataset.fix)));bind('debit',()=>opt.fixDairy?.());
   bind('create',async()=>{if(r.warning_count&&!ack)throw Error(t('समान खात्यांची खात्री करा','Review shared accounts first'));if(!confirm(t('या अंतिम देयकांची एक बँक फाईल तयार करायची?','Create one batch from these finalized obligations?')))return;const b=await action(root+'/create',{payment_date:day,digest:r.digest,acknowledge_shared_accounts:ack});page=0;filter='ALL';await loadBatch(b.id);});
  }
  async function loadHistory(){
   const r=await get(base+'/history?offset='+offset+'&limit=20');
   paint(tools()+'<h3>'+t('पेमेंट इतिहास','Payment history')+'</h3>'+list(r.batches)+'<div class="vp-pager">'+button('older','‹',false,!offset)+'<span>'+t('बॅच','Batches')+' '+(offset+1)+'–'+(offset+r.batches.length)+'</span>'+button('newer','›',false,!r.more)+'</div>');nav();bindList();bind('older',()=>{offset-=20;return loadHistory();});bind('newer',()=>{offset+=20;return loadHistory();});
  }
  async function fileDownload(path,filename,method='POST'){
   const r=await fetch(path,{method,headers:{Authorization:'Bearer '+opt.token()},cache:'no-store'});if(!r.ok){const d=await r.json().catch(()=>({}));throw Error(d.detail||r.statusText);}
   const blob=await r.blob();if(!valid())return;const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=filename;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  async function loadBatch(id){
   const url=base+'/batches/'+id,b=await get(url+'?page='+page+'&size=25&status='+filter);batch=b;if(!valid())return;
   const portal='<a class="vp-portal" href="'+esc(b.portal)+'" target="_blank" rel="noopener noreferrer">'+t('बँक पोर्टल उघडा','Open bank portal')+' ↗</a>';
   paint(tools()+'<div class="vp-heading"><h3>#'+b.id+' · '+esc(bankName(b.bank))+'</h3><span class="vp-tag">'+esc(status(b.status))+'</span></div>'+stats(b.count,b.total)+'<p>'+esc(b.payment_date)+' · '+t('बँक-पुष्टी रक्कम','Bank-confirmed amount')+' '+money(b.paid_amount)+'</p>'+
    (!b.submitted?'<div class="vp-card"><b>'+t('बँकेत पेमेंट करा','Pay through your bank')+'</b><ol><li>'+t('बँक फाईल डाउनलोड करा.','Download the bank file.')+'</li><li>'+t('बँक पोर्टलवर लॉगिन करून फाईल अपलोड व मंजूर करा.','Sign in on the bank portal, upload and authorize.')+'</li><li>'+t('इथे परत येऊन पाठवल्याची नोंद करा.','Return and mark it submitted.')+'</li></ol>'+button('download',t('फाईल डाउनलोड व बँक उघडा','Download file & open bank'),true)+portal+button('submitted',t('बँकेत पाठवले','Mark submitted'),false,!b.downloaded)+'</div>':
    '<div class="vp-card"><b>'+t('पेमेंट स्थिती','Payment status')+'</b><p>'+t('बँक फाईल पाठवणे म्हणजे पैसे जमा झाले असे नाही. बँक निकाल उपलब्ध असल्यास अपलोड करा.','Submission is not confirmation. Import the bank result when available.')+'</p>'+portal+'<label>'+t('बँक रिपोर्ट (ऐच्छिक)','Bank report (optional)')+'<input data-p-report type="file" accept=".xlsx,.xls,.csv,.txt"></label>'+button('reconcile',t('रिपोर्ट तपासा','Import bank result'),true)+(b.counts.SUBMITTED?button('attest',t('बँकेत सर्व उर्वरित तपासले','I verified remaining payments')):'')+'</div>')+
    '<div class="vp-actions"><label>'+t('स्थिती','Status')+'<select data-p-filter>'+['ALL','FAILED','PAID','SUBMITTED','GENERATED','OWNER_CONFIRMED'].map(x=>'<option '+(x===filter?'selected':'')+' value="'+x+'">'+esc(x==='ALL'?t('सर्व','All'):status(x))+'</option>').join('')+'</select></label>'+button('audit',t('UTR नोंद डाउनलोड','Download UTR audit'))+'</div>'+
    '<div class="vp-table"><table><thead><tr><th>'+t('रोल / नाव','Roll / name')+'</th><th>'+t('रक्कम','Amount')+'</th><th>'+t('स्थिती / UTR','Status / UTR')+'</th></tr></thead><tbody>'+b.rows.map(r=>'<tr class="'+(r.status==='FAILED'?'vp-failed':'')+'"><td>'+esc(r.code)+' · '+esc(r.name)+'<small>'+esc(r.reference)+'</small></td><td>'+money(r.amount)+'</td><td>'+esc(status(r.status))+'<small>'+esc(r.utr||r.reason||'')+'</small>'+(r.status==='FAILED'&&r.farmer_id?'<button type="button" class="vp-link" data-fix="'+r.farmer_id+'">'+t('खाते बदला','Edit account')+'</button>':r.status==='FAILED'&&r.worker_id&&opt.fixWorker?'<button type="button" class="vp-link" data-worker="'+r.worker_id+'">'+t('खाते बदला','Edit account')+'</button>':'')+'</td></tr>').join('')+'</tbody></table></div>'+pagerHtml(b.row_count)+
    (b.retry_count?'<div class="vp-card"><b>'+b.retry_count+' '+t('बँकेने अयशस्वी ठरवले','Bank-reported failures')+'</b>'+dateField()+button('retry',t('फक्त अयशस्वींची नवीन फाईल','Retry only failed payments'),true)+'</div>':''));
   nav();wireDate();pager(b.row_count,()=>loadBatch(id));
   host.querySelector('[data-p-filter]').onchange=e=>{if(busy)return;filter=e.target.value;page=0;void loadBatch(id).catch(error);};
   host.querySelectorAll('[data-fix]').forEach(x=>x.onclick=()=>opt.fixCustomer?.(Number(x.dataset.fix)));
   host.querySelectorAll('[data-worker]').forEach(x=>x.onclick=()=>opt.fixWorker?.(Number(x.dataset.worker)));
   bind('download',async()=>{if(b.downloaded&&!confirm(t('आधी डाउनलोड केली आहे. दुबार अपलोड करू नका.','Already downloaded. Do not upload this batch twice.')))return;
    const w=window.open('','_blank');if(w)try{w.opener=null;}catch{}try{await fileDownload(url+'/file',b.filename);if(w&&valid())w.location.href=b.portal;else w?.close();}catch(e){w?.close();throw e;}await loadBatch(id);});
   bind('submitted',async()=>{if(!confirm(t('बँकेत हीच फाईल अपलोड व मंजूर केली आहे?','Did you upload and authorize this exact batch at the bank?')))return;await action(url+'/submitted');await loadBatch(id);});
   bind('reconcile',async()=>{const f=host.querySelector('[data-p-report]').files[0];if(!f)throw Error(t('बँक रिपोर्ट निवडा','Select the bank report'));if(f.size>2097152)throw Error('Maximum report size: 2 MB');const fd=new FormData();fd.append('file',f);await action(url+'/reconcile',fd);await loadBatch(id);});
   bind('attest',async()=>{if(!confirm(t('बँकेत प्रत्येक उर्वरित व्यवहार यशस्वी असल्याची खात्री केली आहे? UTR शिवाय ही बँक पुष्टी समजली जाणार नाही.','Did you verify every remaining transfer succeeded? This is your confirmation, not bank evidence or a UTR.')))return;await action(url+'/attest',{confirm:true});await loadBatch(id);});
   bind('retry',async()=>{if(!confirm(t('फक्त बँकेने निश्चित अयशस्वी ठरवलेले व्यवहार पुन्हा पाठवायचे?','Retry only definitively unsuccessful bank-reported transactions?')))return;const next=await action(url+'/retry',{payment_date:day,confirm:true,acknowledge_shared_accounts:confirm(t('दुबार लाभार्थी खाते असल्यास स्वतंत्र देयकांची खात्री केली?','If any beneficiaries share an account, have you verified these are distinct obligations?'))});page=0;filter='ALL';await loadBatch(next.id);});
   bind('audit',()=>fileDownload(url+'/audit.csv','DairyAI_Payout_'+id+'_Audit.csv','GET'));
  }
  try{if(opt.historyOnly){await loadHistory();return true;}review=await get(root+'/review?page=0&size=25');if(!valid())return true;if(!review.managed)return false;await loadReview(review);return true;}
  catch(e){error(e);if(valid()){const p=host.querySelector('[data-p-error]');p.insertAdjacentHTML('afterend',button('debit',t('डेअरी खाते तपासा','Check dairy bank account'))+button('review',t('पुन्हा तपासा','Retry')));bind('debit',()=>opt.fixDairy?.());bind('review',opt.historyOnly?loadHistory:loadReview);}return true;}
 }
 async function mountAdmin(host,{api,base}){
  const p=await api(base);if(!host.isConnected)return;
  host.innerHTML='<div class="v501-payout"><p class="vp-note">प्रत्येक डेअरीसाठी बँकेच्या खात्यावर मंजूर झालेला अपलोड नमुना आणि MIS कॉलम तपासा. Axis / SBI / HDFC चे प्रारंभिक नमुने केवळ मॅपिंग उदाहरणे आहेत.</p><label>बँक<select data-bank>'+['ICICI','AXIS','SBI','HDFC'].map(b=>'<option '+(b===p.bank?'selected':'')+'>'+b+'</option>').join('')+'</select></label><label>फाईल मॅपिंग (JSON)<textarea data-template rows="11"></textarea></label><div class="vp-card"><b>फाईलचे स्तंभ (नमुना)</b><div data-preview class="vp-table"></div></div><p class="vp-note">format: ICICI / CSV / TXT / XLSX. columns: [header, field]. reference फील्ड प्रत्येक व्यवहारासाठी आवश्यक. report मध्ये प्रत्यक्ष बँक कॉलम आणि अंतिम स्थिती द्या.</p><label>बँक चाचणी संदर्भ / नोंद<input data-note maxlength="255" value="'+esc(p.validation_note)+'"></label><label class="vp-check"><input type="checkbox" data-verified> बँक अपलोड, reference व अंतिम रिपोर्ट मॅपिंग चाचणी केली आहे.</label><label class="vp-check"><input type="checkbox" data-enabled '+(p.enabled?'checked':'')+'> या डेअरीसाठी पेमेंट प्रक्रिया सक्रिय करा</label>'+button('save','जतन करा',true)+'<p data-result role="status"></p></div>';
  const $=s=>host.querySelector(s),bank=$('[data-bank]'),template=$('[data-template]');template.value=JSON.stringify(p.template,null,2);
  const preview=()=>{try{const x=JSON.parse(template.value),h=x.format==='ICICI'?['PYMT_PROD_TYPE_CODE','PYMT_MODE','DEBIT_ACC_NO','BNF_NAME','BENE_ACC_NO','BENE_IFSC','AMOUNT','DEBIT_NARR','CREDIT_NARR','MOBILE_NUM','EMAIL_ID','REMARK','PYMT_DATE','REF_NO','ADDL_INFO1','ADDL_INFO2','ADDL_INFO3','ADDL_INFO4','ADDL_INFO5']:x.columns.map(c=>c[0]);$('[data-preview]').innerHTML='<table><thead><tr>'+h.map(x=>'<th>'+esc(x)+'</th>').join('')+'</tr></thead></table>';}catch{$('[data-preview]').textContent='मॅपिंग तपासा';}};
  template.oninput=()=>{preview();$('[data-verified]').checked=false;};preview();
  bank.onchange=()=>{template.value=JSON.stringify(p.examples[bank.value],null,2);$('[data-verified]').checked=false;$('[data-enabled]').checked=false;$('[data-note]').value='';preview();};
  $('[data-p="save"]').onclick=async e=>{const b=e.currentTarget;b.disabled=true;try{const r=await api(base,'PUT',{bank:bank.value,template:JSON.parse(template.value),validation_note:$('[data-note]').value,verified:$('[data-verified]').checked,enabled:$('[data-enabled]').checked});$('[data-result]').textContent=r.enabled?'सक्रिय केले':'नमुना जतन केला (निष्क्रिय)';}catch(e){$('[data-result]').textContent=e.message;}finally{b.disabled=false;}};
 }
 return {mountOwner,mountAdmin};
})();
