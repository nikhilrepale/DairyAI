const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('frontend/platform-admin/setup.js','utf8');
test('import save requires successful current validation, confirmation, no remaining conflicts and ready rows',()=>{
 const c=vm.createContext({});
 vm.runInContext(source.slice(source.indexOf('function workbookCanCommit'),source.indexOf('function bindWorkbookImport')),c);
 const p={counts:{ready:320}};
 assert.equal(c.workbookCanCommit(p,true,false,false),true);
 for(const args of [[null,true,false,false],[p,false,false,false],[p,true,true,false],[p,true,false,true],[{...p,already_imported:true},true,false,false],[{counts:{ready:315,blocked:5}},true,false,false],[{counts:{ready:315,unmapped:5}},true,false,false],[{counts:{existing:320}},true,false,false]])assert.equal(!!c.workbookCanCommit(...args),false);
 assert.match(source,/function invalidate\(\)\{\s*preview=null;completed=false;field\('confirm_review'\).checked=false;updateCommit\(\)/);
 assert.match(source,/body.append\('row_centers',JSON.stringify\(rowCenters\)\)/);
});
