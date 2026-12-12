"""Authenticate synthetic fixtures against an explicitly isolated HTTPS target."""
import json, os, pathlib, urllib.request, urllib.parse
from getpass import getpass

def origin(value):
    p=urllib.parse.urlsplit(value)
    if p.scheme!='https' or not p.hostname or p.username or p.password or p.path not in ('','/') or p.query or p.fragment or p.hostname in ('localhost','127.0.0.1','::1'):
        raise SystemExit('Use an isolated HTTPS origin')
    return p

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def main():
    base=origin(os.environ['BASE_URL']); prod=origin(os.environ['PRODUCTION_URL'])
    if base.hostname==prod.hostname or os.getenv('STAGING_CONFIRM')!='I_UNDERSTAND': raise SystemExit('Staging safety gate failed')
    root=pathlib.Path(__file__).resolve().parents[1]
    fixture=json.loads((root/'scripts/fixtures.local.json').read_text())
    if fixture.get('synthetic') is not True: raise SystemExit('Synthetic fixtures required')
    password=os.getenv('LOAD_TEST_PASSWORD') or getpass('Synthetic password: ')
    opener=urllib.request.build_opener(NoRedirect())
    def login(email,code):
        if not email.startswith('k6test-') or not email.endswith('@example.invalid') or not code.startswith('K6TEST'): raise SystemExit('Non-test account rejected')
        req=urllib.request.Request(base.geturl().rstrip('/')+'/api/auth/login',data=json.dumps(dict(identifier=email,password=password,dairy_code=code)).encode(),headers={'Content-Type':'application/json'})
        with opener.open(req,timeout=30) as response: return json.load(response)['access_token']
    tenants=[]
    for f in fixture['dairies']:
        code=f['dairy_code']; tenants.append(dict(dairy_code=code,owner_token=login(f['owner_email'],code),collector_tokens=[login(e,code) for e in f['collector_emails']],farmer_token=login(f['farmer_email'],code),farmer_id=f['farmer_id'],farmer_ids=f['farmer_ids'],billing_period_id=f['billing_period_id']))
    target=root/'config/tenants.local.json'; target.write_text(json.dumps(tenants),encoding='utf-8'); print(f'Authenticated {len(tenants)} synthetic dairies. Keep {target.name} private.')
if __name__=='__main__': main()
