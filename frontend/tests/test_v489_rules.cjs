'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../ecosystem/business-rules.js'),'utf8');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'../ecosystem/business-rules.css'),'utf8');
const ctx=vm.createContext({window:{}});
vm.runInContext(script.replace('root.DairyAIRules=Object.freeze({mount,farmer,adminSetup});','root.DairyAIRules=Object.freeze({mount,farmer,ruleTypeOptions,typeChoice,ruleAmountLabel});'),ctx);
const rules=ctx.window.DairyAIRules;
test('rule-specific category options and defaults are independent',()=>{
 const sp={assignment_required:true,variants:{now:{name:'Regular'},later:{name:'Diwali'}}};
 assert.deepEqual(Object.keys(rules.ruleTypeOptions(sp)),['EXEMPT','type:now','type:later']);
 assert.equal(rules.typeChoice(sp),'EXEMPT');
 assert.equal(rules.typeChoice(sp,{mode:'OVERRIDE',variant_key:'later'}),'type:later');
 assert.equal(rules.typeChoice({...sp,assignment_required:false}),'INHERIT');
 assert.equal(rules.ruleAmountLabel({kind:'QUANTITY'}),'घट (लि.)');
});
test('guided creation and responsive preferences are wired to owner workspace',()=>{
 assert.match(script,/data-br-step="1"/);assert.match(script,/data-br-step="2"/);
 assert.match(script,/data-br-profile-sample/);assert.match(script,/data-br-list-sample/);
 assert.match(script,/cols.length>=3/);assert.match(script,/request\('\/workspace','PUT'/);
 assert.match(script,/request\('\/farmer-types','PUT'/);assert.match(script,/variant_keys:/);
 assert.match(app,/rule_changes=\$\('#v489FarmerTypes'\)\?\.collectRuleChanges/);
 assert.match(app,/v489CompactFarmerRules\('new',null\)/);
 assert.match(app,/v489CompactFarmerRules\('edit',Number\(id\)\)/);
 assert.match(css,/v489-desktop-only\{display:none!important\}/);
});
