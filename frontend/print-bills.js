/* Printable farmer settlement slips, backed exclusively by finalized bill snapshots.
   No payment is initiated and no farmer bank account details are placed on a slip. */
(function(root){
 'use strict';
 const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const safeNum=value=>{const n=Number(value??0);return Number.isFinite(n)?n:0;};
 const fmt=value=>new Intl.NumberFormat('en-IN',{minimumFractionDigits:1,maximumFractionDigits:1}).format(safeNum(value));
 const litres=value=>new Intl.NumberFormat('en-IN',{maximumFractionDigits:1}).format(safeNum(value));
 const currency=value=>'₹'+fmt(value);
 const line=(label,value,sign='')=>`<div class="sumrow"><span>${esc(label)}</span><b>${sign}${currency(value)}</b></div>`;
 function billHtml(b,dairy,start,end){
  // Use the server's frozen farmer-facing projection where available.
  b=b.farmer_receipt||b;
  // Legacy callers may supply an unprojected gross snapshot. Never expose
  // withheld bonus as milk income or a separate deduction on farmer slips.
  const held=safeNum(b.bakshis_withheld);
  if(held)b={...b,milk_amount:safeNum(b.milk_amount)-held,milk_lines:(b.milk_lines||[]).map(l=>{
   const withheld=safeNum(l.bakshis_withheld);
   return withheld?{...l,amount:safeNum(l.amount)-withheld,rate:safeNum(l.rate)-safeNum(l.bakshis_rate??(withheld/safeNum(l.litres)))}:l;
  })};
  const lines=Array.isArray(b.milk_lines)?b.milk_lines:[];
  const grouped=new Map();for(const l of lines){if(!grouped.has(l.date))grouped.set(l.date,{morning:[],evening:[]});grouped.get(l.date)[l.session==='evening'?'evening':'morning'].push(l)}
  const shiftCell=items=>items.map(l=>`<div class="shiftline"><span>${esc(l.milk_type==='cow'?'गाय':l.milk_type==='buffalo'?'म्हैस':'दूध')} ${litres(l.litres)} लि. · फॅट ${litres(l.fat)} · एस.एन.एफ. ${litres(l.snf)} · दर ${currency(l.rate)}</span><b>${currency(l.amount)}</b></div>`).join('')||'—';
  const detail=[...grouped.entries()].sort(([a],[b])=>a.localeCompare(b)).map(([day,s])=>`<tr><th>${esc(day)}</th><td>${shiftCell(s.morning)}</td><td>${shiftCell(s.evening)}</td></tr>`).join('');
  const difference=safeNum(b.difference_amount);
  const additions=[['दूध दरातील वाढ / Rate increase',Math.max(0,difference)],
   ['बक्षीस',b.year_end_bonus??(safeNum(b.annual_rebate??b.rebate_amount)-safeNum(b.special_bonus))],['विशेष बक्षीस',b.special_bonus],
   ['इतर जमा / Other credit',b.other_earnings]].filter(([,v])=>safeNum(v)!==0);
  const deductions=[
   ['अनामत बचत / Anamat savings',b.anamat_amount],
   ['डिजिटल सेवा शुल्क / Digital service fee',b.platform_fee_collected??b.application_charges],
   ['व्यवस्थापन / इंधन खर्च',b.management_deduction],
   ['पशुखाद्य / Cattle feed',b.feed_amount],['अॅडव्हान्स हप्ता / Advance installment',b.advance_principal],
   ['अॅडव्हान्सचे व्याज / Advance interest',b.advance_interest],
   ['दूध दरातील कपात / Rate deduction',Math.max(0,-difference)],
   ['मागील बाकी / Previous balance',b.opening_carry_forward]
  ].filter(([,v])=>safeNum(v)!==0);
  return `<article class="bill" role="article">
    <header><div><h1>${esc(dairy)}</h1><p>दुधाचा १० दिवसांचा हिशोब / Milk settlement statement</p></div><div class="term">${esc(start)} — ${esc(end)}</div></header>
    <section class="who"><strong>${esc(b.code)} · ${esc(b.name)}</strong><span>${esc(start)} ते ${esc(end)}</span></section>
    <table class="shifts"><thead><tr><th>तारीख</th><th>सकाळ</th><th>संध्याकाळ</th></tr></thead><tbody>${detail||'<tr><td colspan="3">दूध नोंदी नाहीत</td></tr>'}</tbody></table>
    <section class="summary">
     <div class="sumrow"><span>एकूण लिटर / Litres</span><b>${litres(b.litres)} L</b></div>
     ${line('दूध जमा / Milk earnings',b.milk_amount)}
     ${additions.map(([label,val])=>line(label,val,safeNum(val)>0?'+ ':'')).join('')}
     ${deductions.map(([label,val])=>line(label,val,'− ')).join('')}
     <div class="sumrow grand"><span>अंतिम देय / Net payable</span><b>${currency(b.final_payable??b.payable)}</b></div>
     <div class="sumrow words"><span>अक्षरी</span><b>${esc(b.payable_in_words||'')}</b></div>
     ${safeNum(b.carry_forward)>0?line('पुढील टर्मला बाकी / Carry forward',b.carry_forward):''}
    </section>
    <footer><span>अंतिम बिल / Finalized statement</span><span>शेतकरी सही / Farmer signature __________________</span></footer>
   </article>`;
 }
 function render({dairy,start,end,bills}){
  if(!Array.isArray(bills)||!bills.length)throw Error('No finalized bills to print');
  return `<!doctype html><html lang="mr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(dairy)} | ${esc(start)} — ${esc(end)} | Farmer bills</title>
  <style>
    :root{font-family:Arial,"Nirmala UI","Noto Sans Devanagari",sans-serif;color:#172b20;font-size:12px}
    *{box-sizing:border-box}body{margin:0;background:#f2f5f1}.printbar{padding:12px;background:#e3f1e8;display:flex;justify-content:space-between;align-items:center;gap:12px}.printbar button{padding:10px 18px;background:#12683e;color:white;border:none;border-radius:8px;cursor:pointer;font-weight:bold}
    .bill{background:white;max-width:277mm;min-height:180mm;margin:12px auto;padding:9mm;border:1px solid #ddd;break-after:page;page-break-after:always}
    .bill:last-child{break-after:auto;page-break-after:auto}.bill header{display:flex;justify-content:space-between;align-items:start;gap:10px;border-bottom:2px solid #26734d;padding-bottom:12px}
    .bill h1{font-size:20px;margin:0 0 5px}.bill p{margin:0;color:#53655a}.term{text-align:right;white-space:nowrap;font-weight:bold}
    .who{display:flex;justify-content:space-between;gap:12px;padding:13px 0;font-size:14px}.who span{font-size:11px;color:#66766b}
    table{width:100%;border-collapse:collapse;font-size:10px;table-layout:fixed}th{background:#ebf5ed;text-align:left}th,td{padding:5px;border-bottom:1px solid #dbe5dd;vertical-align:top}tr{break-inside:avoid}.shifts th:first-child{width:72px}.shifts th:nth-child(2),.shifts th:nth-child(3){width:calc((100% - 72px)/2)}.shiftline{display:flex;justify-content:space-between;gap:6px;margin-bottom:3px;line-height:1.35}.shiftline b{white-space:nowrap}.summary{display:grid;grid-template-columns:1fr 1fr;column-gap:24px;margin:10px 0 12px}.summary .sumrow{display:flex;gap:8px;justify-content:space-between;line-height:1.4;padding:3px 0;border-bottom:1px solid #edf1ed}.sumrow b{white-space:nowrap;font-variant-numeric:tabular-nums}.grand{border-top:2px solid #305b40;font-size:14px;margin-top:5px;padding-top:7px}.words{grid-column:1/-1}
    footer{border-top:1px dashed #95b69e;padding-top:8px;margin-top:10px;display:flex;justify-content:space-between;gap:12px;font-size:10px;color:#65786b}
    @page{size:A4 landscape;margin:8mm}@media print{body{background:#fff}.printbar{display:none}.bill{width:auto;max-width:none;min-height:0;padding:0;margin:0;border:0;box-shadow:none}thead{display:table-header-group}}
  </style></head><body><div class="printbar"><strong>${bills.length} farmer bill(s) · ${esc(start)} — ${esc(end)}</strong><button type="button" onclick="window.print()">⎙ Print / Save PDF</button></div>${bills.map(b=>billHtml(b,dairy,start,end)).join('')}</body></html>`;
 }
 const api=Object.freeze({render,billHtml});
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 if(root)root.DairyBillPrint=api;
})(typeof window!=='undefined'?window:null);
