"""Full local HTTP + Chromium onboarding, never a live dairy or messaging service.

Run with the backend requirements installed and CHROMIUM_PATH set.
The fresh DB and credentials are created inside a temporary sandbox.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]

BOOT = """
from app.database import Base, engine, SessionLocal
from app.models import User, PlatformAdministrator
from app.security import hash_password
from app.main import app
import uvicorn
Base.metadata.create_all(engine)
with SessionLocal() as db:
    user = User(name='Browser Admin', email='browser@example.invalid',
                password_hash=hash_password('Fixture-browser-only-541!'))
    db.add(user); db.flush()
    db.add(PlatformAdministrator(user_id=user.id)); db.commit()
uvicorn.run(app, host='127.0.0.1', port=int(__import__('sys').argv[1]),
            lifespan='off', log_level='warning')
"""


def api(page, origin, path, token, payload=None):
    headers = {'Authorization': 'Bearer ' + token}
    response = (page.request.get(origin + path, headers=headers) if payload is None
                else page.request.post(origin + path, headers=headers, data=payload))
    assert response.ok, (path, response.status, response.text())
    return response.json()


def run(browser, origin, index, width, mobile):
    size = {'width': width, 'height': 850}
    admin = browser.new_context(viewport=size, is_mobile=mobile, has_touch=mobile,
                               service_workers='block')
    # No WhatsApp, Firebase or other external traffic.
    admin.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
    page = admin.new_page()
    page.on('dialog', lambda dialog: dialog.accept())
    page.goto(origin + '/platform-admin/')
    page.locator('#login [name=identifier]').fill('browser@example.invalid')
    page.locator('#login [name=password]').fill('Fixture-browser-only-541!')
    page.locator('#login button').click()
    form = page.locator('#newDairyForm')
    form.wait_for(state='attached')
    form.locator('..').evaluate('(e)=>e.open=true')
    code = 'SANDBOX' + str(index)
    for key, value in {'dairy_name': 'Sandbox Dairy ' + str(index),
                       'dairy_code': code, 'owner_name': 'Demo Owner ' + str(index),
                       'owner_phone': '98765432' + str(10 + index)}.items():
        form.locator('[name=' + key + ']').fill(value)
    form.locator('[name=billing_cycle]').select_option('HALF_MONTH')
    form.locator('button[type=submit]').click()
    no_rules = page.locator('#v541InlineSetup [data-v541-no-rules]')
    no_rules.wait_for()
    token = page.evaluate("sessionStorage.getItem('dairyai-platform-token')")
    dairies = api(page, origin, '/api/platform/dairies', token)['dairies']
    dairy = next(d for d in dairies if d['code'] == code)
    assert dairy['setup_pending'] and dairy['billing_cycle'] == 'HALF_MONTH'
    did = dairy['id']
    # Initial approvals are optional for account access; test both orders.
    if not mobile:
        no_rules.click()
        no_rules.wait_for(state='detached')
    staff = api(page, origin, f'/api/platform/dairies/{did}/staff', token)
    owner_id = next(r['user_id'] for r in staff['owners'] if r['role'] == 'OWNER')
    invite = api(page, origin, f'/api/platform/dairies/{did}/staff/{owner_id}/invite', token, {})
    owner = browser.new_context(viewport=size, is_mobile=mobile, has_touch=mobile,
                                service_workers='block')
    owner.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin + '/') else route.abort())
    owner.add_init_script("localStorage.setItem('dairyai-install-choice-v463-owner','later')")
    op = owner.new_page()
    op.on('dialog', lambda dialog: dialog.accept())
    op.goto(origin + '/owner/activate?invite=1#invite=' + invite['url'].split('#invite=')[1])
    # The installation dialog is deliberately displayed even for the browser path.
    op.locator('#dairyai-install-dialog .dai-pwa-action').click()
    if op.locator('#d463Continue').is_visible():
        op.locator('#d463Continue').click()
    op.locator('#d459Pin').fill('5937')
    op.locator('#d459Confirm').fill('5937')
    op.locator('#d459PinForm button[type=submit], #d459PinForm button:not([type])').first.click()
    op.wait_for_url('**/owner/?welcome=1')
    op.locator('#shell').wait_for()
    op.locator('.v451-home-card[data-page=milk]').wait_for()
    assert not op.locator('#d526SetupRetry').is_visible()
    print('PASS owner home after real invitation and PIN:', width, flush=True)
    owner_token = op.evaluate("sessionStorage.getItem('dairyai_token')")
    me = api(op, origin, '/api/auth/me', owner_token)
    assert me['role'] == 'OWNER' and me['billing_cycle'] == 'HALF_MONTH'
    if mobile:
        no_rules.click()
        no_rules.wait_for(state='detached')
    dairies = api(page, origin, '/api/platform/dairies', token)['dairies']
    assert not next(d for d in dairies if d['id'] == did)['setup_pending']
    op.reload()
    op.locator('.v451-home-card[data-page=milk]').wait_for()
    assert op.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
    # Later proposal stays inactive until the actual owner approves it.
    base = f'/api/platform/dairies/{did}/rules/kapat'
    proposal = {'definition': {'enabled': ['bonus'], 'bonus_rate': '1.5', 'bonus_mode': 'ALL_DEFERRED'}}
    preview = api(page, origin, base + '/preview', token, proposal)
    published = api(page, origin, base + '/publish', token,
                    {**proposal, 'digest': preview['digest'], 'approval_note': 'Browser regression',
                     'setup_confirmed': False, 'owner_confirmed': False, 'migration_changes_confirmed': True})
    assert published['proposal']
    op.reload()
    op.locator('.v514-home-task [data-page=rules]').click()
    action = op.locator('[data-v541-decision=accept]')
    action.wait_for()
    action.click()
    action.wait_for(state='detached')
    dairies = api(page, origin, '/api/platform/dairies', token)['dairies']
    assert not next(d for d in dairies if d['id'] == did)['rule_change_pending']
    assert op.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
    # Open the real report endpoint and independently render both profit figures.
    op.evaluate("go('reports')")
    op.locator('[data-report-profit=milk]').wait_for()
    assert op.locator('[data-report-profit=feed]').is_visible()
    assert op.locator('#reportFrom').is_visible() and op.locator('#reportTo').is_visible()
    assert op.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
    owner.close()
    admin.close()
    print('PASS actual admin + owner onboarding, PIN, active account, deferred bonus approval and report:', width, flush=True)


def main():
    with tempfile.TemporaryDirectory(prefix='v541-browser-db-') as tmp:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        origin = f'http://127.0.0.1:{port}'
        env = {k: os.environ[k] for k in ('PATH', 'SYSTEMROOT', 'WINDIR', 'LD_LIBRARY_PATH', 'LANG') if k in os.environ}
        env.update(HOME=tmp, TMPDIR=tmp, DAIRYAI_ENV='development', DAIRYAI_CI_ISOLATED='1',
                   DATABASE_URL='sqlite:///' + (Path(tmp) / 'test.db').as_posix(),
                   JWT_SECRET_KEY='v541-fixture-only-' + 'x' * 48, PUBLIC_APP_BASE_URL=origin,
                   DAIRYAI_FCM_INLINE_DISPATCH='0', REPORT_WORKER_ENABLED='0',
                   PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(ROOT / 'backend'))
        server = subprocess.Popen([sys.executable, '-c', BOOT, str(port)], cwd=ROOT / 'backend', env=env)
        try:
            for _ in range(150):
                if server.poll() is not None:
                    raise RuntimeError('Sandbox server failed to start')
                try:
                    with urlopen(origin + '/healthz', timeout=1):
                        break
                except OSError:
                    time.sleep(.2)
            else:
                raise RuntimeError('Sandbox server not reachable')
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None,
                                             args=['--no-sandbox'])
                run(browser, origin, 1, 1440, False)
                run(browser, origin, 2, 390, True)
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == '__main__':
    main()
