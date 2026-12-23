const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'../..');
const read=relative=>fs.readFileSync(path.join(root,relative),'utf8');

test('owner and collector get server-assigned rolls without manual code fields',()=>{
  const owner=read('frontend/app.js'),collector=read('frontend/ecosystem/collector-fast.js');
  assert.match(owner,/function previewFarmerRoll\(/);
  assert.match(owner,/\/api\/v3\/centers\/\$\{Number\(selected\)\}\/next-roll/);
  assert.doesNotMatch(owner,/input\('cCode'/);
  assert.match(owner,/\{submission_mode:\x27REVIEW\x27,roll,center_id,quantity_litres:quantity/);
  assert.match(collector,/collectorRollPreview/);
  assert.match(collector,/state\.term=created\.code/);
  assert.doesNotMatch(collector,/name="code" maxlength="30"/);
});

test('bank lookup checks both fields and autofills only a unique saved branch',()=>{
  const owner=read('frontend/app.js');
  assert.match(owner,/BANK_DIRECTORY_PATH='\/api\/v3\/banks\/directory'/);
  assert.match(owner,/uniqueBankBranch\(directory,name,village\)/);
  assert.match(owner,/matches.length===1/);
  assert.match(owner,/ifsc.value=item.ifsc/);
  assert.match(owner,/bank.addEventListener\('blur'/);
  assert.match(owner,/branch.addEventListener\('blur'/);
});

test('Azure typing uses authenticated backend and never ships the API key to browsers',()=>{
  const client=read('frontend/ecosystem/marathi-typing.js');
  const server=read('backend/app/routes/transliteration.py');
  assert.match(client,/\/api\/v3\/transliteration\/mr/);
  assert.match(client,/suggestRemote/);
  assert.doesNotMatch(client,/Ocp-Apim-Subscription-Key|AZURE_TRANSLATOR_KEY/);
  assert.match(server,/AZURE_TRANSLATOR_KEY/);
  assert.match(server,/cognitive\.microsofttranslator\.com\/transliterate/);
  assert.match(client,/onlineMiss/);
});
