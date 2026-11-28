/* Printable farmer settlement slips, backed exclusively by finalized bill snapshots.
   No payment is initiated and no farmer bank account details are placed on a slip. */
(function(root){
 'use strict';
 const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const safeNum=value=>{const n=Number(value??0);return Number.isFinite(n)?n:0;};
 const fmt=value=>new Intl.NumberFormat('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}).format(safeNum(value));
 const litres=value=>new Intl.NumberFormat('en-IN',{maximumFractionDigits:3}).format(safeNum(value));
 const currency=value=>'₹'+fmt(value);
 const line=(label,value,sign='')=>`<div class="sumrow"><span>${esc(label)}</span><b>${sign}${currency(value)}</b></div>`;
 function billHtml(b,dairy,start,end){
  const lines=Array.isArray(b.milk_lines)?b.milk_lines:[];
  const detail=lines.map(l=>`<tr><td>${esc(l.date)}${l.session?' · '+esc(l.session==='morning'?'सकाळ':l.session==='evening'?'संध्याकाळ':l.session):''}</td><td class="num">${litres(l.litres)}</td><td class="num">${litres(l.fat)} / ${litres(l.snf)}</td><td class="num">${fmt(l.rate)}</td><td class="num">${fmt(l.amount)}</td></tr>`).join('');
  const additions=[
   ['दर फरक / Difference',b.difference_amount],
   ['वार्षिक रिबेट / Annual rebate',b.year_end_bonus],
   ['बक्षीस / Bonus',b.special_bonus]
  ].filter(([,v])=>safeNum(v)!==0);
  const deductions=[
   ['पशुखाद्य / Cattle feed',b.feed_amount],['अॅडव्हान्स / Advance',b.advance_principal],
   ['व्याज / Interest',b.advance_interest],['अनामत / Anamat',b.anamat_amount],
   ['मागील बाकी / Previous balance',b.opening_carry_forward],
   ['व्यवस्थापन शुल्क / Service fee',b.platform_fee_collected]
  ].filter(([,v])=>safeNum(v)!==0);
  return `<article class="bill" role="article">
    <header><div><h1>${esc(dairy)}</h1><p>दुधाचा १० दिवसांचा हिशोब / Milk settlement statement</p></div><div class="term">${esc(start)} — ${esc(end)}</div></header>
    <section class="who"><strong>${esc(b.code)} · ${esc(b.name)}</strong><span>${esc(start)} ते ${esc(end)}</span></section>
    <table><thead><tr><th>तारीख / Shift</th><th class="num">लिटर</th><th class="num">FAT / SNF</th><th class="num">दर ₹/L</th><th class="num">रक्कम ₹</th></tr></thead><tbody>${detail||'<tr><td colspan="5">दूध नोंदी नाहीत / No milk lines</td></tr>'}</tbody></table>
    ${Array.isArray(b.feed_lines)&&b.feed_lines.length?`<section class="feedlines"><strong>पशुखाद्य खरेदी / Cattle feed purchases</strong><table><thead><tr><th>तारीख / Date</th><th>नोंद क्रमांक / Record</th><th class="num">रक्कम ₹</th></tr></thead><tbody>${b.feed_lines.map(f=>`<tr><td>${esc(f.date)}</td><td>${esc(f.reference||f.sale_id||'—')}</td><td class="num">${fmt(f.amount)}</td></tr>`).join('')}</tbody></table></section>`:''}
    <section class="summary">
     <div class="sumrow"><span>एकूण लिटर / Litres</span><b>${litres(b.litres)} L</b></div>
     ${line('दूध जमा / Milk earnings',b.milk_amount)}
     ${additions.map(([label,val])=>line(label,val,safeNum(val)>0?'+ ':'')).join('')}
     ${deductions.map(([label,val])=>line(label,val,'− ')).join('')}
     <div class="sumrow grand"><span>अंतिम देय / Net payable</span><b>${currency(b.payable)}</b></div>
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
    .bill{background:white;max-width:190mm;min-height:180mm;margin:12px auto;padding:13mm;border:1px solid #ddd;break-after:page;page-break-after:always}
    .bill:last-child{break-after:auto;page-break-after:auto}.bill header{display:flex;justify-content:space-between;align-items:start;gap:10px;border-bottom:2px solid #26734d;padding-bottom:12px}
    .bill h1{font-size:20px;margin:0 0 5px}.bill p{margin:0;color:#53655a}.term{text-align:right;white-space:nowrap;font-weight:bold}
    .feedlines{margin-top:10px;font-size:10px}.feedlines strong{display:block;margin:7px 0}
    .who{display:flex;justify-content:space-between;gap:12px;padding:13px 0;font-size:14px}.who span{font-size:11px;color:#66766b}
    table{width:100%;border-collapse:collapse;font-size:11px;table-layout:auto}th{background:#ebf5ed;text-align:left}th,td{padding:6px;border-bottom:1px solid #dbe5dd}td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
    tr{break-inside:avoid}.summary{margin:13px 0 20px auto;max-width:390px}.sumrow{display:flex;gap:12px;justify-content:space-between;line-height:1.5;padding:4px 0}.sumrow b{white-space:nowrap;font-variant-numeric:tabular-nums}.grand{border-top:2px solid #305b40;font-size:15px;margin-top:7px;padding-top:10px}
    footer{border-top:1px dashed #95b69e;padding-top:15px;margin-top:30px;display:flex;justify-content:space-between;gap:12px;font-size:10px;color:#65786b}
    @page{size:A4 portrait;margin:10mm}@media print{body{background:#fff}.printbar{display:none}.bill{width:auto;max-width:none;min-height:0;padding:0;margin:0;border:0;box-shadow:none}thead{display:table-header-group}}
  </style></head><body><div class="printbar"><strong>${bills.length} farmer bill(s) · ${esc(start)} — ${esc(end)}</strong><button type="button" onclick="window.print()">⎙ Print / Save PDF</button></div>${bills.map(b=>billHtml(b,dairy,start,end)).join('')}</body></html>`;
 }
 const api=Object.freeze({render,billHtml});
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 if(root)root.DairyBillPrint=api;
})(typeof window!=='undefined'?window:null);
