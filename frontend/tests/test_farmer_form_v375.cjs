const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const test = require('node:test');

const root = path.resolve(__dirname, '..');
const source = fs.readFileSync(path.join(root, 'app.js'), 'utf8');
const css = fs.readFileSync(path.join(root, 'owner-mobile-v364.css'), 'utf8');
const start = source.indexOf('function validateBankIfsc(');
const end = source.indexOf('function farmerWhatsappShareLink(');
assert.ok(start >= 0 && end > start);

function formContext(fields = {}, consent = false) {
  const nodes = new Map(Object.entries(fields).map(([id, value]) => [id, {
    value, focus() { this.focused = true; }, setAttribute(k, v) { this[k] = v; },
  }]));
  const ctx = {
    profileFocus: id => nodes.get(id)?.focus(),
    t: (marathi, english) => english,
    $: id => nodes.get(id.slice(1)) || null,
    value: id => nodes.get(id)?.value || '',
    check: () => consent,
  };
  vm.createContext(ctx);
  vm.runInContext(source.slice(start, end), ctx);
  return { ctx, nodes };
}

test('11-character IFSC with fifth character 1 reports exact error', () => {
  const { ctx, nodes } = formContext({ editBankIfsc: 'SBIN1000431' });
  assert.throws(() => vm.runInContext("validateBankIfsc('editBank')", ctx), /fifth IFSC character must be zero/i);
  assert.equal(nodes.get('editBankIfsc')['aria-invalid'], 'true');
  assert.equal(nodes.get('editBankIfsc').focused, true);
});

test('valid IFSC passes and normalizes case and whitespace', () => {
  const { ctx, nodes } = formContext({ editBankIfsc: ' sbin0000431 ' });
  vm.runInContext("validateBankIfsc('editBank')", ctx);
  assert.equal(nodes.get('editBankIfsc').value, 'SBIN0000431');
  assert.equal(nodes.get('editBankIfsc')['aria-invalid'], 'false');
});

test('12-digit Aadhaar requires consent and never accepts a partial number', () => {
  const entry = { feAadhaar: '1234 5678 9012', feAadhaarConsent: '' };
  const noConsent = formContext(entry, false);
  assert.throws(() => vm.runInContext("readAadhaar('feAadhaar')", noConsent.ctx), /consent/);
  const yesConsent = formContext(entry, true);
  assert.equal(vm.runInContext("readAadhaar('feAadhaar')", yesConsent.ctx), '123456789012');
  const partial = formContext({ feAadhaar: '9012', feAadhaarConsent: '' }, true);
  assert.throws(() => vm.runInContext("readAadhaar('feAadhaar')", partial.ctx), /12 digits/);
});

test('owner has one save button; bank routing fields preserve typed spelling, not phonetic conversion', () => {
  assert.match(source, /const bank_details=value\('fePayout'\)==='BANK'&&account\?validateProfileBank\('editBank',true\):null/);
  assert.match(source, /verified:check\('feVerified'\),bank_details/);
  assert.doesNotMatch(source, /btn\(t\('बँक तपशील स्वतंत्र जतन','Save bank details separately'/);
  assert.match(source, /prefix\+'Bank'.*data-marathi-phonetic="off"/);
  assert.match(source, /prefix\+'Branch'.*data-marathi-phonetic="off"/);
  assert.match(source, /prefix\+'Ifsc'.*data-marathi-phonetic="off"/);
  assert.match(source, /prefix\+'Number'.*data-marathi-phonetic="off"/);
});

test('More tools dialogue remains styled even above mobile breakpoint', () => {
  const base = css.slice(0, css.indexOf('@media (max-width:720px)'));
  assert.match(base, /dialog\.owner-mobile-menu\{/);
  assert.match(base, /\.owner-more-grid\{/);
  assert.match(base, /\.owner-more-categories button\.selected\{/);
  assert.match(base, /\.owner-mobile-tool\{/);
});
