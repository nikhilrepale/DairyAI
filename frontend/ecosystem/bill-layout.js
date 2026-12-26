/* The server owns the accounting. These views only format frozen/projected rows. */
(function(root){
 'use strict';
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const number=v=>Number(v||0).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2});
 const compact=(v,fraction=false)=>{
   if(v===null||v===undefined||v===''||!Number.isFinite(Number(v)))return '—';
   const raw=String(v),n=raw.includes('.')?raw.replace(/0+$/,'').replace(/\.$/,''):raw;
   return fraction&&!n.includes('.')?n+'.0':n;
 };
 const rateDisplay=v=>{
   const n=compact(v);if(n==='—')return n;
   return new Intl.NumberFormat('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2,useGrouping:false}).format(Number(v));
 };
 function milkTable(lines,start,end){
   const grouped=new Map(),first=new Date(String(start)+'T12:00:00Z'),last=new Date(String(end)+'T12:00:00Z');
   for(let day=new Date(first);Number.isFinite(day.getTime())&&day<=last&&grouped.size<367;day.setUTCDate(day.getUTCDate()+1)){
     grouped.set(day.toISOString().slice(0,10),{morning:[],evening:[]});
   }
   for(const row of lines||[]){
     const day=row.date||row.collection_date,shift=['evening','pm','संध्याकाळ'].includes(String(row.session||row.shift).toLowerCase())?'evening':'morning';
     if(grouped.has(day))grouped.get(day)[shift].push(row);
   }
   const short=String(start).slice(0,7)===String(end).slice(0,7);
   const cells=(row,shift,multiple)=>{
     const type=row&&(multiple||row.milk_type==='buffalo')?(row.milk_type==='buffalo'?'म्हैस':row.milk_type==='cow'?'गाय':''):'';
     const vals=row?[row.litres,row.fat??row.collector_fat,row.snf??row.collector_snf,row.rate,row.amount]:[null,null,null,null,null];
     return vals.map((v,i)=>`<td title="${esc(i>=3?rateDisplay(v):i>0&&v!=null&&v!==''?Number(v).toFixed(1):compact(v,true))}" class="${i===0&&shift==='evening'?'shift-divider ':''}${i===4&&row&&row.amount==null?'milk-pending':''}">${esc(i>=3?rateDisplay(v):i>0&&v!=null&&v!==''?Number(v).toFixed(1):compact(v,true))}${i===0&&type?`<small>${esc(type)}</small>`:''}</td>`).join('');
   };
   const rows=[...grouped].map(([day,shifts])=>{
     const count=Math.max(1,shifts.morning.length,shifts.evening.length);
     return '<tbody>'+Array.from({length:count},(_,i)=>'<tr>'+
       (i===0?'<th scope="rowgroup" rowspan="'+count+'">'+esc(short?day.slice(-2):day.slice(8,10)+'-'+day.slice(5,7))+'</th>':'')+
       cells(shifts.morning[i],'morning',shifts.morning.length>1)+cells(shifts.evening[i],'evening',shifts.evening.length>1)+'</tr>').join('')+'</tbody>';
   }).join('');
   const dateWidth=short?6:9, weights=[8,7,7,10,15,8,7,7,10,15];
   const widths=[dateWidth,...weights.map(w=>w*(100-dateWidth)/94)];
   const headers=['लि.','FAT','SNF','दर ₹','रक्कम ₹'];
   return `<div class="receipt-table-wrap farmer-register v458-milk-register"><table aria-label="दूध नोंदी"><colgroup>${widths.map(w=>`<col style="width:${w}%">`).join('')}</colgroup><thead><tr><th rowspan="2">दि.</th><th colspan="5" scope="colgroup">सकाळ</th><th colspan="5" scope="colgroup" class="shift-divider">संध्याकाळ</th></tr><tr>${[...headers,...headers].map((v,i)=>`<th scope="col" class="${i===5?'shift-divider':''}">${v}</th>`).join('')}</tr></thead>${rows}</table></div>`;
 }
 function displayDeductions(rows){
   // Archived receipts can predate the server's display projection. Merge only
   // display categories, keeping the immutable source snapshot and totals intact.
   const interest=r=>r.category==='advance_interest'||['उचल व्याज','उचलीचे व्याज','मागील उचल व्याज बाकी'].includes(r.label);
   const related=r=>interest(r)||r.category==='other'||r.label==='इतर कपात';
   if(!rows.some(interest))return rows;
   const parts=rows.filter(related),sum=k=>parts.reduce((n,r)=>n+Math.round(Number(r[k]||0)*100),0)/100;
   const merged={category:'other',label:'इतर कपात',due:sum('due'),recovered:sum('recovered'),outstanding:sum('outstanding'),previous_due:sum('previous_due'),show_zero:parts.some(r=>r.show_zero)};
   let emitted=false;
   return rows.flatMap(r=>{if(!related(r))return [r];if(emitted)return [];emitted=true;return [merged];});
 }
 function financeRows(breakdown,snapshot={}){
   if(Array.isArray(breakdown.finance_deductions))return {rows:displayDeductions(breakdown.finance_deductions),outstanding:breakdown.total_outstanding};
   // Pre-v458 offline snapshots have no category-level outstanding data.
   let loan=Number(snapshot.advance_outstanding_after??snapshot.advance_outstanding??0);
   const legacy=Math.max(0,Number(snapshot.carry_forward??-Number(breakdown.payable||0)));
   const outstanding=loan+legacy;
   const rows=(breakdown.deductions||[]).map(([label,value])=>{
     const balance=label==='उचल हप्ता'?loan:0;
     if(balance)loan=0;
     return {label,due:value,recovered:value,outstanding:balance};
   });
   if(loan)rows.push({label:'उचल बाकी',due:0,recovered:0,outstanding:loan});
   if(legacy)rows.push({label:'बिलाची बाकी (जुना तपशील)',due:0,recovered:0,outstanding:legacy});
   return {rows:displayDeductions(rows),outstanding};
 }
 function financeLabel(row){
   return esc(String(row.label).replace(/उचलीचे व्याज/g,'उचल व्याज'))+(Number(row.due)!==Number(row.recovered)?`<small>देय ₹${esc(number(row.due))}</small>`:'')+
     (Number(row.previous_due||0)?`<small>मागील देय ₹${esc(number(row.previous_due))}</small>`:'');
 }
 function bakshisSummary(){return '';} // Never expose rate composition, even on cached receipts.
 function payableSummary(b,snapshot={}){
   const amount=b.payable;if(amount==null||amount===''||!Number.isFinite(Number(amount)))return '';
   return `<div class="v483-bill-payable"><small>${Number(amount)<0?'डेअरीला द्यायची रक्कम':'एकूण देय'}</small><strong>₹${number(Math.abs(Number(amount)))}</strong>${snapshot.litres!=null?`<span>${esc(compact(snapshot.litres,true))} लि.</span>`:''}</div>`;
 }
 function financeTable(b,snapshot={},showBakshis=true){
   const {rows,outstanding}=financeRows(b,snapshot);
   const total=(label,amount,owing,cls)=>`<tr class="${cls}"><th scope="row">${label}</th><td>${number(amount)}</td><td>${owing==null?'':number(owing)}</td></tr>`;
   return `<div class="v458-finance">${showBakshis?bakshisSummary(b):''}<table class="v458-finance-table" aria-label="बिलाचा हिशोब व येणे बाकी"><colgroup><col style="width:46%"><col style="width:27%"><col style="width:27%"></colgroup><thead><tr><th>तपशील</th><th>जमा / कपात ₹</th><th>येणे बाकी ₹</th></tr></thead><tbody>${(b.credits||[]).map(([label,value])=>`<tr class="v458-credit"><th scope="row">${esc(label)}</th><td>${number(value)}</td><td></td></tr>`).join('')}${total('एकूण जमा',b.total_earnings,null,'v458-credit-total')}${rows.filter(row=>row.show_zero||Number(row.recovered)||Number(row.outstanding)||Number(row.due)).map(row=>`<tr class="v458-deduction"><th scope="row">${financeLabel(row)}</th><td>${Number(row.recovered)>0?'−':Number(row.recovered)<0?'+':''}${number(Math.abs(Number(row.recovered)))}</td><td>${number(row.outstanding)}</td></tr>`).join('')}${b.milk_summary_visible?total('निव्वळ दूध रक्कम',b.milk_net,null,'v458-credit-total'):''}${total('एकूण कपात',b.total_deductions,null,'v458-debit-total')}${Number(outstanding)?`<tr class="v458-debit-total"><th scope="row">येणे बाकी</th><td></td><td>${number(outstanding)}</td></tr>`:''}</tbody></table></div>`;
 }
 const api=Object.freeze({milkTable,financeTable,financeRows,bakshisSummary,payableSummary,compact,number});
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 if(root)root.DairyAIBillLayout=api;
})(typeof window!=='undefined'?window:null);
