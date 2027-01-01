"""Local HTTP + real Chromium: owner and platform admin import at both widths."""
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
from app.models import Dairy, DairyCenter, Customer, CenterFarmer, User, DairyMembership, PlatformAdministrator
from app.security import hash_password
from app.main import app
import uvicorn
Base.metadata.create_all(engine)
with SessionLocal() as db:
    owner = User(name='Sandbox owner', email='owner544@example.invalid', password_hash=hash_password('Sandbox-only-Owner544!'), account_kind='OWNER')
    admin = User(name='Sandbox admin', email='admin544@example.invalid', password_hash=hash_password('Sandbox-only-Admin544!'), account_kind='OWNER')
    dairy = Dairy(name='Sandbox dairy', dairy_code='TEST544')
    db.add_all([owner, admin, dairy]);db.flush()
    db.add_all([DairyMembership(dairy_id=dairy.id,user_id=owner.id,role='OWNER'),PlatformAdministrator(user_id=admin.id,active=True)])
    c=DairyCenter(dairy_id=dairy.id,code='CC01',name='Sandbox centre');db.add(c);db.flush()
    f=Customer(dairy_id=dairy.id,center_id=c.id,code='1',name='Existing farmer');db.add(f);db.flush()
    db.add(CenterFarmer(dairy_id=dairy.id,center_id=c.id,farmer_id=f.id));db.commit()
uvicorn.run(app,host='127.0.0.1',port=int(__import__('sys').argv[1]),lifespan='off',log_level='warning')
"""


def review(page, mobile, name, admin=False):
    opener=page.locator('#setupMigration' if admin else '[data-action=farmerMigration]')
    opener.click()
    d=page.locator('#farmerMigration544')
    d.wait_for(timeout=15000)
    assert d.locator('[data-mode=names]').get_attribute('aria-pressed')=='true'
    assert d.locator('[data-default]').input_value()
    if admin:  # file upload and original roll
        d.locator('[data-file]').set_input_files({'name':'farmers.csv','mimeType':'text/csv','buffer':('name,code\n'+name+',0'+('81' if mobile else '80')+'\n').encode()})
    else:
        d.locator('[data-paste]').fill(name+'\nExisting farmer')
    d.locator('[data-preview]').click()
    try:d.locator('tr[data-line="2"]').wait_for(timeout=10000)
    except Exception as exc:raise AssertionError("Preview failed: "+d.locator(".fm-status").inner_text()) from exc
    assert name in d.locator('tr[data-line="2"]').inner_text()
    assert d.evaluate('(el)=>el.scrollWidth<=el.clientWidth+2')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
    assert d.locator('table thead').is_visible() is not mobile
    assert d.locator('[data-commit]').is_disabled()
    if not admin:
        d.locator('[data-decision="3"]').select_option('skip')
        assert d.locator('[data-commit]').is_disabled()
        d.locator('[data-preview]').click()
        d.locator('.fm-skipped').wait_for()
    d.locator('[data-confirm]').check()
    assert d.locator('[data-commit]').is_enabled()
    d.locator('[data-commit]').click()
    d.locator('[data-review] table').wait_for(state='detached')
    assert '1 ' in d.locator('.fm-status').inner_text()
    d.locator('.fm-close').click()
    d.wait_for(state='detached')


def run(browser, origin, mobile):
    context=browser.new_context(viewport={'width':390 if mobile else 1440,'height':844},is_mobile=mobile,has_touch=mobile,service_workers='block')
    context.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
    page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    login=page.request.post(origin+'/api/auth/login',data={'identifier':'owner544@example.invalid','password':'Sandbox-only-Owner544!'})
    assert login.ok,login.text()
    token=login.json()['access_token']
    page.add_init_script("sessionStorage.setItem('dairyai_token',"+repr(token)+");sessionStorage.setItem('dairyai-v3-token',"+repr(token)+");localStorage.setItem('dairyai-install-choice-v543-owner','later')")
    page.goto(origin+'/owner/')
    page.locator('.v451-home-card').first.wait_for()
    install=page.locator('#dairyai-install-dialog .dai-pwa-later')
    if install.is_visible():install.click()
    page.evaluate("go('customers')")
    name='Mobile Farmer' if mobile else 'Laptop Farmer'
    review(page,mobile,name)
    page.locator('#customerSearch').fill(name)
    page.get_by_text(name,exact=True).first.wait_for()
    # Verify actual persisted records (no fabricated phone numbers).
    response=page.request.get(origin+'/api/customers',headers={'Authorization':'Bearer '+token})
    assert response.ok,response.text()
    assert any(f['name']==name and not f.get('phone') for f in response.json())
    assert not errors,errors
    print("PASS real owner name-only import and duplicate review:", "mobile" if mobile else "laptop",flush=True)
    context.close()
    admin=browser.new_context(viewport={'width':390 if mobile else 1440,'height':844},is_mobile=mobile,has_touch=mobile,service_workers='block')
    admin.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
    page=admin.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(origin+'/platform-admin/')
    page.locator('#login [name=identifier]').fill('admin544@example.invalid')
    page.locator('#login [name=password]').fill('Sandbox-only-Admin544!')
    page.locator('#login button').click()
    page.locator('#staffAdvanced > summary').click()
    page.locator('#setupMigration').wait_for()
    name='Admin Mobile Farmer' if mobile else 'Admin Laptop Farmer'
    review(page,mobile,name,admin=True)
    page.locator('#setupSearch').fill(name)
    row=page.locator('.setupFarmer').filter(has_text=name)
    row.wait_for()
    assert row.get_by_text('WhatsApp लिंक',exact=True).count()==0
    assert not errors,errors
    admin.close()
    print('PASS real owner and admin migration:', 'mobile' if mobile else 'laptop',flush=True)


def main():
    with tempfile.TemporaryDirectory(prefix='v544-browser-') as tmp:
        with socket.socket() as s:
            s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        origin=f'http://127.0.0.1:{port}'
        env={k:os.environ[k] for k in ('PATH','SYSTEMROOT','WINDIR','LD_LIBRARY_PATH','LANG','PYTHONPATH') if k in os.environ}
        env.update(HOME=tmp,TMPDIR=tmp,DAIRYAI_ENV='development',DAIRYAI_CI_ISOLATED='1',DATABASE_URL='sqlite:///'+(Path(tmp)/'test.db').as_posix(),
            JWT_SECRET_KEY='v544-fixture-only-'+'x'*48,PUBLIC_APP_BASE_URL=origin,DAIRYAI_FCM_INLINE_DISPATCH='0',REPORT_WORKER_ENABLED='0',
            PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(ROOT/'backend')+os.pathsep+env.get('PYTHONPATH',''))
        server=subprocess.Popen([sys.executable,'-c',BOOT,str(port)],cwd=ROOT/'backend',env=env)
        try:
            for _ in range(200):
                if server.poll() is not None:raise RuntimeError('Sandbox server failed')
                try:
                    with urlopen(origin+'/healthz',timeout=1):break
                except OSError:time.sleep(.2)
            else:raise RuntimeError('Sandbox unreachable')
            with sync_playwright() as p:
                b=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None,args=['--no-sandbox','--disable-dev-shm-usage'])
                for mobile in (False,True):run(b,origin,mobile)
                b.close()
        finally:
            server.terminate();server.wait(timeout=15)


if __name__=='__main__':main()
