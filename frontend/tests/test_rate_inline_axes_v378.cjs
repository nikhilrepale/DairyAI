'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {test}=require('node:test');
const root=path.resolve(__dirname,'../..');
const app=fs.readFileSync(path.join(root,'frontend/app.js'),'utf8');
const read=file=>fs.readFileSync(path.join(root,file),'utf8');
const slice=(start,end)=>app.slice(app.indexOf(start),app.indexOf(end,app.indexOf(start)));
const axisScope=slice('function studioNextAxis(', 'function studioVersions(');
const makeContext=(fats=['3.5','3.6'],snfs=['8.4','8.5'])=>{
 const context={rateStudio:{model:{fats:[...fats],snfs:[...snfs],rates:{},milk_type:'cow',name:'test',effective_from:'2026-11-29'}},
  STUDIO_AXIS_MAX:{fat:15,snf:20},chartCoordinate:x=>String(Number(x)),
  studioKey:(fat,snf)=>`${Number(fat)}|${Number(snf)}`,
  studioRateValid:v=>/^\d+(?:\.\d{1,4})?$/.test(String(v??'')),
  clean:x=>String(x??''),t:(mr,en)=>en};
 vm.createContext(context);vm.runInContext(axisScope,context);return context;
};

test('FAT and SNF addition controls live inside the grid edges, not above the table',()=>{
 const ctx=makeContext(['2','2.1','3.5','3.6','3.7'],['8.4','8.5','8.6','8.7']);
 const html=vm.runInContext('studioGridHtml()',ctx);
 assert.match(html,/<th scope="col" class="studio-axis-add-head">/);
 assert.match(html,/<tr class="studio-axis-add-row">/);
 assert.match(html,/id="studioNewFat" data-studio-axis-input="fat"/);
 assert.match(html,/id="studioNewSnf" data-studio-axis-input="snf"/);
 assert.match(html,/data-action="studioAddFat"/);
 assert.match(html,/data-action="studioAddSnf"/);
 assert.match(html,/value="3.8"/);
 assert.match(html,/value="8.8"/);
 const page=slice('function studioRender(', 'function studioShowSelected(');
 assert.doesNotMatch(page,/studio-axis-tools/);
});

test('suggested next value is rounded and respects backend FAT 15 / SNF 20 limits',()=>{
 const ctx=makeContext(['14.95'],['19.95']);
 assert.equal(vm.runInContext("studioNextAxis('fat')",ctx),'15');
 assert.equal(vm.runInContext("studioNextAxis('snf')",ctx),'20');
 ctx.rateStudio.model.fats=['15'];ctx.rateStudio.model.snfs=['20'];
 assert.equal(vm.runInContext("studioNextAxis('fat')",ctx),'');
 assert.equal(vm.runInContext("studioNextAxis('snf')",ctx),'');
 const schema=read('backend/app/schemas.py');
 assert.match(schema,/fat: Optional\[Decimal\] = Field\(default=None, gt=0, le=15/);
 assert.match(schema,/snf: Optional\[Decimal\] = Field\(default=None, gt=0, le=20/);
 assert.match(app,/STUDIO_AXIS_MAX=\{fat:15,snf:20\}/);
});

test('pressing Enter on either inline axis input invokes the matching add action',()=>{
 const calls=[],ctx={run:fn=>fn(),studioStep:kind=>calls.push(kind)};
 vm.createContext(ctx);vm.runInContext(slice('function studioGridKeydown(', 'async function ratesPage('),ctx);
 assert.match(app,/event\.target\.matches\('\[data-studio-rate\],\[data-studio-axis-input\]'\)/);
 for(const kind of ['fat','snf']){
  let prevented=false;
  ctx.studioGridKeydown({target:{matches:selector=>selector==='[data-studio-axis-input]',dataset:{studioAxisInput:kind}},
   key:'Enter',preventDefault:()=>{prevented=true}});
  assert.equal(prevented,true);
 }
 assert.deepEqual(calls,['fat','snf']);
});
