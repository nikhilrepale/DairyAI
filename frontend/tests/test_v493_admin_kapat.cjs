const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const rules=fs.readFileSync(path.join(__dirname,'../ecosystem/business-rules.js'),'utf8');
test('owner rules only show approved policies; upcoming policy and past rules are clearly separated',async()=>{
 const old={enabled:['anamat','interest'],interest_rate:'10',interest_basis:'ANNUAL'};
 const next={enabled:['anamat','difference','interest','bonus','quantity'],interest_rate:'12',interest_basis:'ANNUAL',bonus_rate:'1.5',bonus_mode:'AUTO_ANAMAT'};
 const ctx=vm.createContext({window:{}});vm.runInContext(rules,ctx);
 const host={classList:{add(){}},isConnected:true,innerHTML:''};
 await ctx.window.DairyAIRules.mount(host,{api:async()=>({today:'2026-12-24',rules:[],basic_rules:{anamat:'अनामत',difference:'फरक',interest:'उचल व्याज',bonus:'बक्षीस',quantity:'लिटर घट'},kapat:{current:old,next_definition:next,next_start:'2027-01-01',interest_current:{rate:'10',basis:'ANNUAL',enabled:true},interest_next:{rate:'12',basis:'ANNUAL',enabled:true}}})});
 assert.match(host.innerHTML,/12% \/ वर्ष/);
 assert.match(host.innerHTML,/अनामत असल्यास दिवाळीला; नसल्यास दूध दरात/);
 assert.match(host.innerHTML,/पुढील बिलापासून · 2027-01-01/);
 assert.match(host.innerHTML,/चालू बिलाचे नियम/);
 assert.doesNotMatch(host.innerHTML,/<(?:button|input|form|select)\b/);
});
