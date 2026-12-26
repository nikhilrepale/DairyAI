const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'../..');
const read=file=>fs.readFileSync(path.join(root,file),'utf8');

test('owner payments screen removes unwanted adjustment breakdown but preserves accounting code',()=>{
  const owner=read('frontend/app.js');
  assert.doesNotMatch(owner,/panel\('टर्म फी आणि विशेष समायोजन'/);
  const accounting=read('backend/app/routes/experience.py');
  assert.match(accounting,/difference_amount/);
  assert.match(accounting,/annual_rebate/);
  assert.match(owner,/सर्व बिले PDF डाउनलोड/);
  assert.match(owner,/\/api\/v2\/billing\/\$\{period\.id\}\/bills\.pdf/);
  assert.match(owner,/new Blob|response\.blob\(\)/);
  assert.doesNotMatch(owner,/popup\.document\.write\(html\)/);
});

test('owner PDF route is finalized-only, tenant-scoped and allows every farmer in one PDF',()=>{
  const route=read('backend/app/routes/experience.py');
  assert.match(route,/@router\.get\('\/billing\/\{period_id\}\/bills\.pdf'\)/);
  assert.match(route,/def download_finalized_bills_pdf\(period_id:int,/);
  assert.match(route,/context:OwnerManagerDep/);
  assert.match(route,/dairy_id=context\.dairy\.id,status='FINALIZED'/);
  assert.match(route,/if customer_id is not None:/);
  assert.match(route,/media_type='application\/pdf'/);
  const pdf=read('backend/app/services/pdf_statements.py');
  assert.match(pdf,/def build_farmer_bills_pdf\(dairy, bills, \*, compact=True, shaping=True\)/);
  assert.match(pdf,/PageBreak\(\)/);
  assert.match(pdf,/milk_lines/);
  assert.match(pdf,/pagesize=A4/);
  assert.match(pdf,/paper=A4/);
  assert.match(pdf,/farmer_bill\(entry\['snapshot'\]\)/);
  assert.match(pdf,/feed_register/);
  assert.match(read('backend/app/services/bill_presentation.py'),/management_deduction/);
  assert.doesNotMatch(pdf,/bank_account|account_number|ifsc/i);
});

test('farmer app downloads authenticated PDFs instead of opening blocked popups',()=>{
  const farmer=read('frontend/ecosystem/app.js');
  const route=read('backend/app/routes/ecosystem.py');
  assert.match(farmer,/function downloadProtectedPdf\(path,filename\)/);
  assert.match(read('frontend/ecosystem/report-download.js'),/Authorization:'Bearer '\+token/);
  assert.match(farmer,/link\.download=filename/);
  assert.match(farmer,/\/api\/v3\/farmer\/bills\.pdf/);
  assert.match(farmer,/\/api\/v3\/farmer\/advance-request\.pdf/);
  assert.match(farmer,/selectedBillKey/);
  assert.doesNotMatch(farmer,/window\.open\('','_blank'\)/);
  assert.match(route,/@router\.get\('\/farmer\/bills\.pdf'\)/);
  assert.match(route,/@router\.get\('\/farmer\/advance-request\.pdf'\)/);
  assert.match(route,/farmer_scope\(context,db\)/);
});

test('Firebase retains the diagnostics endpoint and rate-limited farmer test without cluttering owner settings',()=>{
  const route=read('backend/app/routes/ecosystem.py');
  const owner=read('frontend/app.js');
  const farmer=read('frontend/ecosystem/app.js');
  assert.match(route,/@router\.get\('\/owner\/push\/status'\)/);
  assert.match(route,/@router\.post\('\/push\/test'\)/);
  assert.match(route,/V3Notification\.created_at>=datetime\.now\(timezone\.utc\)-timedelta\(minutes=3\)/);
  assert.doesNotMatch(owner,/id=\\?"fcmHealth/);
  assert.match(farmer,/farmerTestPush/);
  assert.match(farmer,/\/api\/v3\/push\/test/);
});

test('mobile More menu uses category tabs and one compact action group at a time',()=>{
  const owner=read('frontend/app.js');
  const css=read('frontend/owner-mobile-v364.css');
  assert.match(owner,/moreGroups=\[/);
  assert.match(owner,/डेअरी व्यवस्थापन/);
  assert.match(owner,/दूध व्यवस्थापन/);
  assert.match(owner,/इतर सुविधा/);
  assert.match(owner,/g\.tools\.filter/);
  assert.match(css,/\.owner-more-categories/);
  assert.match(css,/\.owner-more-grid/);
});
