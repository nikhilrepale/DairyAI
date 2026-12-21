'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const read=file=>fs.readFileSync(path.join(__dirname,'..',file),'utf8');
test('role icons and shared artwork are offline shell assets',()=>{
  const worker=read('service-worker.js');
  const result=vm.runInNewContext(worker+'\n;[CACHE_NAME, SHELL_ASSETS, REQUIRED_SHELL_ASSETS]',{self:{addEventListener(){}}});
  const [version,shell,required]=result;
  assert.match(version,/v452/);
  for(const item of ['/ecosystem/branding.css','/icons/brand.svg','/icons/ui.svg',
      ...['owner','collector','farmer'].flatMap(role=>[192,512].map(size=>'/icons/'+role+'-'+size+'.png'))]){
    assert.ok(shell.includes(item),item);
    assert.ok(required.includes(item),item);
    assert.ok(fs.existsSync(path.join(__dirname,'..',item.slice(1))),item);
  }
});
test('all referenced pictograms exist in the shared SVG sprite',()=>{
  const sprite=read('icons/ui.svg');
  for(const file of ['app.js','index.html','ecosystem/app.js','ecosystem/collector-fast.js']){
    const src=read(file);
    assert.match(src,/\/icons\/ui\.svg#/);
    for(const match of src.matchAll(/(?:\/icons\/ui\.svg#|(?:dairyNavIcon|farmerIcon|collectorIcon|ui)\(['"])([a-z][a-z-]+)(?=['"\s])/g)){
      assert.ok(sprite.includes('id="'+match[1]+'"'),file+': '+match[1]);
    }
  }
});
test('mobile retains two columns while wide desktop uses four cards',()=>{
  const css=read('owner-adaptive.css');
  assert.match(css,/\.v451-home-grid\{[^}]*grid-template-columns:repeat\(2,minmax\(0,1fr\)\)/);
  assert.match(css,/@media\s*\(min-width:1200px\)[\s\S]*?\.v451-home-grid\{[^}]*grid-template-columns:repeat\(4,minmax\(0,1fr\)\)/);
});
