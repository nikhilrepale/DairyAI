const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');
const rules=read('ecosystem/business-rules.js'),collector=read('ecosystem/collector-fast.js');
const extract=(src,a,b)=>src.slice(src.indexOf(a),src.indexOf(b,src.indexOf(a)+1));

test('admin renders existing rate as a managed card and calculates actual demo rate through preview response',async()=>{
 const sp={enabled:['anamat'],anamat_rate:2,bonus_rate:0,bonus_mode:'MANUAL',chart_basis:'BASE',interest_rate:0,interest_basis:'ANNUAL',interest_method:'REDUCING_BALANCE',day_count:'ACTUAL_365'};
 const d={kapat:{definition:sp,next_start:'2027-01-01',pending:false,migration:{available:true,custom_compatibility:{bonus:['बक्षीस']}}},
  rules:[{rule_key:'bonus',id:1,status:'ACTIVE',revision:1,effective_from:'2026-12-21',definition:{kind:'RATE',enabled:true,name:'बक्षीस',amount:'1.5',chart_basis:'BASE',payout:'IMMEDIATE'}}],
  basic_rules:{anamat:'अनामत',bonus:'बक्षीस'},charts:[],centers:[{id:2,name:'केंद्र'}],farmers:[{id:7,code:'21',center_id:2}]};
 const values={sample_farmer_id:'7',sample_shift:'evening',fat:'3.5',snf:'8.5',sample_rate:'42',base_litres:'100',bonus_mode:'MANUAL',chart_basis:'BASE',interest_basis:'ANNUAL',interest_method:'REDUCING_BALANCE',day_count:'ACTUAL_365'};
 const result={digest:'test',chart_name:'Cow',interest_example:'0',samples:[{name:'नियमित',rates:['43.5'],chart_rate:'42',rate_difference:['1.5'],reserve:'0',mode:'IMMEDIATE',rate_applications:[{name:'बक्षीस',payout:'IMMEDIATE',amount:'150'}],original_amount:'4200',bill:{start:'2027-01-01',end:'2027-01-10',litres:'100',payable:'4350',milk_lines:[],bill_breakdown:{payable:'4350'}}}]};
 const status={textContent:''},button={},pub={},pv={innerHTML:'',replaceChildren(){this.innerHTML=''},querySelector(){return pub}};
 const f={querySelector:s=>s==='[type=submit]'?button:null,querySelectorAll:()=>[]};
 const host={classList:{add(){}},innerHTML:'',querySelector:s=>s==='#kapatConfig'?f:s==='[data-kapat-preview]'?pv:s==='[data-br-status]'?status:null};
 const ctx=vm.createContext({window:{},FormData:class{*[Symbol.iterator](){yield* Object.entries(values)}getAll(key){return key==='enabled'?['anamat']:[]}}});
 vm.runInContext(rules,ctx);let request;
 await ctx.window.DairyAIRules.adminSetup(host,{base:'/dairy',api:async(p,m,b)=>{if(p.endsWith('/preview')){request=b;return result}return d}});
 assert.match(host.innerHTML,/₹1.5 \/ लि\./);assert.match(host.innerHTML,/पुढील बिलापासून हा जुना नियम बंद करा/);
 assert.doesNotMatch(host.innerHTML,/value="bonus"[^>]*disabled/);
 assert.match(host.innerHTML,/value="7"/);
 await f.onsubmit({preventDefault(){}});
 assert.equal(request.sample_farmer_id,7);assert.equal(request.sample_shift,'evening');
 assert.match(pv.innerHTML,/₹42\.00/);assert.match(pv.innerHTML,/₹43\.50/);assert.match(pv.innerHTML,/\+1\.50/);
 assert.equal(status.textContent,'');
});

test('collector date arrows preserve day filters and return to history without switching cached tabs',()=>{
 const date={value:'2026-12-23',dispatchEvent(e){state.date=this.value;events.push(e.type)}},next={disabled:false},events=[],state={date:date.value,v492DayRegister:true,returnToHistory:true};
 const ctx=vm.createContext({state,Date,Event,$:s=>s==='#collectDate'?date:next,now:()=> '2026-12-24',setCollectorView:v=>events.push(v)});
 vm.runInContext(extract(collector,'function closeDayRegister()','function historyMode('),ctx);
 ctx.stepCollectorDay(1);ctx.stepCollectorDay(1);ctx.updateCollectorDay();assert.equal(state.date,'2026-12-24');assert.equal(next.disabled,true);
 ctx.closeDayRegister();assert.deepEqual(events,['change','today']);assert.equal(state.v492DayRegister,false);
});

test('collector sale entry and history retain shared register and permission boundary',()=>{
 const els=new Map(),$=s=>{if(!els.has(s))els.set(s,{hidden:false,value:'2026-12-24',setAttribute(k,v){this[k]=v},classList:{toggle(){}},after(){},before(){}});return els.get(s)};
 const state={tab:'quick',edit:null,registerOpen:false};
 const ctx=vm.createContext({$,state:{device:{billing_cycle:'TEN_DAY'}},collectorSale:state,now:()=> '2026-12-24',paintCollectorSaleShift(){},paintCollectorSaleQuality(){}});
 vm.runInContext(extract(collector,'function csTerm(day)','function csTermStep(')+extract(collector,'function paintSaleTab()','function setSaleTab('),ctx);
 ctx.paintSaleTab();assert.equal($('#csRecent').hidden,false);assert.equal($('#csRecords').hidden,true);
 assert.equal($('#csDay').readOnly,true);assert.equal($('#v486SaleBatch').hidden,true);
 state.tab='all';ctx.paintSaleTab();
 assert.equal($('#csRecords').hidden,false);assert.equal($('#csOpenRegister').hidden,true);
 assert.equal($('#collectorSaleForm').hidden,true);assert.equal($('#v486SaleBatch').hidden,true);
 state.tab='quick';state.registerOpen=true;ctx.paintSaleTab();assert.equal($('#collectorSaleForm').hidden,false);
 assert.match(collector,/\['PENDING','RETURNED'\]\.includes\(r\.approval_status\)/);
 assert.match(collector,/DairyAIRegister486\.grid\(host/);
 assert.match(collector,/DairyAIRegister486\.feedRegister\(/);
});
