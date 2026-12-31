/* Bank-file handoff. No bank credentials, no automatic bank login, no offline payment writes. */
'use strict';
window.DairyAIPayouts=(()=>{
 const base='/api/v2/payouts',esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const button=(id,label,primary=false,disabled=false)=>'<button type="button" class="btn vp-btn '+(primary?'primary':'outline')+'" data-p="'+id+'" '+(disabled?'disabled':'')+'>'+esc(label)+'</button>';
 const portalSteps={
  ICICI:['Transfers & Bill Pay → BizPay360','बिझपे 360 मधील Vendor / Salary Payments निवडा.'],
  AXIS:['Payments → New Payments → Bulk / Salary','पेमेंटमध्ये Bulk / Salary निवडा.'],
  SBI:['YONO Business → Bulk payments / CMP (as enabled)','योनो बिझनेसमधील Bulk payments / CMP निवडा.'],
  HDFC:['ENet / CBX → Bulk payments (as enabled)','ENet / CBX मधील Bulk payments निवडा.']
 };
 const normalized=v=>String(v??'').normalize('NFKC').toLowerCase().replace(/[०-९]/g,x=>'०१२३४५६७८९'.indexOf(x)).trim();
 const matches=(row,query)=>{const q=normalized(query);return !q||(/^\d+$/.test(q)?normalized(row.code)===q:normalized([row.code,row.name,row.farmer_name].join(' ')).includes(q));};
 const desktopColumns=()=>window.matchMedia?.('(min-width: 721px)').matches||false;
 const columnsButton=t=>'<button type="button" class="btn outline v504-columns" data-p-more aria-label="'+esc(t('सर्व स्तंभ','All columns'))+'" title="'+esc(t('सर्व स्तंभ','All columns'))+'" aria-pressed="false"><span aria-hidden="true">▥</span></button>';
 const columnWidth=(h,field)=>['name','beneficiary_name'].includes(field)||/BNF_NAME|BENEFICIARY.*NAME/i.test(h)?132:/ACC|IFSC|REF|DATE/i.test(h)?112:/MODE|TYPE|CODE/i.test(h)?Math.max(84,Math.min(192,String(h).length*7+12)):96;
 function setColumns(scroll,button,expanded){
  if(!scroll)return;scroll.classList.toggle('v504-expanded',!!expanded);
  if(button){button.setAttribute('aria-pressed',String(!!expanded));button.disabled=!scroll.querySelector('.v502-extra');}
  if(!expanded)scroll.scrollLeft=0;
 }
 const bankName=b=>({ICICI:'ICICI BizPay360',AXIS:'Axis NEO',SBI:'SBI YONO Business',HDFC:'HDFC ENet / CBX'}[b]||b);
 // One table for draft review, finalized review and tracked results. Extra
 // columns retain bank-file order; visual review columns never change the export.
 function table(rows,columns,opt){
  const {t,money}=opt;
  const amountIndex=columns.findIndex(c=>c[1]==='amount'||c[0]==='AMOUNT');
  const extras=columns.map((column,index)=>({column,index,width:columnWidth(column[0],column[1])})).filter(x=>x.index!==amountIndex&&x.column[1]!=='payment_mode'&&x.column[0]!=='PYMT_MODE');
  const reviewClass=c=>String(c[1]||'').startsWith('review_')?' v522-review-cell':'';
  const reviewWidth=extras.filter(x=>reviewClass(x.column)).reduce((a,x)=>a+x.width,0);
  const subtotal=rows.filter(r=>!r.excluded).reduce((sum,r)=>sum+Math.round(Number(r.amount||0)*100),0)/100;
  return '<div class="v502-payment-scroll'+((opt.expanded??desktopColumns())?' v504-expanded':'')+(opt.draft?' v522-draft-review':'')+'" tabindex="0" aria-label="'+esc(t('पेमेंट रजिस्टर · अधिक स्तंभांसाठी बाजूला सरकवा','Payment register · scroll horizontally for bank columns'))+'"><table class="v502-payment-grid" style="--v502-extra-count:'+extras.length+';--v504-extra-width:'+extras.reduce((n,x)=>n+x.width,0)+'px;--v522-review-width:'+reviewWidth+'px"><colgroup><col class="v502-roll"><col class="v502-name"><col class="v502-amount">'+extras.map(x=>'<col class="v502-extra'+reviewClass(x.column)+'" style="width:'+x.width+'px">').join('')+'</colgroup><thead><tr><th>'+t('रोल','Roll')+'</th><th>'+t(opt.kind==='SALARY'?'कर्मचारी':'शेतकरी',opt.kind==='SALARY'?'Employee':'Farmer')+'</th><th>'+t('देय ₹','Payable ₹')+(amountIndex>=0?'<small>'+esc(columns[amountIndex][0])+'</small>':'')+'</th>'+extras.map(({column})=>'<th class="v504-extra-cell'+reviewClass(column)+'">'+esc(column[0]??column)+'</th>').join('')+'</tr></thead><tbody>'+rows.map((r,i)=>{
   const warning=opt.warning?.(r),name=r.farmer_name||r.name,clickable=opt.detail&&(r.customer_id||r.farmer_id||r.line_id);
   return '<tr class="'+(warning?.warning?'v502-payment-warning ':'')+(['FAILED','OWNER_FAILED'].includes(r.status)?'vp-failed':'')+'"><td>'+esc(r.code)+'</td><td>'+(clickable?'<button type="button" class="v502-payee" data-detail="'+i+'">'+esc(name)+'</button>':'<b>'+esc(name)+'</b>')+(warning?.warning?'<small class="v502-warning-text">⚠ '+esc(t('फरक','Difference'))+' '+money(Math.abs(warning.delta))+'</small>':'')+(opt.selectable&&['SUBMITTED','OWNER_FAILED','OWNER_CONFIRMED'].includes(r.status)&&r.id?'<label class="vp-row-choice" hidden><input type="checkbox" data-owner-row="'+esc(r.id)+'"> '+t('निवडा','Select')+'</label>':'')+(r.status?'<small class="vp-row-status" data-state="'+esc(r.status)+'">'+esc(opt.status?.(r.status)||r.status)+(r.utr?' · '+esc(r.utr):'')+(r.reason?' · '+esc(r.reason):'')+'</small>':'')+(r.excluded?'<small>'+esc(t('बँक फाईलमध्ये नाही','Not in bank file'))+'</small>':'')+(r.status==='FAILED'&&(r.farmer_id||r.worker_id)?'<button type="button" class="vp-link" data-'+(r.farmer_id?'fix="'+r.farmer_id:'worker="'+r.worker_id)+'">'+t('खाते बदला','Edit account')+'</button>':'')+'</td><td class="v502-payable">'+money(r.amount)+'</td>'+extras.map(({index,column})=>'<td class="v504-extra-cell'+reviewClass(column)+'" data-bank-index="'+index+'">'+esc(r.file_cells?.[index]||'—')+'</td>').join('')+'</tr>';
  }).join('')+(rows.length?'':'<tr><td colspan="3">'+t('नोंदी नाहीत','No records')+'</td></tr>')+'</tbody><tfoot><tr><td></td><td>'+t('या पानाचे एकूण','Page total')+'</td><td>'+money(subtotal)+'</td>'+extras.map(({column})=>'<td class="v504-extra-cell'+reviewClass(column)+'"></td>').join('')+'</tr></tfoot></table></div>';
 }
 function wireTable(host,rows,opt){
  const scroll=host.querySelector('.v502-payment-scroll'),more=host.querySelector('[data-p-more]');
  if(scroll&&more){setColumns(scroll,more,opt.expanded??desktopColumns());more.onclick=()=>{const expanded=!scroll.classList.contains('v504-expanded');setColumns(scroll,more,expanded);opt.onColumns?.(expanded);};}
  const buttons=[...host.querySelectorAll('[data-detail]')];
  buttons.forEach((b,i)=>{b.onclick=()=>opt.detail?.(rows[Number(b.dataset.detail)]);b.onkeydown=e=>{if(!['ArrowDown','ArrowUp'].includes(e.key))return;e.preventDefault();buttons[Math.max(0,Math.min(buttons.length-1,i+(e.key==='ArrowDown'?1:-1)))]?.focus({preventScroll:false});};});
  if(opt.draft&&scroll){
   const grid=scroll.querySelector('tbody');
   grid.querySelectorAll('td').forEach(td=>td.tabIndex=-1);
   buttons.forEach(b=>b.onkeydown=null);
   grid.onkeydown=e=>{
    const cell=e.target.closest('td');if(!cell||e.target.matches('input,select,textarea'))return;
    const tr=cell.parentElement,visible=row=>[...row?.cells||[]].filter(td=>getComputedStyle(td).display!=='none');
    const list=visible(tr),i=list.indexOf(cell);
    if(e.key==='Enter'&&e.target===cell){const b=tr.querySelector('[data-detail]');if(b){e.preventDefault();b.click();}return;}
    const other=e.key==='ArrowUp'?tr.previousElementSibling:e.key==='ArrowDown'?tr.nextElementSibling:null;
    const target=e.key==='ArrowLeft'?list[i-1]:e.key==='ArrowRight'?list[i+1]:other?visible(other)[i]:null;
    if(target){e.preventDefault();target.focus({preventScroll:true});target.scrollIntoView?.({block:'nearest',inline:'nearest'});}
   };
  }
 }
 function prioritize(rows,warning){
  const flags=new Map(rows.map(r=>[r,!!warning?.(r)?.warning]));
  return [...rows].sort((a,b)=>Number(flags.get(b))-Number(flags.get(a))||String(a.code).localeCompare(String(b.code),undefined,{numeric:true})||String(a.name).localeCompare(String(b.name)));
 }
 async function mountOwner(host,opt){
  const {api,t,money}=opt, root=base+'/'+opt.kind+'/'+opt.id,valid=()=>host.isConnected&&opt.valid();
  let page=0,query='',filter='ALL',offset=0,busy=false,day=opt.date(),ack=false,review=null,batch=null,shareFile=null,manualMode=false,notice='',expanded=desktopColumns();
  const tableOpt={...opt,get expanded(){return expanded;},onColumns:value=>{expanded=value;}};
  const shareable=file=>{try{return !!(file&&navigator.share&&navigator.canShare?.({files:[file]}));}catch{return false;}};
  const clearShare=()=>{shareFile=null;};
  const portalLink=(url,label)=>url?'<a class="vp-portal" href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+' ↗</a>':'';
  const openPortal=(w,url)=>{if(w&&valid())w.location.href=url;else w?.close();};
  const markNotice=msg=>{notice=msg;const n=host.querySelector('[data-p-notice]');if(n){n.textContent=msg;n.hidden=!msg;}};
  const pendingClass=['SUBMITTED','OWNER_FAILED','OWNER_CONFIRMED'];
  const status=s=>({AWAITING_BANK_UPLOAD:t('बँकेत अपलोड बाकी','Awaiting bank upload'),AWAITING_RESULT:t('बँक निकाल बाकी','Awaiting bank result'),NEEDS_ATTENTION:t('व्यवहार तपासा','Review exceptions'),PAID:t('यशस्वी · बँक रिपोर्ट','Paid · bank report'),OWNER_CONFIRMED:t('यशस्वी · मालकाची नोंद','Paid · owner reported'),OWNER_FAILED:t('अयशस्वी · मालकाची नोंद','Failed · owner reported'),FAILED:t('अयशस्वी · बँक रिपोर्ट','Failed · bank report'),SUBMITTED:t('बँक निकाल बाकी','Submitted · result pending'),GENERATED:t('फाईल तयार','File ready')}[s]||s);
  const get=url=>api(url,'GET',null,{fresh:true,persist:false});
  const action=(url,body={})=>api(url,'POST',body,{fresh:true,persist:false});
  const paint=html=>{if(valid())host.innerHTML='<div class="v501-payout">'+html+'<p data-p-error role="alert" hidden></p></div>';};
  const bind=(id,fn)=>{const b=host.querySelector('[data-p="'+id+'"]');if(b)b.onclick=async()=>{if(busy||!valid())return;busy=true;b.disabled=true;try{await fn();}catch(e){error(e);}finally{busy=false;if(b.isConnected)b.disabled=false;}};};
  const error=e=>{if(!valid())return;let p=host.querySelector('[data-p-error]');if(!p){paint('');p=host.querySelector('[data-p-error]');}p.hidden=false;p.className='vp-alert';p.textContent=e.message||String(e);};
  const tools=()=>'<div class="vp-actions">'+(opt.historyOnly?'':button('review',t('या टर्मचे पेमेंट','This period')))+button('history',t('पेमेंट इतिहास','Payment history'))+'</div>';
  const stats=(count,total)=>'<div class="v502-total"><span>'+t('एकूण देय','Total payable')+'</span><b>'+money(total)+'</b></div>';
  const dateField=()=>'<label>'+t('पेमेंट दिनांक','Payment date')+'<input data-p-date type="date" value="'+esc(day)+'" min="'+esc(opt.date())+'"></label>';
  const wireDate=()=>{const i=host.querySelector('[data-p-date]');if(i)i.onchange=()=>{day=i.value;if(review?.columns&&!batch){const cells=review.columns.map((c,j)=>c[1]==='payment_date'?j:-1).filter(j=>j>=0);cells.forEach(j=>host.querySelectorAll('[data-bank-index="'+j+'"]').forEach(td=>td.textContent=formatDate(day,review.date_format)));}};};
 const formatDate=(day,format='DD-MM-YYYY')=>{const [y,m,d]=String(day||'').split('-');if(!d)return '—';return format==='YYYY-MM-DD'?day:format==='DDMMYYYY'?d+m+y:format==='DD/MM/YYYY'?d+'/'+m+'/'+y:d+'-'+m+'-'+y;};
  const pager=(count,onPage)=>{bind('prev',()=>{page--;return onPage();});bind('next',()=>{page++;return onPage();});};
  const searchBox=()=>'<div class="v502-search"><input type="search" inputmode="numeric" autocomplete="off" enterkeyhint="search" aria-label="'+esc(t('रोल नंबर','Roll number'))+'" data-p-search placeholder="'+t('रोल नं.','Roll no.')+'" value="'+esc(query)+'" maxlength="120">'+columnsButton(t)+'</div>';
  let searchTimer;
  const bindSearch=fn=>{const search=host.querySelector('[data-p-search]');if(!search)return;
   const submit=async()=>{if(busy||!valid()||!search.isConnected)return;const value=search.value.trim();if(value===query)return;query=value;page=0;busy=true;try{await fn();}catch(e){error(e);}finally{busy=false;if(valid()){const next=host.querySelector('[data-p-search]');if(next&&document.activeElement===document.body){if(search.value.trim()!==query){next.value=search.value;next.dispatchEvent(new Event('input',{bubbles:true}));}next.focus({preventScroll:true});next.setSelectionRange?.(next.value.length,next.value.length);}}}};
   search.oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(submit,300);};
   search.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(searchTimer);void submit();}};
  };
  const pagerHtml=count=>'<div class="vp-pager">'+button('prev','‹',false,page===0)+'<span>'+Math.min(page*25+1,count)+'–'+Math.min((page+1)*25,count)+' / '+count+'</span>'+button('next','›',false,(page+1)*25>=count)+'</div>';
  const nav=()=>{bind('review',()=>{page=0;query='';manualMode=false;notice='';clearShare();return loadReview();});bind('history',()=>{offset=0;manualMode=false;notice='';clearShare();return loadHistory();});};
  const list=rows=>rows.length?rows.map(b=>'<button type="button" class="vp-history-row" data-batch="'+b.id+'"><span><b>#'+b.id+' · '+esc(bankName(b.bank))+'</b><small>'+esc(b.payment_date)+' · '+(b.source_kind==='SALARY'?t('पगार','Salary'):t('दूध बिल','Milk bills'))+' · '+esc(status(b.status))+'</small></span><b>'+money(b.total)+' ›</b></button>').join(''):'<p>'+t('पेमेंट इतिहास नाही','No payment history')+'</p>';
  const bindList=()=>host.querySelectorAll('[data-batch]').forEach(b=>b.onclick=async()=>{if(busy)return;busy=true;try{page=0;query='';filter='ALL';manualMode=false;notice='';clearShare();await loadBatch(Number(b.dataset.batch));}catch(e){error(e);}finally{busy=false;}});
  async function loadReview(initial=null){
   review=initial||await get(root+'/review?page='+page+'&size=25&q='+encodeURIComponent(query));if(!valid())return;
   if(review.batches?.length===1){page=0;query='';filter='ALL';await loadBatch(review.batches[0].id);return;}
   if(review.batches?.length){paint(tools()+'<h3>'+t('या टर्मचे पेमेंट','Payments for this period')+'</h3>'+list(review.batches));nav();bindList();return;}
   if(!review.managed){paint(tools()+'<p>'+t('या टर्मसाठी जुनी बँक प्रक्रिया उपलब्ध आहे.','This period uses the previous bank workflow.')+'</p>');nav();return;}
   if(!review.enabled){paint(tools()+'<p class="vp-alert">'+esc(bankName(review.bank))+' · '+t('बँक सेटअप प्रशासकाकडून मंजूर होणे बाकी.','Bank setup awaits administrator verification.')+'</p><div data-p-unavailable></div>');nav();opt.unavailable?.(host.querySelector('[data-p-unavailable]'));return;}
   const r=review;batch=null;
   for(const row of r.rows)(r.columns||[]).forEach((c,j)=>{if(c[1]==='payment_date'&&row.file_cells)row.file_cells[j]=formatDate(day,r.date_format);});
   paint(tools()+'<h3>'+esc(bankName(r.bank))+' · '+t('पेमेंट तपासा','Review payment')+'</h3>'+stats(r.count,r.total)+
    (Number(r.cash_total)>0?'<p>'+t('रोख देय वेगळे','Cash excluded')+' · '+money(r.cash_total)+'</p>':'')+
    (Number(r.subscription_due)>0?'<p>'+t('सदस्यत्व भरणा समाविष्ट','Subscription included')+' · '+money(r.subscription_due)+'</p>':'')+
    (r.missing_count?'<div class="vp-alert"><b>'+r.missing_count+' '+t('खाते तपासा','Bank details need attention')+'</b>'+r.missing.map(m=>'<div>'+esc(m.code)+' · '+esc(m.name)+' — '+esc(m.reason)+(m.customer_id?' <button type="button" class="vp-link" data-fix="'+m.customer_id+'">'+t('बदला','Edit')+'</button>':'')+'</div>').join('')+(opt.kind==='FARMER'?button('debit',t('डेअरी खाते तपासा','Check dairy account')):'')+'</div>':'')+
    (r.warning_count?'<div class="vp-alert"><b>'+r.warning_count+' '+t('एकच खाते अनेक नोंदींमध्ये','Shared beneficiary accounts')+'</b><p>'+r.warnings.map(x=>esc(x.code)+' / '+esc(x.other_code)).join(' · ')+'</p><label class="vp-check"><input type="checkbox" data-p-ack '+(ack?'checked':'')+'> '+t('ही स्वतंत्र देयके मी तपासली','I checked these are separate obligations')+'</label></div>':'')+
    searchBox()+
    table(prioritize(r.rows,opt.warning),r.columns||[],tableOpt)+pagerHtml(r.matched_count??r.count)+dateField()+
    '<p class="vp-note">'+t('बँक फाईल तयार केल्याने पैसे जात नाहीत.','Creating a file does not transfer money.')+'</p>'+button('create',t('फाईल डाउनलोड व बँक उघडा','Download file & open bank'),true,!r.can_create));
   nav();wireDate();pager(r.matched_count??r.count,loadReview);wireTable(host,prioritize(r.rows,opt.warning),tableOpt);bindSearch(loadReview);const a=host.querySelector('[data-p-ack]');if(a)a.onchange=()=>ack=a.checked;
   host.querySelectorAll('[data-fix]').forEach(b=>b.onclick=()=>opt.fixCustomer?.(Number(b.dataset.fix)));bind('debit',()=>opt.fixDairy?.());
   bind('create',async()=>{if(r.warning_count&&!ack)throw Error(t('समान खात्यांची खात्री करा','Review shared accounts first'));if(!confirm(t('या अंतिम देयकांची एक बँक फाईल तयार करायची?','Create one batch from these finalized obligations?')))return;const w=window.open('','_blank');if(w)try{w.opener=null;}catch{}let b;try{b=await action(root+'/create',{payment_date:day,digest:r.digest,acknowledge_shared_accounts:ack});if(b.downloaded||b.submitted){w?.close();}else{await bankDownload(b,base+'/batches/'+b.id+'/file');openPortal(w,b.portal);}page=0;query='';filter='ALL';await loadBatch(b.id);}catch(e){w?.close();if(b&&valid())await loadBatch(b.id);throw e;}});
  }
  async function loadHistory(){
   const r=await get(base+'/history?offset='+offset+'&limit=20');
   paint(tools()+'<h3>'+t('पेमेंट इतिहास','Payment history')+'</h3>'+list(r.batches)+'<div class="vp-pager">'+button('older','‹',false,!offset)+'<span>'+t('बॅच','Batches')+' '+(offset+1)+'–'+(offset+r.batches.length)+'</span>'+button('newer','›',false,!r.more)+'</div>');nav();bindList();bind('older',()=>{offset-=20;return loadHistory();});bind('newer',()=>{offset+=20;return loadHistory();});
  }
  async function fileDownload(path,filename,method='POST'){
   const r=await fetch(path,{method,headers:{Authorization:'Bearer '+opt.token()},cache:'no-store'});if(!r.ok){const d=await r.json().catch(()=>({}));throw Error(d.detail||r.statusText);}
   const blob=await r.blob();if(!valid())return;const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=filename;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
   return blob;
  }
  async function bankDownload(b,path){
   clearShare();const blob=await fileDownload(path,b.filename);
   if(blob&&valid()&&typeof File!=='undefined'){
    const f=new File([blob],b.filename,{type:blob.type||'application/octet-stream'});
    if(shareable(f))shareFile={id:b.id,file:f};
   }
  }
  const statusCards=b=>{
   const groups=[['PAID','paid',t('यशस्वी','Paid')],['FAILED','failed',t('अयशस्वी','Failed')],['SUBMITTED','pending',t('निकाल बाकी','Pending')],['GENERATED','pending',t('अपलोड बाकी','Not uploaded')],['OWNER_CONFIRMED','manual',t('मालक: यशस्वी','Owner: paid')],['OWNER_FAILED','manual',t('मालक: अयशस्वी','Owner: failed')]];
   return '<div class="vp-status-grid" aria-label="'+esc(t('पेमेंट स्थिती','Payment status'))+'">'+groups.filter(([k])=>k==='PAID'||k==='FAILED'||k==='SUBMITTED'||(b.counts?.[k]||0)>0).map(([k,cls,label])=>'<button type="button" class="vp-status-card '+cls+'" data-status-filter="'+k+'" aria-pressed="'+String(filter===k)+'"><span>'+esc(label)+'</span><strong>'+Number(b.counts?.[k]||0)+'</strong></button>').join('')+'</div>';
  };
  const reportPicker=()=>'<input hidden data-p-report type="file" accept=".xlsx,.xls,.csv,.txt"><div class="vp-actions">'+button('reconcile',t('बँक निकाल फाईल निवडा','Choose & import bank result'),true)+button('refresh',t('नोंदी पुन्हा पहा','Refresh saved status'))+'</div>';
  const manualTools=b=>b.submitted&&pendingClass.some(k=>b.counts?.[k])?'<div class="vp-card">'+button('manual-toggle',manualMode?t('निकाल नोंद बंद करा','Close manual review'):t('बँकेत पाहिलेला निकाल नोंदवा','Record results seen at bank'))+'<div data-manual-tools '+(manualMode?'':'hidden')+'><p class="vp-note">'+t('शेतकरी निवडा. तुम्ही बँकेत पाहिलेली स्थिती नोंदवा. बँक रिपोर्टशिवाय अयशस्वी पेमेंट पुन्हा पाठवता येणार नाही.','Select rows on this page. Record what you saw at the bank. Owner-reported failure cannot be retried without a bank report.')+'</p><div class="vp-actions">'+button('manual-paid',t('यशस्वी','Paid'))+button('manual-failed',t('अयशस्वी','Failed'))+button('manual-pending',t('निकाल बाकी','Pending'))+'</div></div>'+(b.counts.SUBMITTED?button('attest',t('बाकी सर्व यशस्वी तपासले','Verified all remaining pending payments')):'')+'</div>':'';
  async function importReport(id,input){
   const f=input.files?.[0];if(!f||busy||!valid())return;
   busy=true;const trigger=host.querySelector('[data-p=reconcile]');if(trigger)trigger.disabled=true;
   try{if(f.size>2097152)throw Error(t('जास्तीत जास्त 2 MB रिपोर्ट','Maximum report size: 2 MB'));
    const fd=new FormData();fd.append('file',f);const out=await action(base+'/batches/'+id+'/reconcile',fd);
    clearShare();manualMode=false;page=0;query='';filter=out.counts?.FAILED?'FAILED':'ALL';
    notice=t('बँक रिपोर्ट तपासला: ','Bank report matched: ')+Number(out.matched||0)+' · '+t('बदल ','Updated ')+Number(out.updated||0)+' · '+t('रिपोर्टमध्ये निकाल बाकी ','Pending in report ')+Number(out.pending||0);
    await loadBatch(id);
   }catch(e){error(e);}finally{input.value='';busy=false;if(trigger?.isConnected)trigger.disabled=false;}
  }
  async function loadBatch(id){
   const url=base+'/batches/'+id,b=await get(url+'?page='+page+'&size=25&status='+filter+'&q='+encodeURIComponent(query));batch=b;if(!valid())return;
   if(b.submitted||shareFile?.id!==b.id)clearShare();
   const sameSource=b.source_kind===opt.kind&&Number(b.source_id)===Number(opt.id),batchOpt={...tableOpt,expanded,kind:b.source_kind||opt.kind,status,selectable:b.submitted,detail:sameSource?opt.detail:undefined,warning:sameSource?opt.warning:undefined};
   const portal=portalLink(b.portal,t('बँक उघडा','Open bank portal'))+portalLink(b.alternate_portal,t('CBX उघडा','Open CBX instead'));
   const bankSteps=portalSteps[b.bank]||[];
   const handoff='<div class="vp-card"><b>'+t('बँकेत पेमेंट करा','Pay through your bank')+'</b><p class="vp-file-name">'+esc(b.filename)+'</p>'+
    '<ol><li>'+t('फाईल डाउनलोड करा आणि बँक उघडा.','Download the file and open the bank.')+'</li><li>'+esc(t(bankSteps[1],bankSteps[0]))+' · '+t('ही फाईल निवडा व अपलोड करा.','Select this file and upload it.')+'</li><li>'+t('बँकेत मंजुरी द्या; परत येऊन निकाल नोंदवा.','Authorize at the bank; return here to record the result.')+'</li></ol>'+
    (b.downloaded?'<p class="vp-note">'+t('फाईल आधी डाउनलोड केली आहे. पुन्हा अपलोड करू नका.','File already downloaded. Never upload the same batch twice.')+'</p>':'')+
    '<div class="vp-actions">'+button('download',b.downloaded?t('तीच फाईल पुन्हा डाउनलोड','Download same file again'):t('फाईल डाउनलोड व बँक उघडा','Download file & open bank'),true)+portal+'</div>'+
    (shareFile?.id===b.id&&shareable(shareFile.file)?'<details><summary>'+t('फोनवर फाईल शेअर','Share on this phone (optional)')+'</summary><p class="vp-alert">'+t('फक्त अधिकृत बँक ॲप निवडा. ते फाईल स्वीकारत नसेल तर बँक पोर्टल वापरा.','Select only your official bank app. If it does not accept files, use the bank portal. The file contains bank data.')+'</p>'+button('share',t('बँक ॲपला फाईल शेअर','Share file to bank app'))+'</details>':'')+
    button('submitted',t('बँकेत अपलोड व मंजुरी दिली','Uploaded & authorized at bank'),false,!b.downloaded)+'</div>';
   paint(tools()+'<div class="vp-heading"><h3>#'+b.id+' · '+esc(bankName(b.bank))+'</h3><span class="vp-tag">'+esc(status(b.status))+'</span></div>'+stats(b.count,b.total)+'<p>'+esc(b.payment_date)+' · '+t('बँक रिपोर्टनुसार जमा','Bank-reported paid')+' '+money(b.paid_amount)+(Number(b.owner_confirmed_amount)>0?' · '+t('मालकाची नोंद','Owner reported')+' '+money(b.owner_confirmed_amount):'')+'</p>'+
    statusCards(b)+(!b.submitted?handoff:'<div class="vp-card"><b>'+t('बँक निकाल','Bank result')+'</b>'+portal+'<p>'+t('बँकेतून निकाल डाउनलोड करा. निवडल्यावर अॅप आपोआप तपासेल.','Download your result at the bank. Selecting the file imports and matches it automatically.')+'</p></div>')+
    (b.downloaded?'<div class="vp-card">'+reportPicker()+'<p class="vp-note">'+t('बँक निकाल किंवा मालकाची नोंद मिळेपर्यंत पेमेंट प्रलंबित आहे.','No live bank connection. Status reflects imported reports or explicit owner checks.')+'</p></div>':'')+
    '<p data-p-notice class="vp-note" role="status" '+(notice?'':'hidden')+'>'+esc(notice)+'</p>'+
    manualTools(b)+
    '<div class="vp-actions"><label>'+t('स्थिती','Status')+'<select data-p-filter>'+['ALL','FAILED','PAID','SUBMITTED','GENERATED','OWNER_CONFIRMED','OWNER_FAILED'].map(x=>'<option '+(x===filter?'selected':'')+' value="'+x+'">'+esc(x==='ALL'?t('सर्व','All'):status(x))+'</option>').join('')+'</select></label>'+button('audit',t('UTR नोंद डाउनलोड','Download UTR audit'))+'</div>'+
    searchBox()+table(b.rows,b.columns||[],batchOpt)+pagerHtml(b.row_count)+
    (b.retry_count?'<div class="vp-card"><b>'+b.retry_count+' '+t('बँक रिपोर्टनुसार निश्चित अयशस्वी','Definitive bank-reported failures')+'</b>'+dateField()+button('retry',t('फक्त अयशस्वींची नवीन फाईल','Retry only failed payments'),true)+'</div>':''));
   nav();wireDate();pager(b.row_count,()=>loadBatch(id));wireTable(host,b.rows,batchOpt);bindSearch(()=>loadBatch(id));
   const selectFilter=async value=>{if(busy||!valid())return;busy=true;try{filter=value;page=0;await loadBatch(id);}catch(e){error(e);}finally{busy=false;}};
   host.querySelector('[data-p-filter]').onchange=e=>void selectFilter(e.target.value);
   host.querySelectorAll('[data-status-filter]').forEach(x=>x.onclick=()=>void selectFilter(x.dataset.statusFilter));
   const syncManual=()=>{const area=host.querySelector('[data-manual-tools]');if(area)area.hidden=!manualMode;host.querySelectorAll('.vp-row-choice').forEach(x=>x.hidden=!manualMode);const toggle=host.querySelector('[data-p=manual-toggle]');if(toggle)toggle.textContent=manualMode?t('निकाल नोंद बंद करा','Close manual review'):t('बँकेत पाहिलेला निकाल नोंदवा','Record results seen at bank');};
   syncManual();bind('manual-toggle',()=>{manualMode=!manualMode;if(!manualMode)host.querySelectorAll('[data-owner-row]').forEach(x=>x.checked=false);syncManual();});
   for(const [key,outcome] of [['manual-paid','SUCCESS'],['manual-failed','FAILED'],['manual-pending','PENDING']])bind(key,async()=>{
    const rowIds=Array.from(host.querySelectorAll('[data-owner-row]:checked'),x=>Number(x.dataset.ownerRow));if(!rowIds.length)throw Error(t('किमान एक नोंद निवडा','Select at least one row'));
    if(!confirm(t('बँकेत पाहिलेली स्थिती या निवडलेल्या नोंदींसाठी जतन करायची?','Record the status you observed at the bank for the selected rows? This is not bank-confirmed evidence.')))return;
    await action(url+'/owner-outcome',{row_ids:rowIds,outcome,confirm:true});page=0;notice=t('मालकाची नोंद जतन केली','Owner result saved');await loadBatch(id);
   });
   host.querySelectorAll('[data-fix]').forEach(x=>x.onclick=()=>opt.fixCustomer?.(Number(x.dataset.fix)));
   host.querySelectorAll('[data-worker]').forEach(x=>x.onclick=()=>opt.fixWorker?.(Number(x.dataset.worker)));
   bind('download',async()=>{if(b.downloaded&&!confirm(t('आधी डाउनलोड केली आहे. दुबार अपलोड करू नका.','Already downloaded. Do not upload this batch twice.')))return;
    const w=window.open('','_blank');if(w)try{w.opener=null;}catch{}try{await bankDownload(b,url+'/file');openPortal(w,b.portal);}catch(e){w?.close();throw e;}await loadBatch(id);});
   bind('share',async()=>{if(!shareFile||shareFile.id!==b.id||!shareable(shareFile.file))return;try{await navigator.share({files:[shareFile.file],title:b.filename});markNotice(t('शेअर केले; पेमेंटची पुष्टी नाही.','File shared; payment is not confirmed.'));}catch(e){if(e.name!=='AbortError')throw e;}});
   bind('submitted',async()=>{if(!confirm(t('बँकेत हीच फाईल अपलोड व मंजूर केली आहे?','Did you upload and authorize this exact batch at the bank?')))return;await action(url+'/submitted');clearShare();await loadBatch(id);});
   const report=host.querySelector('[data-p-report]'),picker=host.querySelector('[data-p=reconcile]');
   if(report&&picker){picker.onclick=()=>{if(!busy&&valid())report.click();};report.onchange=()=>void importReport(id,report);}
   bind('refresh',()=>loadBatch(id));
   bind('attest',async()=>{if(!confirm(t('बँकेत प्रत्येक उर्वरित व्यवहार यशस्वी असल्याची खात्री केली आहे? UTR शिवाय ही बँक पुष्टी समजली जाणार नाही.','Did you verify every remaining pending transfer succeeded? Owner-reported failures will be excluded. This is not bank evidence or a UTR.')))return;await action(url+'/attest',{confirm:true});await loadBatch(id);});
   bind('retry',async()=>{if(!confirm(t('फक्त बँक रिपोर्टमध्ये निश्चित अयशस्वी ठरलेले व्यवहार पुन्हा पाठवायचे?','Retry only definitively unsuccessful bank-reported transactions?')))return;const next=await action(url+'/retry',{payment_date:day,confirm:true,acknowledge_shared_accounts:confirm(t('दुबार लाभार्थी खाते असल्यास स्वतंत्र देयकांची खात्री केली?','If any beneficiaries share an account, have you verified these are distinct obligations?'))});page=0;query='';filter='ALL';await loadBatch(next.id);});
   bind('audit',()=>fileDownload(url+'/audit.csv','DairyAI_Payout_'+id+'_Audit.csv','GET'));
  }
  try{if(opt.historyOnly){await loadHistory();return true;}review=await get(root+'/review?page=0&size=25');if(!valid())return true;if(!review.managed)return false;await loadReview(review);return true;}
  catch(e){error(e);if(valid()){const p=host.querySelector('[data-p-error]');p.insertAdjacentHTML('afterend',button('debit',t('डेअरी खाते तपासा','Check dairy bank account'))+button('review',t('पुन्हा तपासा','Retry')));bind('debit',()=>opt.fixDairy?.());bind('review',opt.historyOnly?loadHistory:loadReview);if(!opt.historyOnly&&opt.unavailable){const fallback=document.createElement('div');p.after(fallback);opt.unavailable(fallback);}}return true;}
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
 return {mountOwner,mountAdmin,table,wireTable,prioritize,matches,desktopColumns,columnsButton,setColumns};
})();
