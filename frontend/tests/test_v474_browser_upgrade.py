"""Actual Chromium service-worker upgrade on one origin, real IndexedDB, synthetic API.
Set OLD_FRONTEND to a real v471/v472/v473 frontend directory.
No live dairy or network access required.
"""
import os
import json
import threading
import mimetypes
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

NEW=Path(__file__).resolve().parents[1]
OLD=Path(os.environ['OLD_FRONTEND'])
ALIASES={'/':'index.html','/owner/':'index.html','/collector/':'ecosystem/collector.html',
         '/farmer/':'ecosystem/farmer.html','/owner/manifest.webmanifest':'manifest.json',
         '/collector/manifest.webmanifest':'ecosystem/collector-manifest.json',
         '/farmer/manifest.webmanifest':'ecosystem/farmer-manifest.json',
         '/farmer-manifest.json':'ecosystem/farmer-manifest.json'}
OLD_KEYS={'/owner/':'owner_html','/collector/':'collector_html','/farmer/':'farmer_html',
          '/app.js':'owner_dashboard','/owner-offline.js':'owner_offline','/owner-adaptive.css':'owner_adaptive_css',
          '/pwa-update.js':'update_manager','/ecosystem/collector-fast.js':'collector_login',
          '/ecosystem/collector-offline.js':'collector_offline','/ecosystem/app.js':'farmer_dashboard',
          '/ecosystem/sync-policy.js':'sync_policy'}
def release(root):
    import re
    return re.search(r"const RELEASE='(\d+)'",(root/'pwa-update.js').read_text()).group(1)
def version(root,ready):
    digests={'/'+str(p.relative_to(root)):sha256(p.read_bytes()).hexdigest()[:12]
             for p in root.rglob('*') if p.is_file() and p.suffix in ('.html','.js','.css','.json','.png','.svg')}
    for alias,filename in ALIASES.items():
        if '/'+filename in digests:digests[alias]=digests['/'+filename]
    return dict(pwa_release=release(root),release=release(root),schema_ready=ready,shell_ready=True,
                offline_payload_versions=[1,2],assets={key:digests[url] for url,key in OLD_KEYS.items()},
                shell_assets=digests)

def main():
    state={'root':OLD,'ready':True,'version_calls':0}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_GET(self):
            path=urlsplit(self.path).path
            if path=='/api/version':
                state['version_calls']+=1
                return self.send_data(200,json.dumps(version(state['root'],state['ready'])).encode(),'application/json')
            if path=='/api/v3/push/sw-config.js':
                return self.send_data(200,b'self.DAIRYAI_FIREBASE_CONFIG=null;','application/javascript')
            if path.startswith('/api/'):return self.send_data(401,b'{"detail":"fixture sign-in required"}','application/json')
            f=state['root']/ALIASES.get(path,path.lstrip('/'))
            if not f.is_file():return self.send_data(404,b'missing','text/plain')
            return self.send_data(200,f.read_bytes(),mimetypes.guess_type(str(f))[0] or 'application/octet-stream')
        def do_POST(self):self.send_data(401,b'{"detail":"fixture sign-in required"}','application/json')
        def send_data(self,status,body,kind):
            self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(body)));self.end_headers()
            try:self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin='http://127.0.0.1:'+str(server.server_port)
    old_release=release(OLD)
    target=release(NEW)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,args=['--no-sandbox'])
            context=browser.new_context(viewport={'width':360,'height':800})
            owner=context.new_page()
            owner.goto(origin+'/owner/',wait_until='domcontentloaded')
            owner.wait_for_function('!!window.DairyAIUpdate',polling=100)
            print('old manager loaded',flush=True)
            owner.evaluate('navigator.serviceWorker.ready.then(()=>true)')
            owner.reload(wait_until='domcontentloaded')
            for _ in range(4):
                if owner.evaluate('!!navigator.serviceWorker.controller'): break
                owner.wait_for_timeout(1000)
                owner.reload(wait_until='domcontentloaded')
            print('initial controller',owner.evaluate('({control:!!navigator.serviceWorker.controller,version:window.DairyAIUpdate?.version})'),flush=True)
            owner.wait_for_function('!!navigator.serviceWorker.controller && !!window.DairyAIUpdate',polling=100)
            print('prior owner controlled',flush=True)
            pages=[owner]
            for role in ('collector','farmer'):
                p=context.new_page()
                p.goto(origin+'/'+role+'/',wait_until='domcontentloaded')
                p.wait_for_function('!!window.DairyAIUpdate && !!navigator.serviceWorker.controller',polling=100)
                pages.append(p)
            collector,farmer=pages[1:]
            print('all previous role tabs open',flush=True)
            for p in pages:
                assert p.evaluate('DairyAIUpdate.version')==old_release
            # Seed separate durable records using the actual previous store implementations.
            op={"id":"old-owner-request","path":"/api/v3/owner/workflow/manual","body":{"client_request_id":"old-owner-request","quantity_litres":"8.125"},"error":"review"}
            before_owner=owner.evaluate("""async op=>{const s=DairyAIOwnerOffline;await s.queueWrite('upgrade-scope',op);await s.queueWrite('other-scope',{...op,id:'other'});await s.draftWrite('upgrade-scope','draft',{key:'draft',litres:'3.50'});return [await s.queueList('upgrade-scope'),await s.draftList('upgrade-scope'),await s.queueList('other-scope')]}""",op)
            before_collector=collector.evaluate("""async()=>{const s=DairyAICollectorOffline;
                await s.put('pending',{key:'old-milk',scope:'upgrade-scope',client_request_id:'old-c-req',quantity_litres:'7.125',status:'QUEUED'});
                await s.put('drafts',{key:'old-draft',scope:'upgrade-scope',quantity_litres:'4.000'});
                await s.put('feed_pending',{key:'old-feed',scope:'upgrade-scope',client_request_id:'old-feed-req'});
                return [await s.pending('upgrade-scope'),await s.allDrafts('upgrade-scope'),await s.feedPending('upgrade-scope')]}""")
            farmer.evaluate("DairyAIFarmerOffline.put('upgrade-scope','bill',{amount:'123.45'})")
            for p in pages:
                # The fixture opens the real app in a browser, not an already
                # installed PWA. Dismiss the separate first-use install dialog.
                p.evaluate("window.DairyAIInstall?.suppress()")
                p.evaluate("document.activeElement?.blur()")
                p.evaluate("window.testMessageLog=[]; navigator.serviceWorker.addEventListener('message', e=>{window.testMessageLog.push(e.data?.type)}); navigator.serviceWorker.addEventListener('controllerchange',()=>window.testMessageLog.push('controllerchange'))")
            # Simulated session idle state only. Actual role guards have separate unit coverage.
            owner.evaluate("window.DairyAIUpdateGuard=async()=>({home:true,blocked:false})")
            collector.evaluate("window.DairyAIUpdateGuard=async()=>({home:true,blocked:false})")
            farmer.evaluate("window.DairyAIUpdateGuard=async()=>({home:true,blocked:window.testEditing!==false})")
            diagnostic=context.new_page();diagnostic.goto(origin+'/api/version')
            # Emulate a deployment whose migration is not yet complete.
            state.update(root=NEW,ready=False)
            owner.bring_to_front()
            owner.evaluate("navigator.serviceWorker.getRegistration('/').then(r=>r.update()).catch(()=>null)")
            owner.wait_for_function("navigator.serviceWorker.getRegistration('/').then(r=>!r.installing&&!r.waiting)",timeout=30000,polling=100)
            assert owner.evaluate('DairyAIUpdate.version')==old_release
            print('old release remains active',flush=True)
            # Migration complete; browser detects the new worker, which must stage all assets.
            state['ready']=True
            owner.evaluate("navigator.serviceWorker.getRegistration('/').then(r=>r.update()).catch(()=>null)")
            owner.wait_for_function("navigator.serviceWorker.getRegistration('/').then(r=>!!r.waiting)",timeout=40000,polling=100)
            owner.wait_for_timeout(800)
            assert owner.evaluate('DairyAIUpdate.version')==old_release
            print('old release remains active',flush=True)
            assert farmer.evaluate('DairyAIUpdate.version')==old_release
            # Leave the JSON tab open. Once the busy role becomes idle, the old
            # manager retries automatically; do not close the tabs or click update.
            for p in pages:
                p.evaluate("window.DairyAIInstall?.suppress();document.activeElement?.blur()")
            farmer.evaluate('window.testEditing=false')
            print('busy guard released',flush=True)
            owner.bring_to_front()
            owner.evaluate("window.dispatchEvent(new Event('focus'))")
            # Older installed clients cannot be patched retroactively. Try the
            # automatic path first; also test the supported close/reopen
            # recovery if the prior browser misses controllerchange.
            automatic=True
            try:
                for p in pages:
                    p.wait_for_function(f"window.DairyAIUpdate?.version==='{target}'",timeout=15000,polling=100)
            except Exception:
                automatic=False
                print('Old running views did not all reload; exercising natural close/reopen.',flush=True)
                for p in pages:p.close()
                diagnostic.close()
                pages=[]
                for role in ('owner','collector','farmer'):
                    p=context.new_page();p.goto(origin+'/'+role+'/',wait_until='domcontentloaded')
                    p.wait_for_function(f"window.DairyAIUpdate?.version==='{target}'",timeout=30000,polling=100)
                    pages.append(p)
                owner,collector,farmer=pages
                diagnostic=context.new_page();diagnostic.goto(origin+'/api/version')
            after_owner=owner.evaluate("""async()=>{const s=DairyAIOwnerOffline;return [await s.queueList('upgrade-scope'),await s.draftList('upgrade-scope'),await s.queueList('other-scope')]}""")
            after_collector=collector.evaluate("""async()=>{const s=DairyAICollectorOffline;return [await s.pending('upgrade-scope'),await s.allDrafts('upgrade-scope'),await s.feedPending('upgrade-scope')]}""")
            assert after_owner==before_owner,(before_owner,after_owner)
            assert after_collector==before_collector,(before_collector,after_collector)
            assert farmer.evaluate("DairyAIFarmerOffline.get('upgrade-scope','bill')")=={'amount':'123.45'}
            assert diagnostic.url.endswith('/api/version')
            for p in pages:
                assert p.locator('#dairyai-version-label').inner_text()==f'DairyAI v{target}'
            # Assets come from the verified new shell, not the old UI.
            assert 'v473-report-breakdown' in owner.evaluate(f"fetch('/app.js?v={target}').then(r=>r.text())")
            context.close();browser.close()
            print(f'Chromium {old_release} → {target}: all three roles updated ({"automatic live handover" if automatic else "normal close/reopen"}); migration blocked then ready, owner and collector queues/drafts and farmer cache unchanged.')
    finally:server.shutdown();server.server_close()

if __name__=='__main__':main()
