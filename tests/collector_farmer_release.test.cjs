'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const base=path.resolve(__dirname,'..');
const read=(p)=>fs.readFileSync(path.join(base,p),'utf8');

test('collector uses five supported work tabs and no unsupported scan/voice actions',()=>{
  const src=read('frontend/ecosystem/collector-fast.js');
  const shell=src.slice(src.indexOf('function shell()'),src.indexOf("document.querySelectorAll('[data-collector-view]')"));
  const work=shell.slice(shell.indexOf('class="collectorTabs"'),shell.indexOf('<div class="controls">'));
  const tabs=[...work.matchAll(/data-collector-view="(.*?)" role="tab"/g)].map(m=>m[1]);
  assert.deepEqual(tabs,['milk','feed','today','farmers','sales']);
  assert.doesNotMatch(shell,/id="(?:scanOpen|voiceOpen|voiceEntry|scanPreview)"/);
  assert.match(shell,/id="todayRecords"/);
  assert.match(shell,/id="saveNext"/);
});

test('collector uses downloaded directory on search and only confirms after IndexedDB commit',()=>{
  const src=read('frontend/ecosystem/collector-fast.js');
  const search=src.slice(src.indexOf('async function loadLocalSearch'),src.indexOf('async function refreshToday'));
  assert.match(search,/state\.directory\.filter/);
  assert.doesNotMatch(search, /await api\(/);
  const queue=src.slice(src.indexOf('async function queueRow'),src.indexOf('async function saveDirectOnline'));
  assert.match(queue,/await store\.enqueue\(next\)/);
  assert.match(queue,/row\.localState='queued'/);
});

test('farmer message card is one-click with details opened immediately',()=>{
  const src=read('frontend/ecosystem/app.js');
  assert.match(src,/data-message-uid=/);
  assert.match(src,/showEntrySheet\(\[\['दिनांक',date\],\['संदेश',\(uid\.startsWith\('b-'\)\?String:marathiNotice\)\(note\.message\)/);
  assert.match(src,/const d=await api\(`\/api\/v3\/notifications/);
  assert.match(src,/closest\('\[data-message-uid\]'\)/);
});

test('push worker and browser onboarding have explicit configuration and database delivery tracking',()=>{
  const sw=read('frontend/service-worker.js');
  const fcm=read('backend/app/services/fcm_push.py');
  const api=read('backend/app/routes/ecosystem.py');
  assert.match(sw,/importScripts\('\/api\/v3\/push\/sw-config\.js'\)/);
  assert.match(fcm,/--loop/);
  assert.match(fcm,/DairyPushReceipt/);
  assert.match(api,/@router\.get\('\/push\/status'\)/);
});
