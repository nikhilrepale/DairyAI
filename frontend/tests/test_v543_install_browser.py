"""Real role shells, manifests and service worker on mobile and laptop Chromium.

Native OS dialogs are not operable in headless Chromium. Simulate its install
event at the browser boundary, while checking install eligibility via CDP.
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
from alembic import command
from alembic.config import Config
command.upgrade(Config('alembic.ini'), 'head')
from app.main import app
import uvicorn
uvicorn.run(app, host='127.0.0.1', port=int(__import__('sys').argv[1]),
            lifespan='off', log_level='warning')
"""


def run(browser, origin, mobile, role):
    context = browser.new_context(
        viewport={'width': 390 if mobile else 1440, 'height': 850},
        is_mobile=mobile, has_touch=mobile,
        user_agent=('Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 '
                    '(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36') if mobile else None,
        service_workers='allow')
    context.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
    page = context.new_page()
    page.add_init_script(f"localStorage.setItem('dairyai-install-choice-v463-{role}','later')")
    page.goto(origin+'/'+role+'/', wait_until='domcontentloaded')
    page.wait_for_function("!!window.DairyAIInstall")
    # Login may temporarily pause an install popup. Explicit install remains
    # available regardless, and the authentic dashboard calls ready().
    page.evaluate("window.DairyAIInstall.ready()")
    dialog = page.locator('#dairyai-install-dialog')
    dialog.wait_for()
    assert dialog.locator('.dai-pwa-action').is_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
    # Safe-update worker deliberately does not claim existing open pages.
    page.wait_for_function("""async () => {
        const r = await navigator.serviceWorker.getRegistration();
        return r?.active?.state === 'activated';
    }""", timeout=60000)
    assert page.evaluate("caches.keys().then(keys=>keys.includes('dairyai-shell-v544-safe-update'))")
    print('PASS real service worker activated:', role, mobile, flush=True)
    # Use a normal navigation rather than a forced reload (the latter bypasses
    # service workers in some automated Chromium builds).
    page.goto(origin+'/'+role+'/?install=1', wait_until='domcontentloaded')
    page.wait_for_function("!!window.DairyAIInstall")
    page.evaluate("window.DairyAIInstall.ready()")
    dialog.wait_for()
    manifest_url = page.locator('link[rel=manifest]').get_attribute('href')
    assert manifest_url == '/'+role+'/manifest.webmanifest', manifest_url
    response = page.request.get(origin+manifest_url)
    assert response.ok and 'application/manifest+json' in response.headers['content-type']
    manifest = response.json()
    assert manifest['start_url'] == manifest['scope'] == '/'+role+'/'
    assert manifest['display'] == 'standalone'
    for icon in manifest['icons']:
        assert page.request.get(origin+icon['src']).ok
    assert {'192x192','512x512'}.issubset({i['sizes'] for i in manifest['icons']})
    cdp = context.new_cdp_session(page)
    print('Checking manifest:', role, mobile, flush=True)
    info = cdp.send('Page.getAppManifest')
    assert info['url'].endswith(manifest_url), info
    errors = cdp.send('Page.getInstallabilityErrors')['installabilityErrors']
    assert not errors, (role, mobile, errors)
    # Install through the real shared dialog using the browser's event contract.
    page.evaluate("""() => {
      window.fixturePrompted=0;
      const event = new Event('beforeinstallprompt',{cancelable:true});
      Object.defineProperties(event,{prompt:{value:async()=>{window.fixturePrompted++}},
        userChoice:{value:Promise.resolve({outcome:'accepted'})}});
      window.dispatchEvent(event);
    }""")
    dialog.locator('.dai-pwa-action').click()
    page.wait_for_function('window.fixturePrompted === 1')
    assert dialog.locator('.dai-pwa-later').is_visible()
    page.evaluate("window.dispatchEvent(new Event('appinstalled'))")
    assert 'इन्स्टॉल झाले' in dialog.locator('h2').inner_text()
    dialog.locator('.dai-pwa-later').click()
    assert not dialog.is_visible()
    assert page.evaluate("window.DairyAIInstall.installed()")
    assert page.evaluate(f"localStorage.getItem('dairyai-install-choice-v543-{role}')") == 'installed'
    print('PASS installability, real worker and install event:', role, 'mobile' if mobile else 'laptop', flush=True)
    context.close()


def main():
    with tempfile.TemporaryDirectory(prefix='v544-install-db-') as tmp:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
        origin = f'http://127.0.0.1:{port}'
        env = {k: os.environ[k] for k in ('PATH','SYSTEMROOT','WINDIR','LD_LIBRARY_PATH','LANG') if k in os.environ}
        env.update(HOME=tmp,TMPDIR=tmp,DAIRYAI_ENV='development',DAIRYAI_CI_ISOLATED='1',
                   DATABASE_URL='sqlite:///'+(Path(tmp)/'test.db').as_posix(),
                   JWT_SECRET_KEY='v544-fixture-only-'+'x'*48,PUBLIC_APP_BASE_URL=origin,
                   DAIRYAI_FCM_INLINE_DISPATCH='0',REPORT_WORKER_ENABLED='0',
                   PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(ROOT/'backend'))
        server = subprocess.Popen([sys.executable,'-c',BOOT,str(port)],cwd=ROOT/'backend',env=env)
        try:
            for _ in range(300):
                if server.poll() is not None:
                    raise RuntimeError('Sandbox server failed to start')
                try:
                    with urlopen(origin+'/healthz',timeout=1): break
                except OSError: time.sleep(.2)
            else: raise RuntimeError('Sandbox server not reachable')
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None,
                                             args=['--no-sandbox','--disable-dev-shm-usage'])
                for role in ('owner','collector','farmer'):
                    for mobile in (False,True): run(browser,origin,mobile,role)
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__=='__main__': main()
