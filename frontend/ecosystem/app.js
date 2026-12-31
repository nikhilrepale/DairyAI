/* Three role-specific preview apps sharing the real /api/v3 backend.
   Add ?demo=1 for fictional layouts without credentials. No fake success in live mode. */
(() => {
  'use strict';
  const role = document.body.dataset.view;
  // A shared WhatsApp URL mistakenly opened as farmer.html?invite=… must still
  // enter the invitation flow, rather than dropping into the OTP login screen.
  if(role==='farmer'){const invited=new URLSearchParams(location.search).get('invite');
    if(invited){location.replace('/farmer/activate?invite='+encodeURIComponent(invited));return}}
    const demo = new URLSearchParams(location.search).get('demo') === '1' || document.body.dataset.demo === '1';
    const uuid=()=>{if(globalThis.crypto&&typeof crypto.randomUUID==='function')return crypto.randomUUID();const bytes=new Uint8Array(16);if(globalThis.crypto&&typeof crypto.getRandomValues==='function')crypto.getRandomValues(bytes);else for(let i=0;i<bytes.length;i++)bytes[i]=Math.floor(Math.random()*256);return Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('')};
  const farmerIcon=name=>`<svg class="dairy-icon" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#${name}"/></svg>`;
  const sessionGet=key=>{try{return sessionStorage.getItem(key)}catch{return null}};
  const sessionSet=(key,value)=>{try{sessionStorage.setItem(key,value)}catch{}};
  const sessionRemove=key=>{try{sessionStorage.removeItem(key)}catch{}};
  let v541BillingCycle='TEN_DAY';
  const state = { session: null, token: demo ? null : sessionGet('dairyai-farmer-token'), shift:'morning',
    farmerId:null, rows:[], todayRows:null, finalizedBills:[], previousFinalizedBill:null, loadedRange:null, pending:[], pendingCursor:null, daySummary:null, farmers:[], notifications:[], broadcasts:[], start:billTerm().start,end:billTerm().end,profile:null,finance:null,error:'',message:'',offlineDataUsed:false,farmerTab:new URLSearchParams(location.search).get('inbox')==='1'?'messages':'home',pendingNoticeId:/^\d+$/.test(new URLSearchParams(location.search).get('notice')||'')?new URLSearchParams(location.search).get('notice'):null,farmerInboxLoaded:false, messageSection:'milk', chooseMessageSection:true, inboxOpen:false, seenIds:new Set(), pushConfigured:false };
  const directAdmin=sessionGet('dairyai-direct-admin')==='1'&&!!state.token;
  if(directAdmin){const b=document.createElement('button');b.textContent='Admin ↗';b.type='button';b.style.cssText='position:fixed;right:8px;bottom:90px;z-index:9000;border:1px solid #bdd2c4;border-radius:4px;background:#eef6f0;color:#174b37;padding:8px;font-size:12px';b.onclick=()=>{sessionRemove('dairyai-farmer-token');window.close();location.replace('/platform-admin/');};document.body.append(b);}
  // A granted browser permission is enough to register automatically on every
  // new app session. Deduplicate concurrent attempts and refresh periodically.
  let pushRegistrationPromise=null, pushLastRegisteredAt=0, pushMessageUnsubscribe=null;
  let inboxPollBusy=false, inboxPrimed=false, latestBroadcast=0, latestNotification=0;
  const inboxRecent = items => (items||[]).filter(x=>{const d=Date.parse(x.created_at||'');return Number.isFinite(d)&&d>=Date.now()-10*86400000}).sort((a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at));
  const broadcastMarkup=items=>''; // All messages render in the same latest-first inbox.
  const marathiNotice=v=>String(v).replace(/\b(morning|evening|cow|buffalo|BAG|KG|FAT|SNF)\b/g,k=>({morning:'सकाळ',evening:'संध्याकाळ',cow:'गाय',buffalo:'म्हैस',BAG:'पोते',KG:'किलो',FAT:'फॅट',SNF:'एस.एन.एफ.'})[k]);
  const noticeType=n=>n.kind==='OWNER_MESSAGE'?'normal':/VOID|CANCEL/i.test(n.kind||'')||/पूर्णपणे रद्द झाली/.test(n.message||'')?'cancelled':/CORRECT|EDIT|REASSIGN/i.test(n.kind||'')?'corrected':'normal';
  const validMetric=v=>v!==null&&v!==undefined&&v!==''&&Number.isFinite(Number(v));
  const metricValue=(v,places=3)=>!validMetric(v)?'—':Number(v).toLocaleString('en-IN',{minimumFractionDigits:places===2?2:1,maximumFractionDigits:places,useGrouping:false});
  function displayDate(value){
    const raw=String(value??''),match=raw.match(/^(\d{4})-(\d{2})-(\d{2})(?:$|T)/);
    return match?match.slice(1).reverse().join('-'):raw||'—';
  }
  const months=['जानेवारी','फेब्रुवारी','मार्च','एप्रिल','मे','जून','जुलै','ऑगस्ट','सप्टेंबर','ऑक्टोबर','नोव्हेंबर','डिसेंबर'];
  const periodLabel=(a,b)=>a.slice(0,7)===b.slice(0,7)?a.slice(-2)+'–'+b.slice(-2)+' '+months[Number(b.slice(5,7))-1]+' '+b.slice(0,4):displayDate(a)+' — '+displayDate(b);
  const correctionImpact=c=>validMetric(c?.before?.amount)&&validMetric(c?.after?.amount)?Math.round((Number(c.after.amount)-Number(c.before.amount))*100)/100:null;
  const signedMoney=v=>(v<0?'−':v>0?'+':'')+currency(Math.abs(v));
  const isCorrection=n=>!!n.correction||noticeType(n)==='corrected';
  const routineMilk=n=>!isCorrection(n)&&(/^(MILK_COLLECTED|QUALITY_CONFIRMED|EARNINGS_SENT_V\d+)$/.test(n.kind||''));
  const messageDay=n=>{const d=new Date(n.created_at);return Number.isFinite(d.getTime())?d.toLocaleDateString('en-GB').replace(/\//g,'-'):'—'};
  const messageTime=n=>{const d=new Date(n.created_at);return Number.isFinite(d.getTime())?d.toLocaleTimeString('mr-IN',{hour:'2-digit',minute:'2-digit'}):''};
  function noticeCard(n){
    const seen=state.seenIds.has(String(n.uid)),correction=isCorrection(n), type=correction?'corrected':noticeType(n);
    let title=n.title||'संदेश',preview=marathiNotice(n.message||'नोंद पहा').replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g,'$3-$2-$1'),amount='',amountClass='';
    const impact=correctionImpact(n.correction);
    let dateText=messageDay(n);
    const entryDate=String(n.message||'').match(/\b\d{4}-\d{2}-\d{2}\b/);
    if(entryDate&&noticeCategory(n)!=='general')dateText=displayDate(entryDate[0]);
    if(n.kind==='OWNER_MESSAGE'){title='डेअरीचा संदेश';preview=n.message||''}
    if(n.kind==='ADVANCE_DISBURSED'){title='अॅडव्हान्स नोंद झाली';const m=String(n.message||'').match(/₹([\d,.]+)/);if(m)amount='₹'+m[1];}
    if(correction){title=n.collection_id?'दूध नोंद दुरुस्ती':title;
      if(n.correction){const {before,after}=n.correction;
        const changes=[['लि.','litres'],['FAT','fat'],['SNF','snf'],['दर','rate']].filter(([,k])=>validMetric(before[k])&&validMetric(after[k])&&Number(before[k])!==Number(after[k]));
        preview=changes.length?changes.map(([label,k])=>(k==='rate'?currency(before[k]):metricValue(before[k]))+' → '+(k==='rate'?currency(after[k]):metricValue(after[k]))+' '+label).join(' · '):'दुरुस्तीचा तपशील पहा';
        if(impact!==null){amount=signedMoney(impact);amountClass=impact<0?'loss':impact>0?'gain':''}
      }
    } else if(routineMilk(n)){
      const match=String(n.message||'').match(/(?:(\d{4}-\d{2}-\d{2}) · )?(?:(morning|evening) · )?(\d+(?:\.\d+)?) L \| FAT (\d+(?:\.\d+)?) \| SNF (\d+(?:\.\d+)?) \| ₹(\d+(?:\.\d+)?)/);
      if(match){title=(match[2]?marathiNotice(match[2])+' · ':'')+compactMetric(match[3],true)+' लि.';preview='FAT '+compactMetric(match[4],true)+' · SNF '+compactMetric(match[5],true);const rate=String(n.message||'').match(/दर ₹(\d+(?:\.\d+)?)/);if(rate)preview+=' · दर '+currency(rate[1])+'/लि.';amount=currency(match[6])}
      else if(n.kind==='MILK_COLLECTED'){const m=String(n.message||'').match(/(morning|evening): (\d+(?:\.\d+)?) L/);if(m){title=marathiNotice(m[1])+' · '+compactMetric(m[2],true)+' लि.';preview='तपासणी बाकी'}}
    } else if(n.kind==='FEED_SALE'){
      title='पशुखाद्य खरेदी';
      const match=String(n.message||'').match(/^\d{4}-\d{2}-\d{2} \| पशुखाद्य: (.*?) \| कपात ₹(\d+(?:\.\d+)?)$/);
      if(match){title=marathiNotice(match[1]).replace(/(\d+)\.(\d*?[1-9])0+(?=\s|$)|(\d+)\.0+(?=\s|$)/g,(_,a,b,c)=>c||a+'.'+b);preview='';amount='−'+currency(match[2]);amountClass='loss'}
    }
    return `<button type="button" class="notify farmer-message-card ${seen?'read':'unread'} v386-${type}" data-message-uid="${esc(n.uid)}" aria-label="${esc(title)} — तपशील पहा">
      <span class="notify-icon" aria-hidden="true">${n.kind==='OWNER_MESSAGE'?'✉':correction?'✎':type==='cancelled'?'×':n.feed_sale_id?'▣':'✓'}</span>
      <span class="farmer-message-text"><strong>${esc(title)}</strong>${preview?`<span class="farmer-message-preview">${esc(preview)}</span>`:''}<small>${esc(dateText)}</small></span>
      ${amount?`<strong class="farmer-message-amount ${amountClass}">${esc(amount)}</strong>`:''}
      ${seen?'':'<span class="farmer-unread-dot" aria-label="न वाचलेला संदेश"></span>'}<span class="farmer-message-chevron" aria-hidden="true">›</span></button>`;
  }
  const noticeCategory=n=>n.feed_sale_id||/^FEED/i.test(n.kind||'')?'feed':
    n.collection_id||/^(MILK_|QUALITY_|EARNINGS_SENT|RATE_CHANGED)/i.test(n.kind||'')?'milk':'general';
  // A finalized bill already accessible to this account needs no duplicate inbox card.
  function v527VisibleNotice(n){
    if(n.kind!=='BILL_FINALIZED')return true;
    const dates=String(n.message||'').match(/\b\d{4}-\d{2}-\d{2}\b/g)||[];
    const bills=[...state.finalizedBills,...(billHistory||[]),state.previousFinalizedBill].filter(Boolean);
    return !bills.some(b=>b.snapshot&&((n.billing_period_id!=null&&b.period_id!=null&&String(n.billing_period_id)===String(b.period_id))||(dates.length>=2&&b.start===dates[0]&&b.end===dates[1])));
  }
  function inboxItems(items,messages=[]){
    return [...inboxRecent(messages).map(m=>({...m,uid:'b-'+m.id,kind:'OWNER_MESSAGE',title:'डेअरीचा संदेश'})),
      ...inboxRecent(items).filter(v527VisibleNotice).map(n=>({...n,uid:'n-'+n.id}))].sort((a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at));
  }
  function preferredSection(items,messages=[]){
    const latest=inboxItems(items,messages).find(n=>noticeCategory(n)!=='general'&&!state.seenIds.has(n.uid));
    return latest?noticeCategory(latest):'milk';
  }
  function noticeMarkup(items,messages=[],section=state.messageSection||'milk'){
    const notes=inboxItems(items,messages);
    const categories=['milk','feed'];
    const tabs=categories.map((key,i)=>{
      const count=notes.filter(n=>noticeCategory(n)===key&&!state.seenIds.has(n.uid)).length;
      return `<button type="button" role="tab" aria-selected="${key===section}" class="${key===section?'active':''}" data-message-section="${key}"><svg class="dairy-icon" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#${i?'feed':'milk'}"/></svg> ${i?'पशुखाद्य':'दूध नोंदी'}<span data-section-unread="${key}" ${count?'':'hidden'}>${count}</span></button>`;
    }).join('');
    const rows=notes.filter(n=>noticeCategory(n)===section);
    const common=notes.filter(n=>noticeCategory(n)==='general');
    return `<div class="farmer-message-tabs" role="tablist" aria-label="संदेश प्रकार">${tabs}</div><div class="farmer-message-day farmer-message-category" role="tabpanel">${rows.length?rows.map(noticeCard).join(''):'<p class="small">नवीन संदेश नाहीत.</p>'}</div>${common.length?`<section class="farmer-message-day farmer-common-notices"><h3>डेअरीचे इतर संदेश</h3>${common.map(noticeCard).join('')}</section>`:''}`;
  }
  function renderInbox(){
    const list=document.getElementById('farmerNoticesList');
    if(list)list.innerHTML=noticeMarkup(state.notifications,state.broadcasts);
    updateUnreadBadge();
  }
  async function downloadProtectedPdf(path,filename){
    if(demo){alert('डेमोमध्ये PDF नाही; वास्तविक खात्यात लॉगिन करा.');return}
    // A report can take minutes to prepare. Renew before starting it so the
    // ten-minute access token does not expire midway through the report job.
    if(role==='farmer')try{await refreshFarmerToken()}catch(error){if(isAuthError(error))expireFarmerSession(error);throw error}
    const response=await DairyAIReports.getReport(path,state.token);
    if(!response.ok){let detail=`HTTP ${response.status}`;try{const body=await response.json();detail=body.detail||detail}catch(_e){}throw Error(typeof detail==='string'?detail:'PDF तयार झाले नाही')}
    if(!response.headers.get('content-type')?.includes('application/pdf'))throw Error('सर्व्हरकडून PDF मिळाले नाही.');
    const blob=await response.blob();if(!blob.size)throw Error('PDF फाइल रिकामी आहे.');
    const address=URL.createObjectURL(blob),link=document.createElement('a');
    link.href=address;link.download=filename;link.hidden=true;document.body.appendChild(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(address),60000);
  }
  async function farmerAdvancePrint(){
    const amount=Number(document.getElementById('advanceAmount')?.value||0);
    if(!Number.isInteger(amount)||amount<=0||amount>100000000){alert('योग्य रक्कम भरा');return}
    try{await downloadProtectedPdf('/api/v3/farmer/advance-request.pdf?amount='+encodeURIComponent(amount),
      `DairyAI_Advance_Request_${today()}.pdf`)}catch(e){alert('अर्ज PDF डाउनलोड झाला नाही: '+(e.message||e))}
  }
  function billTerm(offset=0){
    const d=new Date(dateOffset(0)+'T12:00:00');
    const bounds=n=>v541BillingCycle==='MONTHLY'?[1,new Date(d.getFullYear(),d.getMonth()+1,0).getDate()]:v541BillingCycle==='HALF_MONTH'?(n<=15?[1,15]:[16,new Date(d.getFullYear(),d.getMonth()+1,0).getDate()]):(n<=10?[1,10]:n<=20?[11,20]:[21,new Date(d.getFullYear(),d.getMonth()+1,0).getDate()]);
    for(let i=0;i<offset;i++){d.setDate(bounds(d.getDate())[0]);d.setDate(d.getDate()-1)}
    const y=d.getFullYear(),m=d.getMonth(),[first,last]=bounds(d.getDate());
    const iso=n=>`${y}-${String(m+1).padStart(2,'0')}-${String(n).padStart(2,'0')}`;
    return {start:iso(first),end:iso(last)};
  }
  const marathiNumberWords=['शून्य','एक','दोन','तीन','चार','पाच','सहा','सात','आठ','नऊ','दहा','अकरा','बारा','तेरा','चौदा','पंधरा','सोळा','सतरा','अठरा','एकोणीस','वीस','एकवीस','बावीस','तेवीस','चोवीस','पंचवीस','सव्वीस','सत्तावीस','अठ्ठावीस','एकोणतीस','तीस','एकतीस','बत्तीस','तेहतीस','चौतीस','पस्तीस','छत्तीस','सदतीस','अडतीस','एकोणचाळीस','चाळीस','एकेचाळीस','बेचाळीस','त्रेचाळीस','चव्वेचाळीस','पंचेचाळीस','शेहेचाळीस','सत्तेचाळीस','अठ्ठेचाळीस','एकोणपन्नास','पन्नास','एकावन्न','बावन्न','त्रेपन्न','चौपन्न','पंचावन्न','छप्पन्न','सत्तावन्न','अठ्ठावन्न','एकोणसाठ','साठ','एकसष्ट','बासष्ट','त्रेसष्ट','चौसष्ट','पासष्ट','सहासष्ट','सदुसष्ट','अडुसष्ट','एकोणसत्तर','सत्तर','एकाहत्तर','बाहत्तर','त्र्याहत्तर','चौऱ्याहत्तर','पंचाहत्तर','शहात्तर','सत्याहत्तर','अठ्ठ्याहत्तर','एकोणऐंशी','ऐंशी','एक्याऐंशी','ब्याऐंशी','त्र्याऐंशी','चौऱ्याऐंशी','पंच्याऐंशी','शहाऐंशी','सत्त्याऐंशी','अठ्ठ्याऐंशी','एकोणनव्वद','नव्वद','एक्याण्णव','ब्याण्णव','त्र्याण्णव','चौऱ्याण्णव','पंच्याण्णव','शहाण्णव','सत्त्याण्णव','अठ्ठ्याण्णव','नव्याण्णव'];
  function marathiGroup(value){const parts=[];const hundreds=Math.floor(value/100),rest=value%100;if(hundreds)parts.push(['','एकशे','दोनशे','तीनशे','चारशे','पाचशे','सहाशे','सातशे','आठशे','नऊशे'][hundreds]);if(rest)parts.push(marathiNumberWords[rest]);return parts.join(' ')}
  function marathiRupees(value){const amount=Math.round(Math.abs(Number(value)||0)*100),rupees=Math.floor(amount/100),paise=amount%100;let n=rupees,parts=[];for(const [size,label] of [[10000000,'कोटी'],[100000,'लाख'],[1000,'हजार']]){const group=Math.floor(n/size);n%=size;if(group)parts.push(marathiGroup(group),label)}if(n)parts.push(marathiGroup(n));if(!parts.length)parts.push('शून्य');let out=parts.join(' ')+(rupees===1?' रुपया':' रुपये');if(paise)out+=' '+marathiNumberWords[paise]+' पैसे';return out}
  function compactMetric(v,fraction=false){
    if(!validMetric(v))return '—';
    const raw=String(v),n=raw.includes('.')?raw.replace(/0+$/,'').replace(/\.$/,''):raw;
    return fraction&&!n.includes('.')?n+'.0':n;
  }
  function milkRegister(lines,start,end){
    return DairyAIBillLayout.milkTable(lines,start,end);
  }
  function feedRegister(snapshot){
    if(Array.isArray(snapshot.bill_breakdown?.feed_register))return snapshot.bill_breakdown.feed_register;
    const rows=[],cents=v=>Math.round(Number(v||0)*100);
    for(const sale of [...(snapshot.feed_lines||[])].sort((a,b)=>String(a.date||'').localeCompare(String(b.date||'')))){
      const items=sale.items||[];
      for(const item of items)rows.push({date:sale.date,product:item.product||'पशुखाद्य',quantity:item.quantity,unit:item.unit,amount:item.amount});
      const diff=cents(sale.amount)-items.reduce((sum,item)=>sum+cents(item.amount),0);
      if(!items.length||diff)rows.push({date:sale.date,product:items.length?'तपशील उपलब्ध नाही':'तपशील उपलब्ध नाही',amount:diff/100});
    }
    const diff=cents(snapshot.feed_purchase_amount??snapshot.feed_amount)-rows.reduce((sum,item)=>sum+cents(item.amount),0);
    if(diff)rows.push({product:'तपशील उपलब्ध नाही',amount:diff/100});
    return rows;
  }
  function receiptBreakdown(snapshot){
    if([448,458].includes(snapshot.bill_breakdown?.version))return snapshot.bill_breakdown;
    const diff=Number(snapshot.difference_amount||0), special=Number(snapshot.special_bonus||0);
    const credit=[['दूध जमा',snapshot.milk_amount],['दर फरक जमा',Math.max(0,diff)],
      ['बक्षीस',snapshot.year_end_bonus??(Number(snapshot.annual_rebate??snapshot.rebate_amount??0)-special)],
      ['विशेष बक्षीस',special],['अनामत वितरण',snapshot.anamat_distribution],['इतर जमा',snapshot.other_earnings]];
    const other=Number(snapshot.other_deductions??(Number(snapshot.opening_carry_forward||0)+Math.max(0,-diff)));
    const carry=Number(snapshot.opening_carry_forward||0),residual=other-carry-Math.max(0,-diff);
    const unknown=snapshot.opening_carry_forward==null&&Math.round(residual*100)!==0;
    const debit=[['लिटर घट ('+compactMetric(snapshot.ghasara_litres)+' लि.)',snapshot.ghasara_amount],['अनामत',snapshot.anamat_amount],
      ['अॅडव्हान्स हप्ता',snapshot.advance_principal],['अॅडव्हान्सचे व्याज',snapshot.advance_interest],
      ['ॲप शुल्क',snapshot.platform_fee_collected??snapshot.application_charges],['पशुखाद्य',snapshot.feed_amount],
      ['मागील बाकी',carry],['दर फरक कपात',Math.max(0,-diff)],['व्यवस्थापन / इंधन खर्च',snapshot.management_deduction],
      [unknown?'जुनी कपात (तपशील उपलब्ध नाही)':'इतर कपात',residual]];
    const cents=v=>Math.round(Number(v||0)*100),sum=items=>items.reduce((n,[,v])=>n+cents(v),0);
    const totals=[cents(snapshot.total_earnings??sum(credit)/100),cents(snapshot.total_deductions??sum(debit)/100)];
    const payable=cents(snapshot.final_payable??snapshot.payable);
    const receipt_rows=[];
    [credit,debit].forEach((items,i)=>{
      const nonzero=items.filter(([,v])=>cents(v)!==0),gap=totals[i]-sum(items),suffix=i?'कपात':'जमा';
      for(const [label,value] of nonzero)receipt_rows.push({label:(label.endsWith(suffix)||(!i&&['बक्षीस','विशेष बक्षीस'].includes(label)))?label:label+' '+suffix,value,kind:i?'deduction':'credit'});
      if(nonzero.length!==1||gap)receipt_rows.push({label:'एकूण '+suffix,value:totals[i]/100,kind:'total'});
    });
    receipt_rows.push({label:payable<0?'डेअरीला द्यायची रक्कम':payable>0?'तुम्हाला मिळणारी रक्कम':'हिशोब शून्य',value:Math.abs(payable)/100,kind:payable<0?'owed':'payable'});
    return {version:448,legacy_unknown_deduction:unknown,credits:credit.filter(([,v])=>cents(v)),deductions:debit.filter(([,v])=>cents(v)),total_earnings:totals[0]/100,total_deductions:totals[1]/100,payable:payable/100,receipt_rows,credit_detail_difference:(totals[0]-sum(credit))/100,deduction_detail_difference:(totals[1]-sum(debit))/100,net_difference:(payable-totals[0]+totals[1])/100};
  }
  function farmerBillMarkup(snapshot, start, end, previous=false, showPeriod=true){
    if(!snapshot)return '';
    const b=receiptBreakdown(snapshot),gap=v=>Math.round(Number(v||0)*100)!==0;
    const row=(label,amount,cls='')=>`<div class="farmer-bill-amount-row ${cls}"><span>${esc(label)}</span><b>${esc(Number(amount)<0?'−'+currency(Math.abs(Number(amount))):currency(amount))}</b></div>`;
    const feed=feedRegister(snapshot),payable=Number(b.payable||0);
    const feedDate=d=>!d?'—':String(d).slice(0,7)===String(start).slice(0,7)&&String(start).slice(0,7)===String(end).slice(0,7)?String(d).slice(-2):displayDate(d).slice(0,5);
    return `<section class="farmer-final-bill v446-receipt v447-receipt">
      <div class="v446-receipt-heading v449-receipt-head">${showPeriod?`<div class="v449-bill-identity"><strong>${esc(snapshot.name||state.profile?.name||'')} · ${esc(snapshot.code||state.profile?.code||'')}</strong><span>${esc(snapshot.dairy_name||state.session?.dairy?.name||'')}</span><span>${esc(periodLabel(start,end))}</span></div>`:'<div id="farmerBillHistory"></div>'}</div>

      <section class="v527-final-payable"><small>अंतिम देय</small><strong>${esc(payable<0?'−'+currency(Math.abs(payable)):currency(payable))}</strong><span>${esc((payable<0?'देणे बाकी · ':'')+(snapshot.payable_in_words||marathiRupees(payable)))} </span></section>
      ${milkRegister(snapshot.milk_lines,start,end)}
      <div class="farmer-bill-amount-row milk-total"><span>एकूण दूध</span><b>${esc(compactMetric(snapshot.litres,true))} लि.</b></div>
      ${snapshot.billable_litres!=null&&Number(snapshot.billable_litres)!==Number(snapshot.litres)?`<div class="farmer-bill-amount-row milk-total"><span>देय दूध</span><b>${esc(compactMetric(snapshot.billable_litres,true))} लि.</b></div>`:''}

      ${feed.length?`<table class="receipt-feed-table" aria-label="पशुखाद्य तपशील"><thead><tr><th>दि.</th><th>पशुखाद्य</th><th>प्रमाण</th><th>खरेदी ₹</th></tr></thead><tbody>${feed.map(item=>`<tr><td>${esc(feedDate(item.date))}</td><td>${esc(item.product)}</td><td>${item.quantity==null?'—':esc(compactMetric(item.quantity)+' '+marathiNotice(item.unit||''))}</td><td>${esc(compactMetric(item.amount))}</td></tr>`).join('')}</tbody></table>`:''}
 ${DairyAIBillLayout.financeTable(b,snapshot,false)}
      ${(b.legacy_unknown_deduction||[b.credit_detail_difference,b.deduction_detail_difference,b.net_difference,b.outstanding_detail_difference,b.recovery_detail_difference].some(gap))?`<p class="farmer-notice">जुन्या बिलाचा संपूर्ण तपशील उपलब्ध नाही. मूळ अंतिम रक्कम कायम आहे; डेअरीकडे पडताळा.</p>`:''}
      </section>`;
  }
function correctionMarkup(c,correction){
    const before=correction?.before||{},after=correction?.after||{},impact=correctionImpact(correction);
    const title=impact===null?'रकमेचा जुना तपशील उपलब्ध नाही':impact===0?'रकमेतील फरक नाही':impact<0?'दूध रक्कम कमी झाली':'दूध रक्कम वाढली';
    return `<h2>दूध नोंद दुरुस्ती</h2><p>${esc(displayDate(c.collection_date||c.date))} · ${c.shift==='evening'?'संध्याकाळ':'सकाळ'}</p>
      <div class="milk-impact ${impact===null?'':impact<0?'loss':impact>0?'gain':''}"><span>${title}</span>${impact===null?'':`<strong>${esc(signedMoney(impact))}</strong>`}</div>
      <table class="milk-compare"><thead><tr><th>तपशील</th><th>आधी</th><th>आता</th></tr></thead><tbody>
      ${[['लिटर','litres',3],['FAT','fat',3],['SNF','snf',3],['दर ₹/लि.','rate',2],['रक्कम ₹','amount',2]].map(([label,key,places])=>{
        const changed=validMetric(before[key])&&validMetric(after[key])&&Number(before[key])!==Number(after[key]);
        return `<tr><th>${label}</th><td>${esc(metricValue(before[key],places))}</td><td class="${changed?'changed-value':''}">${esc(metricValue(after[key],places))}</td></tr>`;
      }).join('')}</tbody></table>${correction?.reason?`<p class="milk-legend">कारण: ${esc(correction.reason)}</p>`:''}`;
  }
  function latestFinalizedFarmerBill(){
    const candidates=(Array.isArray(state.finalizedBills)?state.finalizedBills:[]).filter(item=>item&&item.snapshot);
    if(candidates.length){
      candidates.sort((a,b)=>String(b.end||'').localeCompare(String(a.end||'')));
      return {...candidates[0],previous:false};
    }
    if(state.finance?.status==='FINALIZED'&&state.finance?.bill){
      return {start:state.start,end:state.end,snapshot:state.finance.bill,previous:false};
    }
    if(state.previousFinalizedBill?.snapshot)return {...state.previousFinalizedBill,previous:true};
    return null;
  }
  let billHistory=null, selectedBillKey='', historyPending=null, historyChecked=0;
  const billKey=b=>`${b.start}|${b.end}`;
  async function loadBillHistory(force=false){
    if(demo)return;
    if(historyPending)return historyPending;
    const scope=farmerOfflineScope();if(!scope)return;
    historyPending=(async()=>{
      const saved=await persistentFarmerRead('/api/v3/farmer/bill-history');
      if(farmerOfflineScope()!==scope)return;
      if(saved&&billHistory===null){billHistory=saved.bills;showLatestFarmerBill(false)}
      if(navigator.onLine===false||(!force&&Date.now()-historyChecked<300000))return;
      try{const result=await api('/api/v3/farmer/bill-history');if(farmerOfflineScope()!==scope)return;billHistory=result.bills;historyChecked=Date.now();showLatestFarmerBill(false);renderInbox()}catch(e){console.warn('Bill history unavailable',e);const status=document.getElementById('billHistoryStatus');if(status)status.textContent='जुनी बिले अद्ययावत करण्यासाठी इंटरनेट जोडून पुन्हा प्रयत्न करा.'}
    })().finally(()=>{historyPending=null});return historyPending;
  }
  function showLatestFarmerBill(sync=true){
    const host=document.getElementById('farmerBillResult');if(!host)return;
    const download=document.getElementById('farmerBillsPdf'),latest=latestFinalizedFarmerBill();
    const all=[...(latest?[latest]:[]),...(billHistory||[])];
    const bills=[...new Map(all.filter(b=>b?.snapshot&&b.snapshot.has_activity!==false).map(b=>[billKey(b),b])).values()].sort((a,b)=>b.end.localeCompare(a.end));
    const bill=bills.find(b=>billKey(b)===selectedBillKey)||bills[0];
    host.innerHTML=bill?farmerBillMarkup(bill.snapshot,bill.start,bill.end,!!bill.previous,false):'';
    const identity=document.getElementById('farmerBillIdentity');if(identity)identity.textContent=bill?(bill.snapshot.name||state.profile?.name||'दूध बिल'):'';
    const list=document.getElementById('farmerBillHistory');
    if(list&&bill){
      const index=bills.indexOf(bill);
      list.innerHTML=bill?`<div class="v446-term-nav"><button type="button" data-step="1" aria-label="मागील बिल" ${index===bills.length-1?'disabled':''}>‹</button><select id="billPeriod" aria-label="बिलाचा कालावधी">${bills.map(b=>`<option value="${esc(billKey(b))}" ${b===bill?'selected':''}>${esc(periodLabel(b.start,b.end))}</option>`).join('')}</select><button type="button" data-step="-1" aria-label="पुढील बिल" ${index===0?'disabled':''}>›</button></div>`:'';
      const selectBill=next=>{if(!next)return;selectedBillKey=billKey(next);showLatestFarmerBill(false)};
      list.querySelectorAll('[data-step]').forEach(node=>node.onclick=()=>selectBill(bills[index+Number(node.dataset.step)]));
      list.querySelector('#billPeriod')?.addEventListener('change',e=>selectBill(bills.find(b=>billKey(b)===e.target.value)));
    }
    host.hidden=false;
    if(download){download.hidden=!bill;download.disabled=!bill}
    if(sync)void loadBillHistory();
    const start=document.getElementById('billStart'),end=document.getElementById('billEnd');
    if(!bill){
      if(start)start.value='';if(end)end.value='';
      host.innerHTML='<div class="farmer-bill-empty"><strong>अजून अंतिम बिल तयार झालेले नाही</strong><p>डेअरीने बिल अंतिम केल्यावर येथे दिसेल.</p></div>';
      return;
    }
    if(start)start.value=bill.start;if(end)end.value=bill.end;
  }
  async function farmerBillsPrint(){
    const start=document.getElementById('billStart')?.value,end=document.getElementById('billEnd')?.value;
    if(!start||!end||end<start){alert('योग्य तारीख निवडा');return}
    try{await downloadProtectedPdf(`/api/v3/farmer/bills.pdf?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`,
      `DairyAI_My_Bills_${start}_${end}.pdf`)}catch(e){alert('दूध बिल PDF डाउनलोड झाला नाही: '+(e.message||e))}
  }
  function showEntrySheet(rows){
    document.getElementById('dairyai-entry-sheet')?.remove();
    const overlay=document.createElement('div');overlay.id='dairyai-entry-sheet';overlay.className='dairyai-sheet-overlay';
    overlay.innerHTML=`<section class="dairyai-sheet" role="dialog" aria-modal="true" aria-label="दूध नोंद"><button class="dairyai-sheet-close" aria-label="बंद करा">✕</button><h2>दुधाची नोंद</h2>${rows.map(([k,v])=>`<div class="dairyai-sheet-row"><span>${esc(k)}</span><strong>${esc(v??'—')}</strong></div>`).join('')}</section>`;
    overlay.addEventListener('click',e=>{if(e.target===overlay||e.target.closest('.dairyai-sheet-close'))overlay.remove()});
    document.body.append(overlay);
  }
  function noteForUid(uid){
    if(uid.startsWith('b-'))return state.broadcasts.find(x=>'b-'+x.id===uid);
    return state.notifications.find(x=>'n-'+x.id===uid);
  }
  async function openNoticeEntry(uid){
    const note=noteForUid(uid);if(!note)return;
    markNoticeRead(uid);
    const title=uid.startsWith('b-')?'डेअरीचा संदेश':isCorrection(note)&&note.collection_id?'दूध नोंद दुरुस्ती':note.title||'दूध नोंद';
    const date=note.created_at?messageDay(note)+' '+messageTime(note):'—';
    // Show the tapped message immediately, even when the collection API is slow.
    showEntrySheet([['दिनांक',date],['संदेश',(uid.startsWith('b-')?String:marathiNotice)(note.message)||'—']]);
    const sheet=document.querySelector('#dairyai-entry-sheet .dairyai-sheet');if(sheet)sheet.querySelector('h2').textContent=title;
    if(note.kind==='ADVANCE_DISBURSED'||note.kind==='RATE_CHANGED'){
      if(sheet){
        const b=document.createElement('button');b.type='button';b.className='farmer-action farmer-wide';
        b.textContent=note.kind==='ADVANCE_DISBURSED'?'अॅडव्हान्स इतिहास पहा':'दरपत्रक पहा';
        b.onclick=()=>{document.getElementById('dairyai-entry-sheet')?.remove();root.querySelector('[data-go-tab="'+(note.kind==='ADVANCE_DISBURSED'?'advance':'rates')+'"]')?.click();};sheet.append(b);
      }
      return;
    }
    if(note.billing_period_id){
      const opened=document.getElementById('dairyai-entry-sheet');
      try{
        const result=await api(`/api/v3/notifications/${Number(note.id)}/entry`),bill=result.bill;
        if(document.getElementById('dairyai-entry-sheet')!==opened||!bill)return;
        const detail=opened.querySelector('.dairyai-sheet');
        if(detail)detail.innerHTML=`<button class="dairyai-sheet-close" aria-label="बंद करा">✕</button>${farmerBillMarkup(bill.snapshot,bill.start,bill.end)}`;
      }catch(_error){const tip=document.createElement('p');tip.className='farmer-message-detail-error';tip.textContent='बिलाचा तपशील सध्या मिळाला नाही. संदेशातील कालावधी नोंदीत पाहा.';opened.querySelector('.dairyai-sheet')?.appendChild(tip)}
      return;
    }
    if(uid.startsWith('b-')||(!note.collection_id&&!note.feed_sale_id))return;
    const opened=document.getElementById('dairyai-entry-sheet');
    try{
      const d=await api(`/api/v3/notifications/${Number(note.id)}/entry`),c=d.collection||{};
      if(document.getElementById('dairyai-entry-sheet')!==opened)return;
      if(d.feed_sale){const f=d.feed_sale;if(f.reassigned){showEntrySheet([['स्थिती','ही विक्री आता तुमच्या खात्यात नाही'],['संदेश',(uid.startsWith('b-')?String:marathiNotice)(note.message)||'—']]);const a=document.querySelector('#dairyai-entry-sheet .dairyai-sheet');if(a)a.querySelector('h2').textContent=title;return;}showEntrySheet([['दिनांक',displayDate(f.sale_date)],['पशुखाद्य',f.items.map(x=>x.product+' · '+x.quantity+' '+marathiNotice(x.unit)).join(', ')],['एकूण रक्कम',currency(f.total_amount)],['बिलातून कपात',f.voided?'₹0':currency(f.bill_amount??(f.payment_mode&&f.payment_mode!=='BILL'?0:f.total_amount))],...(Number(f.received_amount??(f.payment_mode&&f.payment_mode!=='BILL'?f.total_amount:0))>0?[[f.payment_mode==='UPI'?'UPI जमा':f.payment_mode==='RECEIVED'?'दिलेली रक्कम':'रोख जमा',currency(f.received_amount??f.total_amount)],['परतफेड',f.refunded_on?displayDate(f.refunded_on):'—']]:[]),['स्थिती',f.voided?'रद्द':'नोंदवलेली / सुधारित']]);
        const detail=document.querySelector('#dairyai-entry-sheet .dairyai-sheet');if(detail)detail.querySelector('h2').textContent=title;return;}
      if(d.correction){opened.querySelector('.dairyai-sheet').innerHTML='<button class="dairyai-sheet-close" aria-label="बंद करा">✕</button>'+correctionMarkup(c,d.correction);return;}
      if(isCorrection(note)){const tip=document.createElement('p');tip.className='farmer-message-detail-error';tip.textContent='या दुरुस्तीचा जुना तपशील उपलब्ध नाही.';opened.querySelector('.dairyai-sheet')?.appendChild(tip);return;}
      showEntrySheet([['दिनांक',displayDate(c.collection_date||c.date)||date],['पाळी',c.shift==='morning'?'सकाळ':c.shift==='evening'?'संध्याकाळ':c.shift||'—'],
        ['दूध (लिटर)',metricValue(c.litres)],['फॅट',(c.fat??c.collector_fat)==null?'तपासणी बाकी':DairyAIBillLayout.compact(c.fat??c.collector_fat,true)],['एस.एन.एफ.',(c.snf??c.collector_snf)==null?'तपासणी बाकी':DairyAIBillLayout.compact(c.snf??c.collector_snf,true)],
        ['दर ₹/लि.',c.rate==null?'—':currency(c.rate)],['रक्कम',c.amount==null?'तपासणी बाकी':currency(c.amount)],['स्थिती',d.edited?'सुधारित':'मूळ नोंद'],
        ...(d.quantity_warning?.warning?[['⚠ दूध प्रमाण तपासा',`मागील ३ दिवसांची सरासरी ${d.quantity_warning.baseline_litres} लि. · फरक ${d.quantity_warning.difference_litres} लि.`]]:[])]);
      const actual=document.querySelector('#dairyai-entry-sheet .dairyai-sheet');if(actual){actual.querySelector('h2').textContent=title;if(d.quantity_warning?.warning)actual.classList.add('dairyai-vague-entry')}
    }catch(error){
      if(document.getElementById('dairyai-entry-sheet')!==opened)return;
      const tip=document.createElement('p');tip.className='farmer-message-detail-error';tip.textContent='नोंदीचे तपशील मिळाले नाहीत. संदेश वर दिलेला आहे. पुन्हा प्रयत्न करा.';
      opened.querySelector('.dairyai-sheet')?.appendChild(tip);
    }
  }
  function markNoticeRead(uid){
    state.seenIds.add(String(uid));
    try{localStorage.setItem('dairyai-read-notes-'+(state.farmerId||'unknown'),JSON.stringify([...state.seenIds].slice(-500)))}catch(_e){}
    const card=[...document.querySelectorAll('[data-message-uid]')].find(n=>n.dataset.messageUid===uid);
    if(card){card.classList.remove('unread');card.classList.add('read');card.querySelector('.farmer-unread-dot')?.remove();const group=card.closest?.('.farmer-routine-notices');const badge=group?.querySelector('.routine-unread');if(badge){const count=group.querySelectorAll('.farmer-message-card.unread').length;badge.textContent=count?count+' नवीन':'';}}
    updateUnreadBadge();
  }
  function updateUnreadBadge(){
    const unread=inboxRecent(state.notifications).filter(v527VisibleNotice).filter(n=>!state.seenIds.has('n-'+n.id)).length+
      inboxRecent(state.broadcasts).filter(n=>!state.seenIds.has('b-'+n.id)).length;
    for(const key of ['milk','feed']){
      const count=inboxRecent(state.notifications).filter(n=>noticeCategory(n)===key&&!state.seenIds.has('n-'+n.id)).length;
      document.querySelectorAll('[data-section-unread="'+key+'"]').forEach(el=>{el.textContent=String(count);el.hidden=!count});
    }
    document.querySelectorAll('[data-unread-count]').forEach(el=>{el.textContent=unread>99?'99+':String(unread);el.hidden=!unread});
    const banner=document.getElementById('farmerUnreadAction');if(banner){banner.hidden=!unread;banner.textContent=`${unread} नवीन संदेश — वाचण्यासाठी उघडा ›`}
    const preview=document.getElementById('farmerLatestMessage');
    if(preview){const latest=inboxRecent([...state.notifications.filter(v527VisibleNotice),...state.broadcasts])[0];preview.hidden=!latest;preview.textContent=latest?'नवीन संदेश: '+(latest.message||latest.title||'संदेश पहा')+' ›':'';}
  }
  const pushStatus=message=>{const node=document.getElementById('farmerPushStatus');if(node)node.textContent=message};
  function pushTimeout(operation,milliseconds,error){
    let timer;
    return Promise.race([Promise.resolve(operation),new Promise((_resolve,reject)=>{
      timer=setTimeout(()=>reject(Error(error)),milliseconds);
    })]).finally(()=>clearTimeout(timer));
  }
  async function initFarmerPush(){
    if(directAdmin)return;
    if(pushRegistrationPromise)return pushRegistrationPromise;
    if(demo||role!=='farmer'||!state.token||farmerSessionUnavailable()||state.offlineDataUsed)return false;
    if(!window.isSecureContext){pushStatus('HTTPS पत्ता आवश्यक आहे. Chrome मध्ये डेअरीची HTTPS लिंक उघडा.');return false}
    if(!('Notification' in window)){pushStatus('या ब्राउझरमध्ये फोन सूचना उपलब्ध नाहीत. Android Chrome मधील स्थापित ॲप उघडा.');return false}
    if(!('serviceWorker' in navigator)){pushStatus('ब्राउझर Service Worker वापरू शकत नाही. Chrome अपडेट करून पुन्हा उघडा.');return false}
    if(Notification.permission==='denied'){
      pushStatus('सूचना फोनने बंद केल्या आहेत. Android Settings → Apps → DairyAI / Chrome → Notifications येथे परवानगी द्या.');return false;
    }
    if(Notification.permission!=='granted'){
      pushStatus('सूचना मिळवण्यासाठी संदेश उघडा आणि फोनची परवानगी द्या.');return false;
    }
    if(pushLastRegisteredAt&&Date.now()-pushLastRegisteredAt<15*60*1000){
      pushStatus('✓ फोनवर सूचना चालू आहेत.');return true;
    }
    pushStatus('फोनवर सूचना सुरू करत आहोत…');
    pushRegistrationPromise=(async()=>{
      const cfg=await pushTimeout(api('/api/v3/push/config'),15000,'Firebase सेटिंग्ज मिळाल्या नाहीत. इंटरनेट तपासा.');
      if(!cfg.enabled)throw Error('सर्व्हरवर Web config / VAPID सेट केलेले नाहीत.');
      if(!window.firebase?.messaging)throw Error('Firebase लायब्ररी डाउनलोड झाली नाही. Chrome मध्ये इंटरनेट तपासा.');
      if(!window.firebase.apps.length)window.firebase.initializeApp(cfg.firebase);
      const reg=await pushTimeout(navigator.serviceWorker.register('/service-worker.js',
        {scope:'/',updateViaCache:'none'}),15000,'ऑफलाइन सेवा सुरू झाली नाही. अ‍ॅप अपडेट करून पुन्हा उघडा.');
      await pushTimeout(navigator.serviceWorker.ready,15000,'Service Worker तयार नाही. Chrome मध्ये पान अपडेट करा.');
      const token=await pushTimeout(window.firebase.messaging().getToken({
        vapidKey:cfg.vapid_public_key,serviceWorkerRegistration:reg
      }),30000,'Firebase टोकन मिळण्यास उशीर होतो आहे. इंटरनेट / Chrome सेटिंग्ज तपासा.');
      if(!token)throw Error('Firebase कडून फोन टोकन मिळाले नाही.');
      if(farmerSessionUnavailable())return false;
      await pushTimeout(api('/api/v3/push/token','POST',{token}),15000,
        'फोन नोंदणी सर्व्हरवर जतन झाली नाही. इंटरनेट तपासा.');
      pushLastRegisteredAt=Date.now();
      pushStatus('✓ फोनवर सूचना चालू आहेत.');
      const testButton=document.getElementById('farmerTestPush');if(testButton)testButton.hidden=false;
      if(typeof pushMessageUnsubscribe==='function')try{pushMessageUnsubscribe()}catch{}
      pushMessageUnsubscribe=window.firebase.messaging().onMessage(payload=>{
        if(farmerSessionUnavailable())return;
        invalidateFarmerReads();
        if(!document.hidden){
          // Rate and advance messages must also refresh the compact home summary;
          // keep the existing inbox refresh and avoid a periodic extra API call.
          if(['RATE_CHANGED','ADVANCE_DISBURSED'].includes(payload?.data?.kind)){
            if(payload?.data?.kind==='RATE_CHANGED')void refreshFarmerPricing(true);
            if(['home','advance'].includes(state.farmerTab))void loadRole(true);
            else farmerRefreshPending=true;
          }
          void refreshFarmerInbox();
        }
        // A foreground FCM event is not displayed by the Firebase SDK. Show it
        // through the installed PWA's service worker, not the Notification constructor
        // (which displays a generic Chrome notification on Android).
        const id=String(payload?.data?.notification_id||'');
        const notice=/^\d+$/.test(id)?id:'';
        const title=String(payload?.notification?.title||'नवीन सूचना');
        const branded=title.startsWith('माझी डेअरी')?title:'माझी डेअरी · '+title;
        void navigator.serviceWorker.ready.then(reg=>reg.showNotification(branded,{
          body:String(payload?.notification?.body||'तुमच्या डेअरीची नवीन सूचना आहे.'),
          icon:'/icons/icon-192.png',badge:'/icons/icon-192.png',
          tag:notice?'dairyai-farmer-'+notice:'dairyai-farmer-message',lang:'mr',
          data:{notice_id:notice,url:'/farmer/?inbox=1'+(notice?'&notice='+notice:'')}
        })).catch(error=>console.warn('DairyAI foreground push:',error));
      });
      try{
        const health=await api('/api/v3/push/status');
        if(!health.service_credentials_available)pushStatus('फोन नोंदणीकृत आहे; पण Render वर Firebase सेवा की उपलब्ध नाही. डेअरीला कळवा.');
        else if(health.delivery_mode==='inline'&&!health.inline_running)pushStatus('फोन नोंदणीकृत आहे; पण Firebase पाठवणारा सर्व्हरवर चालू नाही. डेअरीला कळवा.');
        else if(health.delivery_mode==='external-worker')pushStatus('फोन नोंदणीकृत आहे; पण संदेश पाठवणारा worker अजून सुरू नाही.');
      }catch(error){console.warn('FCM status check:',error)}
      return true;
    })().catch(error=>{
      pushStatus('सूचना नोंदणी अयशस्वी: '+(error?.message||'अज्ञात त्रुटी')+'. फोनवरील संदेश ॲपमध्ये दिसतील.');
      console.warn('FCM registration:',error);
      return false;
    }).finally(()=>{pushRegistrationPromise=null});
    return pushRegistrationPromise;
  }
  async function refreshFarmerInbox(){
    if(demo||role!=='farmer'||farmerSessionUnavailable()||!state.token||inboxPollBusy||document.visibilityState==='hidden')return;
    inboxPollBusy=true;
    try{
      lastInboxCheck=Date.now();
      const generation=cacheGeneration;
      const [notes, messages]=await Promise.all([api('/api/v3/notifications'),api('/api/v3/messages/mine')]);
      if(farmerSessionUnavailable()||generation!==cacheGeneration)return;
      // OWNER_MESSAGE notifications exist only to drive FCM; the full broadcast
      // is already displayed below, so do not show the same message twice.
      const allNotes=(notes.notifications||[]).filter(n=>n.kind!=='OWNER_MESSAGE'), allMessages=messages.messages||[];
      const newNotes=allNotes.filter(n=>Number(n.id)>latestNotification);
      const newMessages=allMessages.filter(m=>Number(m.id)>latestBroadcast);
      state.notifications=inboxRecent(allNotes);state.broadcasts=inboxRecent(allMessages);
      latestNotification=Math.max(latestNotification,...allNotes.map(n=>Number(n.id)||0));
      latestBroadcast=Math.max(latestBroadcast,...allMessages.map(m=>Number(m.id)||0));
      const messageList=document.getElementById('farmerMessagesList');if(messageList)messageList.innerHTML='';
      if(state.chooseMessageSection&&state.farmerTab==='messages'){state.messageSection=preferredSection(state.notifications,state.broadcasts);state.chooseMessageSection=false}
      const pushed=state.notifications.find(n=>String(n.id)===state.pendingNoticeId);
      if(pushed&&noticeCategory(pushed)!=='general')state.messageSection=noticeCategory(pushed);
      renderInbox();
      updateUnreadBadge();
      if(inboxPrimed&&(newNotes.length||newMessages.length)){
        const banner=document.getElementById('farmerInboxNew');
        if(banner){banner.hidden=false;banner.textContent=`${newNotes.length+newMessages.length} नवीन सूचना / संदेश आले आहेत`}
      }
      inboxPrimed=true;state.farmerInboxLoaded=true;
      // The push link contains the exact notification ID; show its entry after
      // the inbox has loaded rather than dropping the deep link on navigation.
      if(state.pendingNoticeId){
        const id=state.pendingNoticeId;
        if(state.notifications.some(n=>String(n.id)===id)){
          state.pendingNoticeId=null;
          await openNoticeEntry('n-'+id);
        }else if(allNotes.some(n=>String(n.id)===id))state.pendingNoticeId=null;
      }
      const err=document.getElementById('farmerInboxError');if(err)err.hidden=true;
    }catch(_ignored){const err=document.getElementById('farmerInboxError');if(err){err.hidden=false;err.textContent='संदेश मिळाले नाहीत. इंटरनेट तपासून पुन्हा प्रयत्न करा.'}}
    finally{inboxPollBusy=false}
  }
  // No continuous polling: fetch inbox on app open and on explicit refresh.
  // If the farmer returns to the app after 5 minutes, refresh once. This is
  // not Firebase/FCM; it avoids two API calls every eight seconds per farmer.
  let lastInboxCheck=Date.now();
  function refreshFarmerOnResume(){
    if(checkFarmerAuthChange())return;
    if(role==='farmer'&&!farmerSignedOut&&document.visibilityState==='visible'&&
        (farmerRefreshPending||Date.now()-lastResumeRefresh>=(farmerRecovery&&canAutoRecover()?10000:300000))){
      resetRecovery();farmerRefreshPending=false;lastResumeRefresh=Date.now();invalidateFarmerReads();void loadRole(false);
    }
  }
  window.addEventListener('pageshow',refreshFarmerOnResume);
  document.addEventListener('visibilitychange',()=>{
    // Android may grant notification permission from Settings while the PWA is
    // in the background. Synchronize the token when the farmer comes back.
    if(role==='farmer'&&!document.hidden&&state.token&&'Notification' in window&&Notification.permission==='granted'){
      void initFarmerPush();
    }
    refreshFarmerOnResume();
  });
  // The shared role-aware install invitation is provided by /pwa-install.js.
  navigator.serviceWorker?.addEventListener('message',event=>{if(event.data?.type==='DAIRYAI_OPEN_INBOX'&&role==='farmer'){
    const id=String(event.data.notice_id||'');
    state.pendingNoticeId=/^\d+$/.test(id)?id:null;
    state.farmerTab='messages';state.chooseMessageSection=true;state.farmerInboxLoaded=false;invalidateFarmerReads();void loadRole();
  }});
  const root = document.getElementById('app');
  if(role==='farmer' && window.isSecureContext && 'serviceWorker' in navigator){
    navigator.serviceWorker.register('/service-worker.js',{updateViaCache:'none'}).catch(()=>{});
  }
  const today = () => new Date().toLocaleDateString('en-CA');
  function dateOffset(delta){const d=new Date();d.setDate(d.getDate()+delta);const y=d.getFullYear(),m=String(d.getMonth()+1).padStart(2,'0'),day=String(d.getDate()).padStart(2,'0');return `${y}-${m}-${day}`;}
  const esc=x=>String(x??'').replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
  const currency=v=>'₹'+Number(v||0).toLocaleString('en-IN',{minimumFractionDigits:0,maximumFractionDigits:1});
  const sampleFarmers=[{id:105,code:'105',name:'सुनिता पाटील'},{id:106,code:'106',name:'राजेंद्र शिंदे'},{id:107,code:'107',name:'सचिन देशमुख'}];
  const sampleRows=[
    {id:11,farmer_id:105,collection_date:dateOffset(0),shift:'morning',litres:'8.500',status:'PRICED',fat:'4.200',snf:'8.500',rate:'38.5000',amount:'327.25'},
    {id:12,farmer_id:106,collection_date:dateOffset(0),shift:'morning',litres:'6.750',status:'RECEIVED',fat:null,snf:null,rate:null,amount:null},
    {id:13,farmer_id:107,collection_date:dateOffset(0),shift:'morning',litres:'9.200',status:'RECEIVED',fat:null,snf:null,rate:null,amount:null},
    {id:14,farmer_id:105,collection_date:dateOffset(-1),shift:'evening',litres:'7.200',status:'PRICED',fat:'4.100',snf:'8.600',rate:'38.0000',amount:'273.60'},
    {id:15,farmer_id:105,collection_date:dateOffset(-1),shift:'morning',litres:'8.000',status:'PRICED',fat:'4.200',snf:'8.500',rate:'38.5000',amount:'308.00'},
  ];
  const demoNotes=[
    {id:3,kind:'QUALITY_CONFIRMED',title:'दुधाचे बिल तयार झाले',message:'८.५० लिटर | फॅट ४.२ | SNF ८.५ | रक्कम ₹३२७.२५'},
    {id:2,kind:'MILK_COLLECTED',title:'दूध स्वीकारले',message:'आज सकाळ · ८.५० लिटर · तपासणी पूर्ण'},
    {id:1,kind:'MILK_COLLECTED',title:'दूध स्वीकारले',message:'काल संध्याकाळ · ७.२० लिटर'},
  ];
  const readCache=new Map(), readPending=new Map();
  let cacheGeneration=0;
  function invalidateFarmerReads(){cacheGeneration++;readCache.clear();readPending.clear()}
  function invalidateInboxReads(){for(const path of ['/api/v3/notifications','/api/v3/messages/mine'])readCache.delete(state.token+'|'+path)}
  const OFFLINE_SESSION_KEY='dairyai-farmer-offline-session';
  function validFarmerSession(value){return !!value&&value.role==='FARMER'&&Number(value.dairy_id)>0&&Number(value.user_id)>0&&Number(value.farmer_id)>0}
  function readFarmerOfflineSession(){
    if(directAdmin)return null;
    // Storage access can fail independently on some installed PWAs.
    for(const get of [()=>localStorage.getItem(OFFLINE_SESSION_KEY),()=>sessionGet(OFFLINE_SESSION_KEY)]){
      try{const value=JSON.parse(get()||'null');if(validFarmerSession(value))return value}catch(_e){}
    }
    return null;
  }
  function saveFarmerOfflineSession(value){
    if(directAdmin)return;
    if(!validFarmerSession(value))return;
    const metadata=JSON.stringify({role:'FARMER',dairy:value.dairy,dairy_id:value.dairy_id,user_id:value.user_id,farmer_id:value.farmer_id,name:value.name,billing_cycle:value.billing_cycle||'TEN_DAY'});
    try{localStorage.setItem(OFFLINE_SESSION_KEY,metadata)}catch(_e){}
    sessionSet(OFFLINE_SESSION_KEY,metadata);
  }
  let farmerDeviceId='';
  function farmerOfflineScope(){
    if(directAdmin)return '';
    if(role!=='farmer'||!validFarmerSession(state.session))return '';
    if(!farmerDeviceId){try{farmerDeviceId=localStorage.getItem('dairyai-farmer-device')||'';if(!farmerDeviceId){farmerDeviceId=uuid();localStorage.setItem('dairyai-farmer-device',farmerDeviceId)}}catch(_e){farmerDeviceId='session-device'}}
    return `d${state.session.dairy_id}:u${state.session.user_id}:f${state.session.farmer_id}:${farmerDeviceId}`;
  }
  const farmerPricing=window.DairyAIOfflinePricing?.createClient({
    scope:()=>farmerOfflineScope()?'farmer:'+farmerOfflineScope():'',
    get:async()=>{try{return await requestApi('/api/v3/farmer/rate-chart');}
      catch(e){if(e.status!==401||farmerSessionUnavailable())throw e;await refreshFarmerToken();return requestApi('/api/v3/farmer/rate-chart');}}
  });
  let rateKind='',rateRow=0,rateCol=0;
  function v527RateCard(r){return '<span class="v527-card-icon">'+farmerIcon('rates')+'</span><span><strong>दूध दरपत्रक</strong><small>FAT 3.5 · SNF 8.5'+(r?.milk_type?' · '+(r.milk_type==='buffalo'?'म्हैस':'गाय'):'')+(r?.as_of&&r.as_of!==dateOffset(0)?' · जतन केलेला':'')+'</small></span><b>'+(r?.rate==null?'—':esc(currency(r.rate))+' / लि.')+'</b><span aria-hidden="true">›</span>';}
  function paintFarmerRates(bundle){
    const card=root.querySelector('[data-v506-rate-summary]');
    if(bundle?.benchmark&&(bundle.as_of>String(state.benchmark?.as_of||'')||bundle.as_of===state.benchmark?.as_of&&Number(bundle.benchmark.chart_version||0)>=Number(state.benchmark?.chart_version||0))){
      state.benchmark=bundle.benchmark;const r=state.benchmark;
      if(card)card.innerHTML=v527RateCard(r);
    }
    const host=root.querySelector('#v506FarmerRates');if(!host)return;
    if(!bundle?.charts?.length){host.textContent='दरपत्रक उपलब्ध नाही. इंटरनेट जोडून पुन्हा प्रयत्न करा.';return;}
    const charts=bundle.charts;const chart=charts.find(c=>c.milk_type===(rateKind||state.benchmark?.milk_type))||charts[0];rateKind=chart.milk_type;
    const fats=chart.fats||[],snfs=chart.snfs||[],cols=snfs.length||1;
    const previous=host.querySelector(".v506-rate-table"),same=previous?.dataset.chart===rateKind,top=same?previous.scrollTop:0,left=same?previous.scrollLeft:0;
    const amount=v=>v==null?'—':metricValue(v/10000,2);
    const quality=v=>metricValue(v/10000);
    host.innerHTML='<div class="v506-rate-kinds">'+charts.map(c=>'<button type="button" data-rate-kind="'+esc(c.milk_type)+'" class="'+(c===chart?'active':'')+'">'+(c.milk_type==='buffalo'?'म्हैस':'गाय')+'</button>').join('')+'</div><p class="small-muted">लागू: '+esc(displayDate(chart.effective_from))+' · '+esc(bundle.as_of===dateOffset(0)&&navigator.onLine!==false?'सध्याचे दरपत्रक':'जतन केलेले दरपत्रक · '+displayDate(bundle.as_of))+'</p>'+
      (chart.chart_type==='FIXED_RATE'?'<div class="v506-fixed">₹'+amount(chart.fixed_rate)+' / लि.</div>':
       '<div class="v506-rate-table" tabindex="0" aria-label="फॅट व एसएनएफ दरपत्रक" data-chart="'+esc(rateKind)+'"><table><thead><tr><th>FAT'+(snfs.length?' / SNF':'')+'</th>'+(snfs.length?snfs.map(x=>'<th>'+quality(x)+'</th>').join(''):'<th>दर ₹/लि.</th>')+'</tr></thead><tbody>'+fats.map((f,i)=>'<tr><th>'+quality(f)+'</th>'+Array.from({length:cols},(_,j)=>'<td class="'+(f===35000&&(!snfs.length||snfs[j]===85000)?'current':'')+'">'+amount(chart.rates[i*cols+j])+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>');
    const table=host.querySelector('.v506-rate-table');if(table){table.scrollTop=top;table.scrollLeft=left;}
    host.querySelectorAll('[data-rate-kind]').forEach(el=>el.onclick=()=>{rateKind=el.dataset.rateKind;rateRow=rateCol=0;paintFarmerRates(bundle);});
  }
  async function refreshFarmerPricing(force=false){
    if(demo||!farmerPricing||farmerSessionUnavailable())return;
    const scope=farmerOfflineScope(),epoch=farmerAuthEpoch;
    const old=farmerPricing.current()?.benchmark;
    const value=await farmerPricing.refresh(force||!!(old&&state.benchmark?.as_of>=old.as_of&&Number(state.benchmark.chart_version||0)>Number(old.chart_version||0)));
    if(scope===farmerOfflineScope()&&epoch===farmerAuthEpoch&&!farmerSessionUnavailable())paintFarmerRates(value);
  }
  const persistentFarmerRead=async path=>{const scope=farmerOfflineScope();if(!scope||!window.DairyAIFarmerOffline)return undefined;try{return await window.DairyAIFarmerOffline.get(scope,path)}catch(_e){return undefined}};
  const AUTH_CHANGE='dairyai-farmer-auth-change', CONTACT='dairyai-farmer-dairy-contact', AUTH_BLOCK='dairyai-farmer-auth-block-v477';
  const localGet=key=>{try{return localStorage.getItem(key)||''}catch{return ''}};
  const localSet=(key,value)=>{try{localStorage.setItem(key,value)}catch{}};
  // An inaccessible localStorage is not an explicit account change.
  const readAuthMarker=()=>{if(directAdmin)return null;try{return localStorage.getItem(AUTH_CHANGE)||''}catch{return null}};
  let authRevision=directAdmin?'':(readAuthMarker()??sessionGet(AUTH_CHANGE)??'');
  const authMarkerChanged=()=>{const latest=readAuthMarker();return latest!==null&&latest!==authRevision;};
  const farmerBuild=String(document.currentScript?.src||'').match(/[?&]v=(\d+)(?:&|$)/)?.[1]||'';
  const deniedReasons=new Set(['expired','revoked','phone_changed','account_inactive','dairy_inactive','identity_changed']);
  const recoverableReasons=new Set(['missing_cookie','unknown_cookie','unverified']);
  const sessionReasons=new Set([...deniedReasons,...recoverableReasons]);
  const safeReason=value=>sessionReasons.has(value)?value:'unverified';
  const safeRef=value=>/^[a-f0-9]{16}$/i.test(value||'')?value:'';
  const sameFarmer=(a,b)=>validFarmerSession(a)&&validFarmerSession(b)&&['dairy_id','user_id','farmer_id'].every(k=>Number(a[k])===Number(b[k]));
  const isAuthError=e=>[401,403].includes(e?.status);
  const temporaryError=e=>!e?.status||[408,409,425,429].includes(e.status)||e.status>=500;
  function storedAuthBlock(){
    if(directAdmin)return null;
    let raw;try{raw=localStorage.getItem(AUTH_BLOCK);}catch{raw=sessionGet(AUTH_BLOCK);}
    try{const x=JSON.parse(raw||'null');return x&&x.revision===authRevision?{reason:safeReason(x.reason),ref:safeRef(x.ref),known:!!x.known}:null}catch{return null}
  }
  let farmerAuthBlock=storedAuthBlock(), recoveryTimer=null, recoveryAttempts=0, farmerAuthEpoch=0;
  function resetRecovery(){if(recoveryTimer!==null)clearTimeout(recoveryTimer);recoveryTimer=null;recoveryAttempts=0}
  function clearAuthBlock(){if(farmerAuthBlock){farmerAuthBlock=null;localSet(AUTH_BLOCK,'');sessionRemove(AUTH_BLOCK)}}
  const canAutoRecover=()=>!farmerAuthBlock||(farmerAuthBlock.known&&recoverableReasons.has(farmerAuthBlock.reason));
  function scheduleRecovery(){
    if(recoveryTimer!==null||recoveryAttempts>=3||farmerSignedOut||!canAutoRecover()||document.hidden||navigator.onLine===false)return;
    const delay=[3000,10000,30000][recoveryAttempts++];
    recoveryTimer=setTimeout(()=>{recoveryTimer=null;if(farmerSignedOut||!canAutoRecover()||document.hidden||navigator.onLine===false||root.querySelector('#farmerInviteInput')?.value)return;invalidateFarmerReads();void loadRole(false)},delay);
    recoveryTimer?.unref?.();
  }
  function farmerSessionUnavailable(){return farmerSignedOut||!!farmerAuthBlock}

  let lastResumeRefresh=Date.now(), farmerRefreshPending=false, farmerRefreshPromise=null, farmerRecovery=false, farmerLoadPromise=null, farmerSignedOut=authRevision.startsWith('logout:');
  if(role==='farmer'&&!demo&&authRevision&&sessionGet(AUTH_CHANGE)!==authRevision){
    state.token=null;sessionRemove('dairyai-farmer-token');sessionRemove(OFFLINE_SESSION_KEY);sessionRemove(AUTH_BLOCK);
    sessionSet(AUTH_CHANGE,authRevision);
  }
  if((farmerSignedOut||farmerAuthBlock)&&role==='farmer'&&!demo){state.token=null;sessionRemove('dairyai-farmer-token')}
  function checkFarmerAuthChange(){
    if(directAdmin)return false;
    if(role!=='farmer'||demo)return false;
    const latest=readAuthMarker();
    if(latest===null||latest===authRevision)return false;
    // Only a marker crosses tabs, never a bearer token. Reload into the shared
    // HttpOnly cookie session; stale account data must not survive the handoff.
    farmerSignedOut=true;resetRecovery();invalidateFarmerReads();state.token=null;state.session=null;
    sessionRemove('dairyai-farmer-token');sessionRemove(OFFLINE_SESSION_KEY);sessionRemove(AUTH_BLOCK);
    sessionSet(AUTH_CHANGE,latest);authRevision=latest;
    root.innerHTML='';location.reload();return true;
  }
  window.addEventListener('storage',event=>{
    if(event.key===AUTH_CHANGE){checkFarmerAuthChange();return}
    if(role!=='farmer'||demo||farmerSignedOut||event.key!==AUTH_BLOCK||checkFarmerAuthChange())return;
    const blocked=storedAuthBlock();
    if(blocked){farmerAuthBlock=blocked;sessionSet(AUTH_BLOCK,JSON.stringify({...blocked,revision:authRevision}));resetRecovery();clearFarmerSession(false);loginPage(blocked.known)}
    else if(farmerAuthBlock?.known&&canAutoRecover()&&navigator.onLine!==false){resetRecovery();void loadRole(false);}
  });
  window.addEventListener('focus',()=>checkFarmerAuthChange());
  function clearFarmerSession(purge=true){
    farmerAuthEpoch++;farmerPricing?.clear();rateKind='';rateRow=rateCol=0;
    // Cold starts may not have loaded the identity yet. Use the saved scope
    // only for deleting its own records; never read/display it after denial.
    if(purge&&!validFarmerSession(state.session))state.session=readFarmerOfflineSession();
    const scope=farmerOfflineScope();
    if(purge&&scope&&window.DairyAIFarmerOffline)void window.DairyAIFarmerOffline.clearScope(scope).catch(()=>{});
    invalidateFarmerReads();state.token=null;state.session=null;
    sessionRemove('dairyai-farmer-token');
    if(purge){sessionRemove(OFFLINE_SESSION_KEY);try{localStorage.removeItem(OFFLINE_SESSION_KEY)}catch{}}
    state.loadedRange=null;
    billHistory=null;selectedBillKey='';historyChecked=0;
    state.farmerInboxLoaded=false;state.notifications=[];state.broadcasts=[];state.rows=[];
    state.finalizedBills=[];state.profile=null;state.finance=null;state.summary=null;state.currentTermSummary=null;state.farmerTrail=[];window.DairyAINavigationMotion?.reset(root);state.annual=null;state.advanceSummary=null;state.benchmark=null;
    state.todayRows=null;state.seenIds.clear();state.error='';state.message='';
    if(typeof pushMessageUnsubscribe==='function')try{pushMessageUnsubscribe()}catch{}
    pushMessageUnsubscribe=null;pushLastRegisteredAt=0;
  }
  function expireFarmerSession(error, retryHandoff=false){
    if(directAdmin){sessionRemove('dairyai-farmer-token');window.close();location.replace('/platform-admin/');return;}
    if(farmerSignedOut||checkFarmerAuthChange())return;
    const reason=safeReason(error?.reason),known=!!(state.token||validFarmerSession(state.session)||readFarmerOfflineSession()||farmerAuthBlock?.known||authRevision.startsWith('activation:')||retryHandoff);
    // An authoritative rejection hides all account data, even after an offline
    // relaunch. Missing cookies / old-server denials retain the scoped snapshot
    // for a later verified recovery, not for display.
    const retrying=farmerAuthBlock?.known&&recoverableReasons.has(farmerAuthBlock.reason)&&recoverableReasons.has(reason);
    farmerAuthBlock={reason,ref:safeRef(error?.ref),known};
    const blockRecord=JSON.stringify({...farmerAuthBlock,revision:authRevision});
    localSet(AUTH_BLOCK,blockRecord);sessionSet(AUTH_BLOCK,blockRecord);
    if(!retrying)resetRecovery();clearFarmerSession(deniedReasons.has(reason));
    loginPage(known,error);
  }
  window.addEventListener('online',()=>{if(role==='farmer'&&!farmerSignedOut&&(state.token||state.session||farmerRecovery)){resetRecovery();farmerRefreshPending=true;if(!document.hidden){farmerRefreshPending=false;lastResumeRefresh=Date.now();invalidateFarmerReads();void loadRole(false)}}});
  async function refreshFarmerToken(){
    if(directAdmin)throw Object.assign(new Error('Admin login expired'),{status:401});
    if(farmerSignedOut)throw Object.assign(new Error('Sign in required'),{status:401});
    if(farmerRefreshPromise)return farmerRefreshPromise;
    const refresh=async()=>{
      const refreshRequest=path=>fetch(path,{method:'POST',credentials:'same-origin',cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(20000)});
      let response=await refreshRequest('/api/v3/onboarding/session/refresh');
      const primary=response, reason=primary.headers?.get('x-farmer-session-reason');
      // Only migrate a legacy PIN credential when the current credential is
      // absent/unknown (or the old backend does not yet emit reason codes).
      // A revoked/expired/disabled current credential must never be revived.
      if(response.status===401&&(!reason||['missing_cookie','unknown_cookie'].includes(reason))){
        response=await refreshRequest('/api/auth/device-session/farmer/passwordless');
        if(isAuthError(response))response=primary;
      }
      if(!response.ok){const error=new Error('Session refresh failed');error.status=response.status;error.stage='refresh';error.reason=response.headers?.get('x-farmer-session-reason');error.ref=response.headers?.get('x-request-id');throw error;}
      const refreshed=await response.json();if(farmerSignedOut||authMarkerChanged())throw Object.assign(new Error('Session changed'),{status:401});
      if(!refreshed.access_token||refreshed.role!=='FARMER')throw new Error('Invalid session response');
      const expected=validFarmerSession(state.session)?state.session:readFarmerOfflineSession();
      if(expected){
        let identity=refreshed.identity;
        if(!identity){
          // Older backends do not send identity in the refresh response.
          // Check with the new bearer before assigning it or replaying a write.
          const verified=await fetch('/api/v3/me',{headers:{Authorization:'Bearer '+refreshed.access_token},cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(20000)});
          if(!verified.ok)throw Object.assign(new Error('Account verification failed'),{status:verified.status,ref:verified.headers?.get('x-request-id')});
          identity=await verified.json();
        }
        if(!validFarmerSession(identity))throw new Error('Invalid identity response');
        if(!sameFarmer(expected,identity))throw Object.assign(new Error('Session changed'),{status:401,reason:'identity_changed',ref:response.headers?.get('x-request-id')});
      }
      if(farmerSignedOut||authMarkerChanged())throw Object.assign(new Error('Session changed'),{status:401});
      state.token=refreshed.access_token;sessionSet('dairyai-farmer-token',state.token);
      return state.token;
    };
    farmerRefreshPromise=(navigator.locks?.request ? navigator.locks.request('dairyai-farmer-refresh',refresh) : refresh()).finally(()=>{farmerRefreshPromise=null});
    return farmerRefreshPromise;
  }
  let farmerWritesInFlight=0;
  async function api(path, method='GET', body){
    if(method==='GET')return apiImpl(path,method,body);
    farmerWritesInFlight++;try{return await apiImpl(path,method,body);}finally{farmerWritesInFlight--;}
  }
  async function apiImpl(path, method='GET', body){
    if(directAdmin){try{return await requestApi(path,method,body)}catch(err){if(isAuthError(err))expireFarmerSession(err);throw err}}
    if(method!=='GET'&&navigator.onLine===false)throw new Error('ही कृती करण्यासाठी इंटरनेट जोडणी आवश्यक आहे.');
    if(role!=='farmer')return requestApi(path,method,body);
    if(method!=='GET'){
      if(farmerSessionUnavailable()||state.offlineDataUsed)throw new Error('इंटरनेट जोडल्यावर पुन्हा प्रयत्न करा.');
      try{return await requestApi(path,method,body)}
      catch(error){
        // Retry authentication failure only, never an ambiguous failed write.
        if(error.status!==401||farmerSessionUnavailable())throw error;
        try{await refreshFarmerToken()}catch(refreshError){
          if(isAuthError(refreshError))expireFarmerSession(refreshError);
          throw refreshError;
        }
        return requestApi(path,method,body);
      }
    }
    if(path==='/api/v3/me')return requestApi(path,method,body);
    if(farmerSessionUnavailable())throw Object.assign(new Error('Account verification required'),{status:401});
    const pendingKey=state.token+'|'+path;let key=pendingKey;const hit=readCache.get(key);
    const online=navigator.onLine!==false&&!state.offlineDataUsed&&!farmerAuthBlock;
    if(hit&&(hit.until>Date.now()||!online)){if(!online)state.offlineDataUsed=true;return hit.value}
    if(readPending.has(key))return readPending.get(key);
    if(online&&cacheGeneration===0&&path.startsWith('/api/v3/farmer/dashboard?')){const scope=farmerOfflineScope();const saved=await window.DairyAIFarmerOffline?.getFresh(scope,path,60000).catch(()=>undefined);if(saved!==undefined)return saved;}
    if(!online){const saved=await persistentFarmerRead(path);if(saved!==undefined){state.offlineDataUsed=true;readCache.set(key,{value:saved,until:0});return saved}throw new Error('या फोनवर ही माहिती जतन केलेली नाही. इंटरनेट जोडल्यावर पुन्हा उघडा.');}
    const generation=cacheGeneration;
    const task=requestApi(path,method,body).then(async value=>{
      if(generation===cacheGeneration){
        if(readCache.size>=80)readCache.delete(readCache.keys().next().value);
        const ttl=path.startsWith('/api/v3/farmer/bills?')&&value.bills?.length?600000:60000;
        readCache.set(key,{value,until:Date.now()+ttl});
        const scope=farmerOfflineScope();if(scope&&window.DairyAIFarmerOffline)await window.DairyAIFarmerOffline.put(scope,path,value).catch(()=>{});
      }return value;
    }).catch(async error=>{
      if(error.status===401&&navigator.onLine!==false&&!farmerSessionUnavailable()){
        // Separate session refresh from the original resource retry: a resource
        // may be forbidden even though the account is still fully signed in.
        let renewed=false;
        try{await refreshFarmerToken();renewed=true}
        catch(refreshError){
          if(isAuthError(refreshError)){expireFarmerSession(refreshError);throw refreshError}
          error=refreshError;
        }
        if(renewed){
          key=state.token+'|'+path;
          try{const value=await requestApi(path,method,body);if(generation===cacheGeneration){readCache.set(key,{value,until:Date.now()+60000});const scope=farmerOfflineScope();if(scope&&window.DairyAIFarmerOffline)await window.DairyAIFarmerOffline.put(scope,path,value).catch(()=>{})}return value}
          catch(retryError){error=retryError}
        }
      }
      if(isAuthError(error)||error.status===404||farmerSessionUnavailable())throw error;
      if(temporaryError(error))scheduleRecovery();
      const saved=await persistentFarmerRead(path);
      if(saved!==undefined){state.offlineDataUsed=true;readCache.set(key,{value:saved,until:0});return saved;}
      throw error;
    }).finally(()=>{if(readPending.get(pendingKey)===task)readPending.delete(pendingKey)});
    readPending.set(pendingKey,task);return task;
  }
  async function requestApi(path, method='GET', body){
    const r=await fetch(path,{method,headers:{'Authorization':'Bearer '+state.token,...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined,...(role==='farmer'&&method==='GET'?{cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(30000)}:{})});
    let out;try{out=await r.json()}catch{out={detail:`HTTP ${r.status}`}}
    if(!r.ok){const rid=r.headers.get('x-request-id'),error=new Error((typeof out.detail==='string'?out.detail:JSON.stringify(out.detail||r.status))+(rid?' · Ref '+rid:''));error.status=r.status;error.stage=path.split('?')[0];error.ref=rid;throw error;}
    return out;
  }
  const fName=id=>state.farmers.find(x=>x.id===id)?.name||`Farmer #${id}`;
  const fCode=id=>state.farmers.find(x=>x.id===id)?.code||String(id);
  const header=(label,sub)=>`<div class="top"><div class="logo"><img class="dairy-brand dairy-login-logo" src="/icons/brand.svg" width="40" height="40" alt=""><span>DairyAI</span></div><div class="row">${demo?'<span class="demo">DEMO · fictional data</span>':''}<span class="role">${esc(label)}</span></div></div><div class="intro"><div><h1>${esc(sub)}</h1><p>${role==='collector'?'दूध संकलन · कमी क्लिक्स, जलद नोंद':role==='owner'?'प्रत्येक शेतकऱ्याची स्वतंत्र FAT/SNF तपासणी':'तुमचे दूध, तुमची कमाई आणि पावत्या'}</p></div><div class="status"><span class="dot"></span>${demo?'Preview mode':'Backend connected'}</div></div>`;
  const shell=(label,title,content)=>`<div class="page">${header(label,title)}${state.error?`<div class="alert error" role="alert">${esc(state.error)}</div>`:''}${state.message?`<div class="alert success" role="status">${esc(state.message)}</div>`:''}${content}<div class="footer">DairyAI V3 · ${demo?'Prototype — no database changes':'Pilot integration — no offline queue yet'} · <a class="link" href="collector.html${demo?'?demo=1':''}">Collector</a> · <a class="link" href="owner.html${demo?'?demo=1':''}">Owner</a> · <a class="link" href="farmer.html${demo?'?demo=1':''}">Farmer</a></div><div class="mobile-foot"><span>☰&nbsp; ${role==='collector'?'संकलन':role==='owner'?'तपासणी':'माझे दूध'}</span><span>◉&nbsp; ${role==='collector'?'नोंदी':role==='owner'?'दैनिक काम':'बिल'}</span><span>⚙&nbsp; सेटिंग</span></div></div>`;
  function collectorPage(){
    const recent=state.rows.filter(r=>r.farmer_id===Number(state.farmerId)).slice(0,6);
    const fopts=state.farmers.map(f=>`<option value="${f.id}" ${Number(state.farmerId)===f.id?'selected':''}>${esc(f.code)} · ${esc(f.name)}</option>`).join('');
    const markup=`<div class="layout"><section class="panel"><div class="row"><h2>नवीन दूध नोंद</h2><span class="pill">${state.shift==='morning'?'☀ सकाळ':'☾ संध्याकाळ'}</span></div><p class="sub">संकलन तारीख ${esc(today())}</p><form id="collectionForm"><div class="field"><label>शेतकरी निवडा</label><input id="searchFarmer" placeholder="नाव किंवा शेतकरी क्रमांक शोधा" autocomplete="off"><select id="farmerId" required>${fopts}</select></div><div class="field"><label>संकलन वेळ</label><div class="toggle"><button type="button" data-shift="morning" class="${state.shift==='morning'?'on':''}">☀ सकाळ</button><button type="button" data-shift="evening" class="${state.shift==='evening'?'on':''}">☾ संध्याकाळ</button></div></div><div class="field biginput"><label>दूध (लिटर)</label><input name="quantity" type="number" min="0.001"  step="0.001" required inputmode="decimal"></div><div class="field"><label>दुधाचा प्रकार</label><select name="milk_type"><option value="cow">गाय</option><option value="buffalo">म्हैस</option></select></div><button class="primary" type="submit">✓ &nbsp; दूध नोंदवा</button></form><div class="alert">${demo?'Demo mode: saving is disabled.':'Online-only pilot: if disconnected, do not assume the entry was saved.'}</div></section><section class="panel"><div class="row"><h2>गेल्या ३ दिवसांच्या नोंदी</h2><span class="pill">Live history</span></div><p class="sub">शेतकऱ्याची अलीकडील सकाळ व संध्याकाळ नोंद</p>${recent.length?recent.map(r=>`<div class="entry"><div class="row"><div><strong>${r.shift==='morning'?'☀ सकाळ':'☾ संध्याकाळ'} · ${esc(r.collection_date)}</strong><div class="small">${r.status==='PRICED'?'FAT '+esc(DairyAIBillLayout.compact(r.fat,true))+' · SNF '+esc(DairyAIBillLayout.compact(r.snf,true)):'FAT / SNF तपासणी बाकी'}</div></div><div style="text-align:right"><strong>${esc(r.litres)} L</strong><div class="small">${r.amount!==null?currency(r.amount):'Pending'}</div></div></div></div>`).join(''):'<p class="small">अजून नोंदी उपलब्ध नाहीत.</p>'}<div class="sep"></div><div class="row"><span class="small">मागील ३ दिवसांचा तपशील</span><button class="ghost" id="refresh">↻ Refresh</button></div></section></div>`;
    root.innerHTML=shell('Milk Collector','दूध संकलन',markup);
    root.querySelectorAll('[data-shift]').forEach(b=>b.onclick=()=>{state.shift=b.dataset.shift;collectorPage()});
    root.querySelector('#farmerId').onchange=async e=>{state.farmerId=Number(e.target.value); await refreshRecent()};
    root.querySelector('#searchFarmer').oninput=async e=>{
      const text=e.target.value.trim();if(demo){const list=sampleFarmers.filter(f=>(f.name+f.code).includes(text));refreshFarmerOptions(list);return}
      if(text.length<2)return;
      try{const data=await api(`/api/v3/farmers?q=${encodeURIComponent(text)}&limit=30`);state.farmers=data.farmers;refreshFarmerOptions(data.farmers)}catch(err){showError(err)}
    };
    root.querySelector('#refresh').onclick=refreshRecent;
    root.querySelector('#collectionForm').onsubmit=async e=>{
      e.preventDefault();if(demo){state.message='Preview only — no milk saved';collectorPage();return}
      const form=new FormData(e.target);const btn=e.target.querySelector('button[type=submit]');btn.disabled=true;
      try{await api('/api/v3/collections','POST',{
        farmer_id:Number(root.querySelector('#farmerId').value),collection_date:dateOffset(0),
        shift:state.shift,milk_type:form.get('milk_type'),quantity_litres:String(form.get('quantity')),
        client_request_id:uuid(),
      });state.message='दूध नोंद यशस्वी · Farmer notification saved';state.error='';await refreshRecent()}
      catch(err){showError(err)}finally{btn.disabled=false}
    };
  }
  function refreshFarmerOptions(list){const el=root.querySelector('#farmerId');if(!el)return;el.innerHTML=list.map(f=>`<option value="${f.id}">${esc(f.code)} · ${esc(f.name)}</option>`).join('');if(list.length){state.farmerId=list[0].id;refreshRecent()}}
  async function refreshRecent(){if(!demo){try{const rows=await api(`/api/v3/recent/${state.farmerId}?days=3`);state.rows=rows.rows;state.error=''}catch(err){showError(err);return}}collectorPage()}
  function ownerPage(){
    const todayRows=state.rows.filter(r=>r.collection_date===dateOffset(0));
    const pending=state.pending||[];
    const litre=Number(state.daySummary?.litres||0);
    const amount=Number(state.daySummary?.confirmed_amount||0);
    const pendingCount=Number(state.daySummary?.pending_quality||0);
    const quality=pending.map(r=>`<div class="quality-entry" data-row="${r.id}"><div><strong>${esc(fCode(r.farmer_id))} · ${esc(fName(r.farmer_id))}</strong><div class="statusline">${r.shift==='morning'?'☀ सकाळ':'☾ संध्याकाळ'} · ${esc(r.litres)} L</div></div><div class="score"><div><label>FAT</label><input data-fat="${r.id}" type="number" min="0.1" max="15" step="0.1" inputmode="decimal"></div><div><label>SNF</label><input data-snf="${r.id}" type="number" min="0.1" max="20" step="0.1" inputmode="decimal"></div></div><button class="ghost" data-test="${r.id}">✓ Save</button></div>`).join('');
    const markup=`<div class="cards"><div class="stat"><span class="label">आजचे एकूण दूध</span><div class="metric">${metricValue(litre)} <em>L</em></div><span class="small">सकाळ + संध्याकाळ</span></div><div class="stat"><span class="label">FAT/SNF बाकी</span><div class="metric">${pendingCount}</div><span class="small">Individual tests pending</span></div><div class="stat"><span class="label">पुष्टी झालेली कमाई</span><div class="metric">${currency(amount)}</div><span class="small">Approved quality only</span></div></div><div class="layout"><section class="panel"><div class="row"><h2>FAT / SNF तपासणी</h2><a class="link" href="farmers.html">♧ शेतकरी नोंदवही</a><span class="pill pending">${pendingCount} Pending</span></div><p class="sub">प्रत्येक संकलनासाठी स्वतंत्र तपासणी आणि दर गणना · ↑ ↓ ← → सेल बदला · Enter जतन</p>${quality||'<p class="small">सर्व नोंदी तपासल्या गेल्या आहेत.</p>'}${state.pendingCursor?'<div class="sep"></div><button class="ghost" id="morePending">Show more pending ↓</button>':''}</section><section class="panel"><div class="row"><h2>आजच्या नोंदी</h2><button class="ghost" id="refresh">↻</button></div><p class="sub">Milk collection overview</p>${todayRows.map(r=>`<div class="entry"><div class="row"><div><strong>${esc(fName(r.farmer_id))}</strong><div class="small">${r.shift==='morning'?'☀ सकाळ':'☾ संध्याकाळ'} · ${esc(r.litres)} L</div></div><div style="text-align:right">${r.amount!==null?`<strong class="money">${currency(r.amount)}</strong>`:'<span class="pill pending">Testing pending</span>'}${r.fat?`<div class="small">${esc(r.fat)} FAT · ${esc(r.snf)} SNF</div>`:''}</div></div></div>`).join('')||'<p class="small">आज नोंद नाही.</p>'}<div class="sep"></div><div class="row"><span class="small">Current term and billing</span><a class="link" href="../index.html">Open main DairyAI ↗</a></div></section></div>`;
    root.innerHTML=shell('Dairy Owner / Tester','आजचे दूध व तपासणी',markup);
    root.querySelector('#refresh').onclick=loadRole;
    const more=root.querySelector('#morePending');if(more)more.onclick=async()=>{
      if(demo)return;
      try{const r=await api(`/api/v3/quality/pending?collection_date=${dateOffset(0)}&limit=40&cursor=${state.pendingCursor}`);
          state.pending=[...state.pending,...r.rows];state.pendingCursor=r.next_cursor;ownerPage()}
      catch(err){showError(err)}
    };
    root.querySelectorAll('[data-test]').forEach(b=>b.onclick=async()=>{
      if(demo){state.message='Demo only — no test saved';ownerPage();return}
      const id=b.dataset.test, fat=root.querySelector(`[data-fat="${id}"]`).value,snf=root.querySelector(`[data-snf="${id}"]`).value;
      if(!fat||!snf){state.error='FAT आणि SNF दोन्ही आवश्यक आहेत';ownerPage();return}
      b.disabled=true;
      try{await api(`/api/v3/collections/${id}/quality`,'POST',{fat,snf});state.message='गुणवत्ता तपासली व कमाई मोजली';state.error='';await loadRole()}
      catch(err){showError(err)}finally{b.disabled=false}
    });
  }
  function printStatement(){
    const rows=state.rows||[], profile=state.profile||{}, litre=rows.reduce((a,r)=>a+Number(r.litres||0),0), earnings=rows.reduce((a,r)=>a+Number(r.amount||0),0);
    const wrapper=document.createElement('section');wrapper.className='print-statement';wrapper.id='printStatementContainer';
    wrapper.innerHTML=`<h1>DairyAI · दूध संकलन अहवाल</h1><p>शेतकरी: ${esc(profile.name||'—')} · रोल: ${esc(profile.code||'—')}</p><p>${esc(state.start)} ते ${esc(state.end)}</p><p><strong>हा तात्पुरता दूध कमाई अहवाल आहे; अंतिम बिल नाही.</strong></p><table><thead><tr><th>तारीख</th><th>वेळ</th><th>लिटर</th><th>FAT</th><th>SNF</th><th>रक्कम</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${esc(r.collection_date)}</td><td>${r.shift==='morning'?'सकाळ':'संध्याकाळ'}</td><td>${esc(r.litres)}</td><td>${esc(r.fat||'—')}</td><td>${esc(r.snf||'—')}</td><td>${r.amount===null?'बाकी':currency(r.amount)}</td></tr>`).join('')}</tbody></table><p>एकूण दूध: ${metricValue(litre)} L · तपासलेली कमाई: ${currency(earnings)}</p>`;
    document.getElementById('printStatementContainer')?.remove();document.body.appendChild(wrapper);document.body.classList.add('printing-statement');
    const clean=()=>{document.body.classList.remove('printing-statement');wrapper.remove();window.removeEventListener('afterprint',clean)};
    window.addEventListener('afterprint',clean);window.print();
  }
  // Mobile-first farmer home. Three primary tabs and detail screens; moving
  // between them never fires a SQL/API request. Messages are fetched on demand.
  const v498Amount=value=>value==null?'—':currency(value);
  const v498Litres=value=>value==null?'—':new Intl.NumberFormat('en-IN',{maximumFractionDigits:3}).format(Number(value))+' लि.';
  function v498AnnualMarkup(a){
    return `<div class="v498-annual-grid"><div><small>दुधाची कमाई</small><strong>${v498Amount(a?.milk_earnings)}</strong><small>कपातीपूर्वीची कमाई</small></div><div><small>एकूण दूध</small><strong>${v498Litres(a?.litres)}</strong></div></div>`;
  }
  function v498AnamatMarkup(a){
    return `<div class="v498-annual-grid"><div><small>पात्र दूध</small><strong>${v498Litres(a?.anamat_eligible_litres)}</strong></div><div><small>जमा अनामत</small><strong>${v498Amount(a?.anamat_deposited)}</strong></div></div><small class="farmer-helper">अंतिम बिलांतील जमा · चालू बिलाचा अंदाज वगळून</small>`;
  }
  function v498AdvanceMarkup(a){
    return `<h2>एकूण बाकी अॅडव्हान्स</h2><p class="farmer-account-balance">${v498Amount(a?.outstanding)}</p><div class="v498-advance-totals"><span>आजपर्यंत घेतले ${v498Amount(a?.principal)}</span><span>परतफेड ${v498Amount(a?.repaid)}</span></div>`;
  }
  function v498AdvanceRows(a){
    if(Array.isArray(a.transactions))return a.transactions.map(x=>`<div class="v500-farmer-transaction ${x.kind==='issue'?'given':'repaid'}"><span class="v500-farmer-symbol" aria-hidden="true">${x.kind==='issue'?'↗':'↙'}</span><div><b>${x.kind==='issue'?'अॅडव्हान्स घेतली':x.kind==='bill'?'बिलातून परतफेड':'परतफेड जमा'}</b><small>${esc(displayDate(x.date))}</small></div><div><strong>${x.kind==='issue'?'+':'−'}${currency(x.amount)}</strong><small>बाकी ${currency(x.balance)}</small></div></div>`).join('')||'<p class="farmer-helper">अॅडव्हान्स नोंदी नाहीत.</p>';
    return (a.advances||[]).map(x=>`<details class="v498-advance-item"><summary><span><strong>${esc(displayDate(x.date))}</strong><small>${Number(x.outstanding)===0?'पूर्ण परतफेड':'अॅडव्हान्स'}</small></span><span><strong>${currency(x.principal)}</strong><small>बाकी ${currency(x.outstanding)} ›</small></span></summary><div class="v498-advance-detail"><div>मूळ रक्कम परतफेड <b>${currency(x.repaid)}</b></div><div>ठरलेला हप्ता <b>${currency(x.installment)}</b></div>${(x.repayments||[]).map(r=>`<div><span>${esc(periodLabel(r.start,r.end))}<small>व्याज ${currency(r.interest)}</small></span><b>${currency(r.principal)}</b></div>`).join('')}<div>उरलेली मूळ रक्कम <b>${currency(x.outstanding)}</b></div></div></details>`).join('')||'<p class="farmer-helper">अॅडव्हान्स नोंदी नाहीत.</p>';
  }
  async function v498LoadAdvance(){
    const host=root.querySelector('#v498AdvanceHistory'),summary=root.querySelector('#v498AdvanceSummary');
    if(!host||host.dataset.loading==='1')return;
    host.dataset.loading='1';host.textContent='अॅडव्हान्स इतिहास लोड होत आहे…';const epoch=farmerAuthEpoch;
    try{
      const a=demo?{principal:'20000',outstanding:'14000',repaid:'6000',advances:[{date:'2026-12-24',principal:'8000',outstanding:'8000',repaid:'0',installment:'1000',repayments:[]},{date:'2026-10-04',principal:'12000',outstanding:'6000',repaid:'6000',installment:'3000',repayments:[{start:'2026-10-21',end:'2026-10-31',principal:'3000',interest:'120'}]}]}:await api('/api/v3/farmer/advance-history');
      if(!host.isConnected||epoch!==farmerAuthEpoch||farmerSessionUnavailable())return;
      state.advanceSummary=a;for(const [key,label] of [['outstanding',''],['principal','घेतले '],['repaid','परतफेड ']]){const item=root.querySelector('[data-v527-advance="'+key+'"]');if(item)item.textContent=label+v498Amount(a[key]);}summary.innerHTML=v498AdvanceMarkup(a);host.innerHTML=v498AdvanceRows(a)+(Array.isArray(a.transactions)&&a.advances?.length?'<details class="v527-advance-breakdown"><summary>अॅडव्हान्सनुसार हप्ता व बाकी</summary>'+v498AdvanceRows({...a,transactions:null})+'</details>':'');
      if(state.offlineDataUsed)host.insertAdjacentHTML('afterbegin','<p class="farmer-helper">फोनवर जतन केलेली माहिती</p>');
    }catch(error){if(host.isConnected&&epoch===farmerAuthEpoch){host.innerHTML='<p class="farmer-helper">इतिहास उपलब्ध नाही. <button class="farmer-inline-link" type="button">पुन्हा प्रयत्न करा</button></p>';host.querySelector('button').onclick=v498LoadAdvance;}}
    finally{delete host.dataset.loading;}
  }
  async function v498SelectYear(year, control){
    const d=root.querySelector('#v498AnamatValues'),epoch=farmerAuthEpoch;
    if(!d)return;const seq=(control._v498seq||0)+1;control._v498seq=seq;d.textContent='लोड होत आहे…';
    try{const data=Number(year)===state.annual?.year?state.annual:demo?null:await api('/api/v3/farmer/year-summary?year='+encodeURIComponent(year));
      if(!d.isConnected||epoch!==farmerAuthEpoch||control._v498seq!==seq)return;
      d.innerHTML=v498AnamatMarkup(data);
      if(state.offlineDataUsed)d.insertAdjacentHTML('beforeend','<small>फोनवर जतन केलेली माहिती</small>');
    }catch(error){if(d.isConnected&&epoch===farmerAuthEpoch&&control._v498seq===seq)d.innerHTML=v498AnamatMarkup(null);}

  }
  function farmerPage(){
    const p=state.profile||{}, rows=state.rows||[], summary=state.summary||{};
    try{state.seenIds=new Set(JSON.parse(localStorage.getItem('dairyai-read-notes-'+(state.farmerId||'unknown'))||'[]').map(id=>/^\d+$/.test(String(id))?'n-'+id:id))}catch(_e){state.seenIds=new Set()}
    const todayIso=dateOffset(0), todayRows=(state.todayRows||rows).filter(r=>r.collection_date===todayIso);
    const totalLitres=Number(summary.litres??rows.reduce((a,r)=>a+Number(r.litres||0),0));
    const totalMilk=Number(summary.milk_earnings??rows.reduce((a,r)=>a+Number(r.amount||0),0));
        const isFinal=state.finance?.status==='FINALIZED' && !!state.finance.bill;
    const bill=isFinal?state.finance.bill:null;
    const category=({COW1:'गाय',COW2:'गाय',BUFFALO:'म्हैस'})[p.milk_category]||'—';
    const welcome=new URLSearchParams(location.search).has('welcome');
    if(new URLSearchParams(location.search).has('inbox')){state.farmerTab='messages';history.replaceState(null,'',location.pathname)}
    if(welcome)history.replaceState(null,'',location.pathname);
    const values=(items)=>items.map(r=>`<article class="farmer-milk-row ${r.corrected?'v386-corrected':''}">
      <div class="farmer-row-symbol" aria-hidden="true">${farmerIcon(r.shift==='morning'?'sun':'moon')}</div>
      <div class="farmer-row-text"><strong>${r.shift==='morning'?'सकाळ':'संध्याकाळ'} · ${esc(r.collection_date)}${r.corrected?' · दुरुस्ती':''}</strong>
      <small>${metricValue(r.litres)} लि. ${r.fat==null?'· फॅट / एस.एन.एफ. तपासणी बाकी':`· फॅट ${esc(metricValue(r.fat))} · एस.एन.एफ. ${esc(metricValue(r.snf))}`}</small></div>
      <div class="farmer-row-money"><strong>${r.amount==null?'प्रलंबित':currency(r.amount)}</strong>${r.rate!=null?`<small>${currency(r.rate)}/लि.</small>`:''}${Number(r.anamat_due)>0?`<small>अनामत कपात −${currency(r.anamat_due)}</small>`:''}${r.milk_net_estimate!=null&&Number(r.anamat_due)>0?`<small>निव्वळ दूध ${currency(r.milk_net_estimate)}</small>`:''}</div>
    </article>`).join('')||'<div class="farmer-empty">या कालावधीत दूध नोंदी नाहीत.</div>';
    const cachedMessage=state.offlineDataUsed?'<p class="farmer-notice" role="status">जतन केलेली माहिती · इंटरनेट मिळाल्यावर अद्ययावत होईल. <button type="button" class="farmer-inline-link" id="farmerRetryData">पुन्हा प्रयत्न करा</button></p>':'';
    const alertMessage=state.error?`<p class="farmer-notice error" role="alert">${esc(state.error)}</p>`:'';
    const messageMessage=state.message?`<p class="farmer-notice success" role="status">${esc(state.message)}</p>`:'';
    const billPayable=Number(bill?.final_payable??bill?.payable??0);
    const summaryCard=`<section class="farmer-hero" aria-label="दूध कमाईचा सारांश">
       <div class="farmer-hero-heading"><span>${isFinal?('तुम्हाला मिळणारी रक्कम'):'या कालावधीतील दूध कमाई'}</span><span class="farmer-hero-icon">₹</span></div>
       <div class="farmer-hero-amount">${currency(isFinal?Math.max(0,billPayable):totalMilk)}</div>
       <p>${esc(state.start)} ते ${esc(state.end)}</p><p>${isFinal?'अंतिम बिल':'अंतिम देय रक्कम नाही'}</p>
      </section>`;
    const advanceOutstanding=state.advanceSummary?.outstanding!=null?Number(state.advanceSummary.outstanding):null;
    const advanceDisplay=advanceOutstanding===null?'उपलब्ध नाही':currency(advanceOutstanding);
    const annual=state.annual, reference=state.benchmark, year=annual?.year||Number(todayIso.slice(0,4));
    const yearOptions=Array.from({length:Math.max(1,year-1999)},(_,i)=>year-i).map(y=>'<option>'+y+'</option>').join('');
    const term=billTerm(),candidate=state.currentTermSummary;
    const homeSummary=candidate?.start===term.start&&candidate?.end===term.end?candidate:state.start===term.start&&state.end===term.end?state.summary:null;
    const anamatEligible=Number(p.bachat_per_litre||0)>0||Number(annual?.anamat_eligible_litres||0)>0||Number(annual?.anamat_deposited||0)>0;
    const shiftCard=shift=>{const list=todayRows.filter(r=>r.shift===shift),pending=list.some(r=>r.amount==null);const quality=k=>{const valid=list.filter(r=>validMetric(r[k])&&Number(r.litres)>0),l=valid.reduce((a,r)=>a+Number(r.litres),0);return l?metricValue(valid.reduce((a,r)=>a+Number(r[k])*Number(r.litres),0)/l,1):'—'};return `<button type="button" class="farmer-shift" data-v528-shift="${shift}" data-go-tab="records" data-v527-today-shift="${shift}"><span>${farmerIcon(shift==='morning'?'sun':'moon')} ${shift==='morning'?'सकाळ':'संध्याकाळ'}</span><strong>${list.length?metricValue(list.reduce((a,r)=>a+Number(r.litres||0),0))+' लि.':'—'}</strong><small>FAT ${quality('fat')} · SNF ${quality('snf')}</small><small>${state.todayUnavailable?'माहिती उपलब्ध नाही':!list.length?'नोंद नाही':pending?'तपासणी बाकी':currency(list.reduce((a,r)=>a+Number(r.amount||0),0))}</small></button>`};
    root.innerHTML=`<div class="farmer-app"><header class="farmer-topbar">
       <button type="button" id="farmerBack" class="v527-farmer-back" aria-label="मागे" hidden>${farmerIcon("back")}</button><img class="farmer-mark dairy-brand" src="/icons/brand.svg" width="43" height="43" alt=""><div><div class="farmer-brand">माझी डेअरी</div></div><button type="button" class="farmer-profile-button" data-go-tab="profile" aria-label="खाते">${farmerIcon('profile')}</button>
       </header>
       <main class="farmer-content">
       ${cachedMessage}${alertMessage}${messageMessage}
       ${welcome?'<div class="farmer-welcome">✓ तुमचे खाते सुरू झाले आहे. आता दूध नोंदी येथे पाहू शकता.</div>':''}
       
       <section class="farmer-tab-panel" data-farmer-panel="home">
        ${!demo?window.DairyAIInstall?.entryMarkup?.()||'':''}<div class="farmer-greeting v498-greeting"><div><h1>नमस्कार, <span>${esc(p.name||'शेतकरी')}</span></h1><p>${esc(displayDate(todayIso))}</p></div></div>
        <div class="farmer-shifts">${shiftCard('morning')}${shiftCard('evening')}</div>
        <section class="farmer-hero v527-term"><div class="farmer-hero-heading"><strong>चालू टर्म · दूध हिशोब</strong><small>${esc(periodLabel(term.start,term.end))}</small></div>${v498AnnualMarkup(homeSummary)}</section>
        <button type="button" class="v498-rate-card v527-rate-card" data-v506-rate-summary data-go-tab="rates" aria-label="सध्याचे दूध दरपत्रक पहा">${v527RateCard(reference)}</button>
        <div class="v527-finance-grid">${anamatEligible?`<button type="button" class="v527-finance-card" data-go-tab="anamat"><span>${farmerIcon('receipt')} अनामत · ${year} <b>›</b></span>${v498AnamatMarkup(annual)}</button>`:''}
        <button type="button" class="v527-finance-card" data-go-tab="advance"><span>${farmerIcon('advance')} बाकी अॅडव्हान्स <b>›</b></span><strong data-v527-advance="outstanding">${advanceDisplay}</strong><small data-v527-advance="principal">घेतले ${v498Amount(state.advanceSummary?.principal)}</small><small data-v527-advance="repaid">परतफेड ${v498Amount(state.advanceSummary?.repaid)}</small></button></div>
        <div class="v527-home-links">
        <button type="button" class="farmer-menu-row" data-go-tab="records"><span>${farmerIcon('register-table')} दूध नोंदी पहा</span><span aria-hidden="true">›</span></button></div>
        <button type="button" class="farmer-trust-link" data-go-tab="benefits">पारदर्शक हिशोब, विश्वासाचे नाते <small>आपला संभाव्य फायदा मोजा ›</small></button>
       </section>
       <section class="farmer-tab-panel" data-farmer-panel="anamat" hidden><section class="farmer-section v498-anamat"><div class="farmer-section-head"><h2>अनामत · वर्षातील जमा</h2><select id="v498AnnualYear" aria-label="वर्ष">${yearOptions}</select></div><div id="v498AnamatValues">${v498AnamatMarkup(annual)}</div></section></section>
       <section class="farmer-tab-panel" data-farmer-panel="rates" hidden><section class="farmer-section"><h2>दूध दरपत्रक · ₹ / लि.</h2><div id="v506FarmerRates" aria-live="polite">दरपत्रक उघडत आहे…</div></section></section>
       <section class="farmer-tab-panel" data-farmer-panel="benefits" hidden><section class="farmer-section benefit-calculator" data-farmer-benefits></section></section>
       <section class="farmer-tab-panel" data-farmer-panel="records" hidden>
         ${summaryCard}<section class="farmer-section"><div class="farmer-section-head"><h2>दूध नोंदी</h2></div>
         <form class="farmer-range" id="farmerDateForm"><label>सुरुवात<input id="start" type="date" value="${esc(state.start)}" required></label>
         <label>शेवट<input id="end" type="date" value="${esc(state.end)}" required></label>
         <button class="farmer-action" type="submit">पाहा</button></form>
         <div class="farmer-term-stats"><span>एकूण ${metricValue(totalLitres)} लि.</span><b>${currency(totalMilk)} दूध कमाई</b></div>
         ${values(rows)}</section>
       </section>
       <section class="farmer-tab-panel" data-farmer-panel="bills" hidden>
         <section class="farmer-section farmer-bills-page" id="farmerBillSwipe" aria-label="माझी बिले"><div class="farmer-section-head v449-bill-identity"><strong id="farmerBillIdentity"></strong><button type="button" class="farmer-inline-link" id="farmerBillsPdf" disabled aria-label="बिल PDF डाउनलोड">↓ PDF</button></div><p id="billHistoryStatus" class="farmer-helper" role="status"></p><input type="hidden" id="billStart"><input type="hidden" id="billEnd"><div id="farmerBillResult" aria-live="polite"></div></section>

       </section>
       <section class="farmer-tab-panel" data-farmer-panel="advance" hidden>
         <section class="farmer-section farmer-advance-summary v498-advance-summary" id="v498AdvanceSummary">${v498AdvanceMarkup(state.advanceSummary||{outstanding:advanceOutstanding})}</section>
         <button type="button" class="farmer-action farmer-wide" data-go-tab="advance-form">+ नवीन अॅडव्हान्स अर्ज</button>
         <section class="farmer-section"><h2>अॅडव्हान्स इतिहास</h2><div id="v498AdvanceHistory"></div></section>
       </section>
       <section class="farmer-tab-panel" data-farmer-panel="advance-form" hidden>
         <section class="farmer-section"><h2>नवीन अॅडव्हान्स अर्ज</h2><p class="farmer-helper">बाकी अॅडव्हान्स: ${advanceDisplay}</p>
         <form id="farmerAdvanceForm"><label for="advanceAmount">आपल्याला किती रक्कम हवी आहे? (₹)</label><input type="number" id="advanceAmount" min="1" max="100000000" step="1" inputmode="numeric" required placeholder="रक्कम भरा">
         <div class="farmer-amount-options">${[1000,5000,10000].map(a=>`<button type="button" data-advance-amount="${a}">${currency(a)}</button>`).join('')}</div>
         <p class="farmer-helper">अर्ज PDF डाउनलोड करून सही करा व डेअरी मालकाकडे द्या. हा ऑनलाइन मंजुरीचा अर्ज नाही.</p><button type="submit" class="farmer-action farmer-wide" id="farmerAdvancePdf">अर्ज PDF डाउनलोड</button></form></section>
       </section>
       <section class="farmer-tab-panel" data-farmer-panel="messages" hidden>
         <section class="farmer-section"><div class="farmer-section-head"><h2>संदेश</h2><button class="farmer-inline-link" id="farmerRefreshInbox" type="button">↻ तपासा</button></div>
           <p id="farmerInboxError" class="farmer-notice error" hidden></p>
           <div id="farmerMessagesList" hidden></div><div id="farmerNoticesList">${noticeMarkup(state.notifications,state.broadcasts)}</div></section>
       </section>
       <section class="farmer-tab-panel" data-farmer-panel="profile" hidden>
         <section class="farmer-section"><h2>फोनवर सूचना</h2><p id="farmerPushStatus" class="farmer-helper" role="status">दूध नोंदीच्या सूचना आपोआप सुरू होतील. Android ची परवानगी एकदाच आवश्यक आहे.</p>
           <details class="farmer-push-diagnostics"><summary>सूचना तपासणी</summary><button type="button" id="farmerTestPush" class="farmer-inline-link" hidden>↗ चाचणी सूचना पाठवा</button><button type="button" id="farmerRefresh" class="farmer-inline-link">↻ माहिती अद्ययावत करा</button><button type="button" id="farmerCheckUpdate" class="farmer-inline-link">↻ अ‍ॅप अपडेट तपासा</button></details></section>
         <section class="farmer-section"><h2>माझी माहिती</h2><dl class="farmer-profile-grid">
           <div><dt>नाव</dt><dd>${esc(p.name||'—')}</dd></div><div><dt>रोल क्रमांक</dt><dd>${esc(p.code||'—')}</dd></div>
           <div><dt>दुधाचा प्रकार</dt><dd>${esc(category)}</dd></div>
           <div><dt>अनामत / लिटर</dt><dd>${currency(p.bachat_per_litre||0)}</dd></div>
           <div><dt>शेतकरी ID</dt><dd>${esc(p.government_farmer_id||'नोंद नाही')}</dd></div>
           <div><dt>गाय ID</dt><dd>${p.cow_ids?.length?esc(p.cow_ids.join(', ')):'नोंद नाही'}</dd></div>
           <div><dt>पडताळणी</dt><dd>${p.verified?'✓ पूर्ण':'बाकी'}</dd></div>
           </dl><p class="farmer-helper">माहिती चुकीची असल्यास डेअरी मालकाशी संपर्क साधा.</p>${!anamatEligible?'<button type="button" class="farmer-inline-link" data-go-tab="anamat">अनामत इतिहास ›</button>':''}</section>
         <section class="farmer-section"><h2>मदत</h2><p class="farmer-helper">या फोनवर अ‍ॅप आपोआप सुरू राहील. फोन बदलल्यास किंवा हरवल्यास डेअरीशी संपर्क साधा.</p>
           ${!demo&&!window.DairyAIInstall?.installed?.()?'<button id="farmerInstallApp" class="farmer-inline-link" type="button">होम स्क्रीनवर ॲप जोडा</button><details><summary>इन्स्टॉल केलेल्या ॲपमध्ये खाते उघडा</summary><p class="farmer-helper">वेगळ्या ॲपमध्ये खाते दिसत नसल्यास खालील वैयक्तिक लिंक वापरा. ही लिंक कोणालाही पाठवू नका.</p><button id="farmerTransferLink" class="farmer-inline-link" type="button">वैयक्तिक लिंक कॉपी करा</button><p id="farmerTransferStatus" role="status" class="farmer-helper"></p><input id="farmerTransferValue" aria-label="वैयक्तिक लिंक" type="url" readonly hidden></details>':''}
           </section>
       </section>
       </main><nav class="farmer-bottom-nav" aria-label="शेतकरी मेनू" role="tablist">
       ${[['home',farmerIcon('home'),'मुख्यपृष्ठ'],['bills',farmerIcon('receipt'),'बिले'],['messages',farmerIcon('messages'),'संदेश']].map(([id,icon,label])=>
         `<button data-farmer-tab="${id}" type="button" role="tab" aria-selected="false"><span aria-hidden="true">${icon}</span><small>${label}</small>${id==='messages'?'<span data-unread-count hidden></span>':''}</button>`).join('')}
       </nav></div>`;
    if(state.farmerTab==='messages'&&state.chooseMessageSection){
      state.messageSection=preferredSection(state.notifications,state.broadcasts);
      const pushed=state.notifications.find(n=>String(n.id)===state.pendingNoticeId);
      if(pushed&&noticeCategory(pushed)!=='general')state.messageSection=noticeCategory(pushed);
      renderInbox();
    }
    updateUnreadBadge();
    root.querySelector('#farmerRetryData')?.addEventListener('click',()=>{resetRecovery();invalidateFarmerReads();void loadRole(false)});
    if(!demo)void initFarmerPush();
    function switchTab(next,direction,primary=false){
      const previousTab=state.farmerTab,trail=state.farmerTrail||(state.farmerTrail=[]);
      if(next!==previousTab){if(primary){trail.length=0;if(next!=='home')trail.push('home');}else if(direction!=='back'){trail.push(previousTab);if(trail.length>24)trail.shift();}}
      state.farmerTab=next;
      root.querySelector('.farmer-profile-button')?.classList.toggle('active',next==='profile');
      root.querySelectorAll('[data-farmer-panel]').forEach(node=>{node.hidden=node.dataset.farmerPanel!==next});
      root.querySelectorAll('[data-farmer-tab]').forEach(node=>{const active=node.dataset.farmerTab===next||(node.dataset.farmerTab==='home'&&['records','advance','advance-form','benefits','rates','anamat'].includes(next));node.classList.toggle('active',active);node.setAttribute('aria-selected',String(active))});
      if(next==='rates'){paintFarmerRates(demo?{as_of:dateOffset(0),charts:[{milk_type:'cow',effective_from:dateOffset(0),chart_type:'FAT_SNF',fats:Array.from({length:25},(_,i)=>25000+i*1000),snfs:Array.from({length:21},(_,i)=>75000+i*1000),rates:Array.from({length:525},(_,i)=>420000+(Math.floor(i/21)-10)*5000+(i%21-10)*2000)}]}:farmerPricing?.current());void refreshFarmerPricing();}
      if(next==='advance')void v498LoadAdvance();
      if(next==='benefits')window.DairyAIBenefits?.mountFarmer(root.querySelector('[data-farmer-benefits]'));
      if(next==='messages'&&previousTab!=='messages'){
        state.messageSection=preferredSection(state.notifications,state.broadcasts);
        state.chooseMessageSection=!state.farmerInboxLoaded||Date.now()-lastInboxCheck>300_000;
        renderInbox();
      }
      if(next==='messages' && !demo && (state.pendingNoticeId || !state.farmerInboxLoaded || Date.now()-lastInboxCheck>300_000)){
        lastInboxCheck=Date.now();invalidateInboxReads();void refreshFarmerInbox();
      }
      if(next==='bills'){if(previousTab!=='bills')selectedBillKey='';showLatestFarmerBill();}
      root.querySelector('#farmerBack').hidden=next==='home';
      window.DairyAINavigationMotion?.enter(root,'farmer:'+next,direction,root.querySelector('[data-farmer-panel="'+next+'"]'));
      updateUnreadBadge();if(next!==previousTab)window.scrollTo?.(0,0);
    }
    root.querySelector('#v498AnnualYear').onchange=e=>void v498SelectYear(e.target.value,e.target);
    function goBack(){const sheet=document.getElementById('dairyai-entry-sheet');if(sheet){sheet.remove();return;}
      const target=state.farmerTrail?.pop()||'home';switchTab(target,'back');}
    root.querySelector('#farmerBack').onclick=goBack;
    window.DairyAIEntryKeys?.installBack(goBack,()=>demo||(!farmerSessionUnavailable()&&!!state.session),()=>state.farmerTab!=='home'||!!document.getElementById('dairyai-entry-sheet'));
    root.querySelectorAll('[data-farmer-tab]').forEach(el=>el.onclick=()=>switchTab(el.dataset.farmerTab,el.dataset.farmerTab==='home'?'back':'forward',true));
    root.querySelectorAll('[data-go-tab]').forEach(el=>el.onclick=()=>{switchTab(el.dataset.goTab);if(el.dataset.v527TodayShift&&!demo&&(state.start!==term.start||state.end!==term.end)){state.start=term.start;state.end=term.end;state.error='';void loadRole(true);}});
    root.querySelector('[data-farmer-tab="messages"]').addEventListener('click',()=>{
      // Returning users who installed before notifications were configured can
      // grant permission with an existing app gesture, never a separate toggle.
      if(!demo&&'Notification' in window&&Notification.permission==='default'){
        try{void Promise.resolve(Notification.requestPermission()).then(permission=>{
          if(permission==='granted')void initFarmerPush();
          else pushStatus('Android ची सूचना परवानगी मिळाली नाही. Chrome / DairyAI च्या Settings मध्ये ती सुरू करा.');
        }).catch(error=>pushStatus('Android सूचना परवानगी: '+(error.message||error)))}
        catch(error){pushStatus('सूचना परवानगी मागता आली नाही: '+(error.message||error))}
      }else if(!demo){void initFarmerPush()}
    });
    root.querySelector('#farmerTestPush')?.addEventListener('click',async event=>{
      event.currentTarget.disabled=true;
      try{await api('/api/v3/push/test','POST',{});
        document.getElementById('farmerPushStatus').textContent='✓ चाचणी सूचना रांगेत आहे. अ‍ॅप मागे ठेवा आणि थोडे थांबा; Render बंद असेल तर सूचना उशिरा येईल.';
      }catch(e){document.getElementById('farmerPushStatus').textContent='सूचना चाचणी अयशस्वी: '+(e.message||e)}
      finally{const button=document.getElementById('farmerTestPush');if(button)button.disabled=false}
    });
    root.querySelector('#farmerInstallApp')?.addEventListener('click',()=>window.DairyAIInstall?.show());
    if(!demo&&validFarmerSession(state.session))window.DairyAIInstall?.ready?.();
    root.querySelector('#farmerTransferLink')?.addEventListener('click',async event=>{
      const button=event.currentTarget,status=root.querySelector('#farmerTransferStatus'),field=root.querySelector('#farmerTransferValue');
      if(button.disabled)return;button.disabled=true;field.hidden=true;field.value='';status.textContent='लिंक तयार होत आहे…';
      try{
        const result=await api('/api/v3/onboarding/session/install-link','POST',{});
        const copied=await window.DairyAIInstall?.copyText?.(result.url);
        if(!copied){field.value=result.url;field.hidden=false;field.select()}
        status.textContent=(copied?'लिंक कॉपी झाली. ':'खालील लिंक कॉपी करा. ')+'होम स्क्रीनवरील ॲप उघडा आणि वैयक्तिक लिंक टाका. लिंक १० मिनिटे वैध आहे.';
      }catch{status.textContent='लिंक तयार झाली नाही. इंटरनेट तपासून पुन्हा प्रयत्न करा.'}
      finally{button.disabled=false}
    });
    root.querySelector('#farmerCheckUpdate')?.addEventListener('click',()=>window.DairyAIUpdate?.check(true));
    root.querySelector('#farmerRefresh').onclick=()=>{if(!demo){resetRecovery();invalidateFarmerReads();void loadRole(false)}};
    const refresh=root.querySelector('#farmerRefreshInbox');if(refresh)refresh.onclick=()=>{lastInboxCheck=Date.now();invalidateFarmerReads();void refreshFarmerInbox()};
    const filter=root.querySelector('#farmerDateForm');if(filter)filter.onsubmit=async e=>{
      e.preventDefault();const start=root.querySelector('#start').value,end=root.querySelector('#end').value;
      if(!start||!end||end<start||((new Date(end)-new Date(start))/86400000)>34){
        state.error='कृपया योग्य तारीख निवडा (कमाल ३५ दिवस).';farmerPage();return;}
      state.start=start;state.end=end;state.farmerTab='records';state.error='';await loadRole(true);
    };
    root.querySelector('#farmerBillsPdf')?.addEventListener('click',farmerBillsPrint);
    root.querySelector('#farmerAdvanceForm')?.addEventListener('submit',e=>{e.preventDefault();void farmerAdvancePrint()});
    root.querySelectorAll('[data-advance-amount]').forEach(b=>b.onclick=()=>{root.querySelector('#advanceAmount').value=b.dataset.advanceAmount});
    root.querySelector('#farmerNoticesList')?.addEventListener('click',e=>{const tab=e.target.closest('[data-message-section]');if(tab){state.messageSection=tab.dataset.messageSection;state.chooseMessageSection=false;renderInbox();return}const b=e.target.closest('[data-message-uid]');if(b)void openNoticeEntry(b.dataset.messageUid)});
    const print=root.querySelector('#printStatement');if(print)print.onclick=printStatement;
    switchTab(state.farmerTab);
    if(!demo)void refreshFarmerPricing();
  }
  function showError(error){if(role==='farmer'&&!demo&&farmerSessionUnavailable())return;state.error=String(error.message||error);state.message='';if(role==='collector')collectorPage();else if(role==='owner')ownerPage();else farmerPage()}
  function loginPage(recover=false,error=null){if(role==='farmer'&&!demo){
    farmerRecovery=recover&&!farmerSignedOut&&farmerAuthBlock?.reason!=='identity_changed';
    const phone=localGet(CONTACT),validPhone=/^91[6-9]\d{9}$/.test(phone)?phone:'';
    const reason=farmerAuthBlock?.reason;
    // No sign-in or new-link prompt for a recoverable outage. A known device
    // automatically tries its verified cookie/handoff first; terminal denial
    // remains fail-closed, and owner assistance is shown only if needed.
    const offline=navigator.onLine===false;
    const working=farmerRecovery&&canAutoRecover()&&(offline||recoveryAttempts<3||recoveryTimer!==null);
    const retry=farmerRecovery&&canAutoRecover();
    const reference=safeRef(farmerAuthBlock?.ref||error?.ref);
    const support=!working;
    const title=working?(offline?'इंटरनेटची प्रतीक्षा':'डेअरीशी जोडत आहोत…'):'डेअरीशी संपर्क साधा';
    const message=working?(offline?'इंटरनेट सुरू झाल्यावर अ‍ॅप आपोआप जोडले जाईल.':'अ‍ॅप आपोआप सुरू होईल. काहीही भरायची गरज नाही.'):'या फोनवर अ‍ॅप सुरू करण्यासाठी डेअरीची मदत आवश्यक आहे. अ‍ॅप काढू नका.';
    root.innerHTML=`<main class="panel login farmer-recovery"><div class="logo"><img class="dairy-brand dairy-login-logo" src="/icons/brand.svg" width="40" height="40" alt=""><span>माझी डेअरी</span></div>
        <h2>${title}</h2>
        <p role="status">${message}</p>
        ${retry?'<button class="primary" id="farmerRetry" type="button">पुन्हा प्रयत्न करा</button>':''}
        ${support&&validPhone?'<a class="primary farmer-link-request" href="tel:+'+esc(validPhone)+'">डेअरीला फोन करा</a>':''}
        ${support?`<details class="farmer-recovery-paste"><summary>डेअरीसाठी मदत</summary><p class="sub">डेअरीने या फोनसाठी नवीन अधिकृत लिंक दिली असल्यासच वापरा.</p><form id="farmerRecoveryLink"><label for="farmerInviteInput">वैयक्तिक लिंक</label><input type="url" id="farmerInviteInput" autocomplete="off" required placeholder="https://…"><button class="primary" type="submit">लिंक उघडा</button><p id="farmerInviteError" role="alert" hidden>या डेअरी अ‍ॅपची वैध लिंक टाका.</p></form></details>`:''}
        ${reference?'<p class="sub">संदर्भ: '+esc(reference)+'</p>':''}
        ${reason&&farmerAuthBlock?.known?'<p class="sub">खाते तपासणी: '+esc(reason)+(farmerBuild?' · v'+esc(farmerBuild):'')+'</p>':''}</main>`;
    root.querySelector('#farmerRetry')?.addEventListener('click',()=>{resetRecovery();void loadRole(false)});
    if(retry)scheduleRecovery();
    const recoveryForm=support&&root.querySelector('#farmerRecoveryLink');
    if(recoveryForm)recoveryForm.onsubmit=event=>{
      event.preventDefault();
      try{
        const link=new URL(root.querySelector('#farmerInviteInput').value.trim()),invite=new URLSearchParams(link.hash.slice(1)).get('invite')||link.searchParams.get('invite')||'';
        if(link.origin!==location.origin||!['/farmer/activate','/farmer/','/onboarding/join.html','/ecosystem/farmer.html'].includes(link.pathname)||!/^[A-Za-z0-9_-]{20,200}$/.test(invite))throw Error('Invalid invitation');
        location.assign('/farmer/activate?invite=1#invite='+encodeURIComponent(invite));
      }catch(_error){root.querySelector('#farmerInviteError').hidden=false;}
    };
    return;}root.innerHTML=`<div class="panel login"><div class="logo"><img class="dairy-brand dairy-login-logo" src="/icons/brand.svg" width="40" height="40" alt=""><span>DairyAI</span></div><h2 style="margin-top:32px">${role==='collector'?'Collector':role==='owner'?'Dairy owner / Tester':'Farmer'} login</h2><p class="sub">Use a pilot account created by the dairy owner.</p>${state.error?`<div class="alert error">${esc(state.error)}</div>`:""}<form id="login"><div class="field"><label>Email</label><input name="identifier" required type="email" autocomplete="username"></div><div class="field"><label>Password</label><input name="password" required type="password" autocomplete="current-password"></div><button type="submit" class="primary">Sign in</button><div class="alert error" id="login-error" hidden></div></form><div class="sep"></div><a class="link" href="${role}.html?demo=1">Preview sample interface →</a></div>`;
    root.querySelector('#login').onsubmit=async e=>{
      e.preventDefault();const data=Object.fromEntries(new FormData(e.target));try{
        const resp=await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
        const val=await resp.json();if(!resp.ok)throw new Error(typeof val.detail==='string'?val.detail:'Login failed');
        state.token=val.access_token;sessionStorage.setItem('dairyai-farmer-token',state.token);
        await loadRole();
      }catch(err){const el=root.querySelector('#login-error');el.hidden=false;el.textContent=err.message}
    };
  }
  function loadRole(skipSessionCheck=false){
    if(role!=='farmer'||demo)return loadRoleInternal(skipSessionCheck);
    if(farmerLoadPromise)return farmerLoadPromise;
    if(!root.innerHTML)root.innerHTML='<main class="panel login farmer-recovery"><div class="logo"><img class="dairy-brand dairy-login-logo" src="/icons/brand.svg" width="40" height="40" alt=""><span>माझी डेअरी</span></div><p role="status">खाते तपासत आहोत…</p></main>';
    farmerLoadPromise=loadRoleInternal(skipSessionCheck).catch(error=>{
      if(farmerSessionUnavailable())return;
      console.warn('Farmer startup failed',error?.name||'Error',safeRef(error?.ref));
      if(validFarmerSession(state.session)&&state.loadedRange){state.offlineDataUsed=true;state.error='माहिती अद्ययावत झाली नाही. पुन्हा प्रयत्न करा.';farmerPage();scheduleRecovery()}
      else loginPage(true,error)
    }).finally(()=>{farmerLoadPromise=null});
    return farmerLoadPromise;
  }
  async function loadRoleInternal(skipSessionCheck=false){
    const authEpoch=farmerAuthEpoch;
    const authChanged=()=>role==='farmer'&&(authEpoch!==farmerAuthEpoch||farmerSignedOut||checkFarmerAuthChange());
    state.offlineDataUsed=false;
    if(demo){state.session={role:role.toUpperCase()};state.farmers=sampleFarmers;state.rows=role==='farmer'?sampleRows.filter(r=>r.farmer_id===105):sampleRows;state.pending=sampleRows.filter(r=>r.status==='RECEIVED');state.pendingCursor=null;state.daySummary={litres:'24.450',confirmed_amount:'327.25',pending_quality:2};state.farmerId=105;state.notifications=demoNotes.map(n=>({...n,created_at:new Date().toISOString()}));state.profile={name:'सुनिता पाटील',code:'105',milk_category:'COW1',bachat_per_litre:'1.00',government_farmer_id:'MH-SAMPLE-105',cow_ids:['COW-SAMPLE-01'],verified:true};state.summary={litres:'23.700',milk_earnings:'908.85'};state.finance={available:false,advance_rates:[]};state.annual={year:Number(dateOffset(0).slice(0,4)),litres:'4280',milk_earnings:'179760',anamat_eligible_litres:'3900',anamat_deposited:'7800'};state.advanceSummary={principal:'20000',outstanding:'14000',repaid:'6000'};state.benchmark={rate:'42.00',milk_type:'cow',effective_from:dateOffset(0),as_of:dateOffset(0)};
    } else {
      if(role==='farmer'&&farmerSignedOut){try{if(await window.DairyAIActivation?.check(root,'farmer',loginPage))return;}catch(_error){}loginPage();return}
      if(role==='farmer'&&farmerAuthBlock&&(navigator.onLine===false||farmerAuthBlock.reason==='identity_changed')){loginPage(farmerAuthBlock.known);return}
      if(!state.token && role==='farmer'){
        if(navigator.onLine===false){if(farmerAuthBlock){loginPage(farmerAuthBlock.known);return}state.session=readFarmerOfflineSession();if(!state.session){loginPage(true);return}}
        else try{await refreshFarmerToken()}catch(err){
          if(isAuthError(err)){
            if(!deniedReasons.has(err.reason)){
              try{if(await window.DairyAIActivation?.check(root,'farmer'))return;}
              catch(_handoffError){expireFarmerSession(err,true);return;}
            }
            expireFarmerSession(err);return
          }
          if(farmerAuthBlock){loginPage(true,err);return}
          state.session=validFarmerSession(state.session)?state.session:readFarmerOfflineSession();if(!state.session){loginPage(true,err);return;}state.offlineDataUsed=true;scheduleRecovery();
        }
      }
      if(!state.token&&!state.session){loginPage();return}
      try{
        if(role==='farmer'&&(navigator.onLine===false||state.offlineDataUsed&&!state.token)){
          state.session=state.session||readFarmerOfflineSession();
          if(!validFarmerSession(state.session))throw new Error('ऑफलाइन वापरासाठी या फोनवर खाते माहिती उपलब्ध नाही. इंटरनेट जोडून अॅप एकदा उघडा.');
          state.offlineDataUsed=true;
        }else if(!(skipSessionCheck&&role==='farmer'&&!farmerAuthBlock&&state.token&&validFarmerSession(state.session)))try{
          const expected=role==='farmer'?(validFarmerSession(state.session)?state.session:readFarmerOfflineSession()):null;
          const verified=await api('/api/v3/me');
          if(authChanged())return;
          if(expected&&!validFarmerSession(verified))throw new Error('Invalid identity response');
          if(expected&&!sameFarmer(expected,verified)){expireFarmerSession({reason:'identity_changed'});return}
          state.session=verified;
        }
        catch(err){
          if(role!=='farmer')throw err;
          const saved=validFarmerSession(state.session)?state.session:readFarmerOfflineSession();
          if(saved&&!farmerAuthBlock&&temporaryError(err)){state.session=saved;state.offlineDataUsed=true;scheduleRecovery()}
          else if(isAuthError(err)){
            try{
              await refreshFarmerToken();
              const verified=await api('/api/v3/me');
              if(authChanged())return;
              if(saved&&!validFarmerSession(verified))throw new Error('Invalid identity response');
              if(saved&&!sameFarmer(saved,verified)){expireFarmerSession({reason:'identity_changed'});return}
              state.session=verified;
            }catch(refreshError){
              // A permission rejection of /me after successful refresh is
              // authoritative, unlike a 403 on an ordinary data endpoint.
              if(isAuthError(refreshError)){expireFarmerSession(refreshError);return}
              if(saved&&!farmerAuthBlock){state.session=saved;state.offlineDataUsed=true;scheduleRecovery()}
              else {loginPage(true,refreshError);return}
            }
          }else throw err;
        }
        if(authChanged())return;
        const allowed=role==='collector'?['COLLECTOR','OWNER','MANAGER']:role==='owner'?['OWNER','MANAGER','TESTER']:['FARMER'];
        const cadence=state.session?.billing_cycle||'TEN_DAY';
        if(cadence!==v541BillingCycle){const previous=billTerm();v541BillingCycle=cadence;if(state.start===previous.start&&state.end===previous.end)Object.assign(state,billTerm());}
        if(!allowed.includes(state.session?.role))throw new Error(`Your ${state.session?.role} account cannot open the ${role} interface`);
        if(role==='farmer'&&!validFarmerSession(state.session))throw new Error('Invalid farmer identity response');
        if(role==='farmer'&&!state.offlineDataUsed){clearAuthBlock();saveFarmerOfflineSession(state.session);const contact=String(state.session.dairy_phone||'').replace(/[^0-9]/g,'');localSet(CONTACT,/^(?:91)?[6-9]\d{9}$/.test(contact)?(contact.length===10?'91'+contact:contact):'');}
        if(role!=='farmer'){
          const farmers=await api('/api/v3/farmers?limit=50');state.farmers=farmers.farmers;
          state.farmerId=state.farmerId||state.farmers[0]?.id;
        }else state.farmerId=state.session.farmer_id;
        if(role==='collector')state.rows=state.farmerId?(await api(`/api/v3/recent/${state.farmerId}?days=3`)).rows:[];
        else if(role==='owner'){
          const date=dateOffset(0);
          const [summary,pending,recent]=await Promise.all([
            api(`/api/v3/day-summary?collection_date=${date}`),
            api(`/api/v3/quality/pending?collection_date=${date}&limit=40`),
            api(`/api/v3/collections?start=${date}&end=${date}&limit=40`),
          ]);
          state.daySummary=summary;state.pending=pending.rows;state.pendingCursor=pending.next_cursor;
          state.rows=recent.rows;
        }
        else{
          const qs=`start=${state.start}&end=${state.end}`;
          const {collections,summary,profile,finance,finalized_bills=[],previous_finalized_bill=null,annual=null,advance_summary=null,benchmark=null,current_term_summary=null,today_rows=null}=await api('/api/v3/farmer/dashboard?'+qs).catch(async error=>{
            if(farmerSessionUnavailable()||isAuthError(error))throw error;
            // Some phones report online during a server restart or poor signal.
            // Restore the last saved dashboard only at initial launch, not when
            // the farmer explicitly changes the date range.
            if(state.loadedRange||(!temporaryError(error)&&navigator.onLine!==false))throw error;
            const saved=await persistentFarmerRead('last-dashboard');if(!saved||!saved.summary?.start||!saved.summary?.end)throw error;
            state.offlineDataUsed=true;state.start=saved.summary.start;state.end=saved.summary.end;return saved});
          if(farmerSessionUnavailable()||authChanged())return;
          if(!state.offlineDataUsed&&navigator.onLine!==false){const scope=farmerOfflineScope();if(scope)await window.DairyAIFarmerOffline?.put(scope,'last-dashboard',{collections,summary,profile,finance,finalized_bills,previous_finalized_bill,annual,advance_summary,benchmark,current_term_summary,today_rows}).catch(()=>{})}state.rows=collections.rows;state.summary=summary;const term=billTerm();state.currentTermSummary=current_term_summary||(state.start===term.start&&state.end===term.end?summary:state.currentTermSummary);state.profile=profile;state.finance=finance;state.finalizedBills=finalized_bills;state.previousFinalizedBill=previous_finalized_bill;state.annual=annual;state.advanceSummary=advance_summary;state.benchmark=benchmark;state.loadedRange=state.start+'|'+state.end;
          const now=dateOffset(0);if(Array.isArray(today_rows)){state.todayRows=today_rows;state.todayUnavailable=state.offlineDataUsed&&!today_rows.some(r=>r.collection_date===now)}else if(state.start<=now&&state.end>=now){state.todayRows=collections.rows.filter(r=>r.collection_date===now);state.todayUnavailable=false}
          else state.todayUnavailable=!Array.isArray(state.todayRows)||!state.todayRows.some(r=>r.collection_date===now);
          // Inbox is lazy loaded when its tab is opened, not on every visit.
        }
        state.error='';
      }catch(err){
        if(role==='farmer'&&state.loadedRange!==state.start+'|'+state.end){state.rows=[];state.summary=null;state.finance=null;state.finalizedBills=[];state.previousFinalizedBill=null;}
        if(String(err.message||err).includes('cannot open')){
          invalidateFarmerReads();state.token=null;sessionStorage.removeItem('dairyai-farmer-token');
          state.error=String(err.message||err);loginPage();return;
        }
        if(role==='farmer'&&farmerSessionUnavailable())return;
        if(role==='farmer'&&!validFarmerSession(state.session)){loginPage(true,err);return}
        if(role==='farmer'&&temporaryError(err)&&navigator.onLine!==false){state.offlineDataUsed=true;scheduleRecovery()}
        if(role==='farmer'&&!state.loadedRange&&!state.summary&&temporaryError(err)){loginPage(true,err);return}
        showError(err);return
      }
    }
    if(role==='farmer'&&!demo&&farmerSessionUnavailable()){loginPage(farmerAuthBlock?.known);return}
    if(role==='farmer'&&!demo){if(state.offlineDataUsed)scheduleRecovery();else resetRecovery()}
    farmerRecovery=false;
    if(role==='farmer'&&!demo)void loadBillHistory();
    if(role==='collector')collectorPage();else if(role==='owner')ownerPage();else farmerPage();
  }
  if(role==='farmer')window.DairyAIUpdateGuard=()=>{
    const modal=!!document.querySelector('.farmer-modal:not([hidden]),.farmer-sheet:not([hidden]),#dairyai-entry-sheet');
    // Farmer home, bills and inbox are read-only outside the editors.
    const recovery=root.querySelector('.farmer-recovery');
    const recoverySafe=!!recovery&&!farmerLoadPromise&&!root.querySelector('#farmerInviteInput')?.value;
    const home=!!state.session&&['home','bills','messages','advance','records','benefits','rates'].includes(state.farmerTab)||recoverySafe;
    return {home,blocked:!!farmerWritesInFlight||!!farmerLoadPromise||!!farmerRefreshPromise||modal};
  };
  loadRole();
})();
