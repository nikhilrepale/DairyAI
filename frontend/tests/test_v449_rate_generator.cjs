'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync(require('node:path').resolve(__dirname,'../app.js'),'utf8');
const ctx={studioKey:(f,s)=>Number(f)+'|'+Number(s),chartCoordinate:x=>String(Number(x))};
vm.createContext(ctx);
vm.runInContext(source.slice(source.indexOf('function generateRateMatrix('),source.indexOf('function studioRangeRow(')),ctx);
test('independent bands accumulate at every tenth relative to base',()=>{
 const rate=ctx.generateRateMatrix('3.5','8.5','40',
  [{from:'3.3',to:'3.5',step:'0.30'},{from:'3.5',to:'3.7',step:'0.50'}],
  [{from:'8.4',to:'8.6',step:'0.20'}]);
 assert.equal(rate.rates['3.5|8.5'],'40.0000');
 assert.equal(rate.rates['3.3|8.4'],'39.2000');
 assert.equal(rate.rates['3.7|8.6'],'41.2000');
 assert.equal(Object.keys(rate.rates).length,15);
});
test('reject discontinuities, negative generated prices and empty steps',()=>{
 const s=[{from:'8.4',to:'8.6',step:'0.20'}];
 assert.throws(()=>ctx.generateRateMatrix('3.5','8.5','40',[{from:'3.2',to:'3.4',step:'0.3'},{from:'3.5',to:'3.6',step:'0.1'}],s));
 assert.throws(()=>ctx.generateRateMatrix('3.5','8.5','0.20',[{from:'3.3',to:'3.6',step:'0.5'}],s),/outside/);
 assert.throws(()=>ctx.generateRateMatrix('3.5','8.5','40',[{from:'3.3',to:'3.6',step:''}],s));
});
