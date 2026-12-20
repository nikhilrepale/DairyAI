"""Deploy one exact Git SHA to the explicitly selected Render service."""
import argparse
import json
import os
import re
import time
import urllib.request
from urllib.parse import urlsplit

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def fetch(url, key=None, body=None):
    headers={'Accept':'application/json'}
    if key: headers['Authorization']='Bearer '+key
    if body is not None: headers['Content-Type']='application/json'
    request=urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers=headers)
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as response:
        return json.load(response)

def origin(value):
    p=urlsplit(value)
    if (p.scheme!='https' or not p.hostname or p.username or p.password or p.path not in ('','/')
            or p.query or p.fragment):
        raise SystemExit('Expected a bare HTTPS origin')
    return value.rstrip('/')

def validate():
    stage=origin(os.environ['STAGING_URL']);prod=origin(os.environ['PRODUCTION_URL'])
    s=os.environ['STAGING_SERVICE_ID'];p=os.environ['PRODUCTION_SERVICE_ID']
    sha=os.environ['GITHUB_SHA']
    if urlsplit(stage).hostname==urlsplit(prod).hostname or s==p:
        raise SystemExit('Staging and production must be distinct')
    if not all(re.fullmatch(r'srv-[a-zA-Z0-9]+', x) for x in (s,p)) or not re.fullmatch(r'[a-f0-9]{40}',sha):
        raise SystemExit('Invalid Render service ID or Git SHA')
    return stage,prod,s,p,sha

def verify(base,sha):
    version=fetch(base+'/api/version')
    if version.get('commit')!=sha or not version.get('assets') or 'MISSING' in version['assets'].values():
        raise SystemExit('Application version does not match release SHA or assets missing')
    if fetch(base+'/healthz').get('status')!='ok':
        raise SystemExit('Application health check failed')
    print('Verified deployment SHA',sha)

def main():
    p=argparse.ArgumentParser();p.add_argument('target',choices=['staging','production']);p.add_argument('--verify-only',action='store_true');args=p.parse_args()
    stage,prod,s,p,sha=validate()
    base,service=(stage,s) if args.target=='staging' else (prod,p)
    if args.verify_only:
        verify(base,sha);return
    key=os.environ['RENDER_API_KEY']
    endpoint='https://api.render.com/v1/services/'+service
    info=fetch(endpoint,key)
    # Render service metadata is checked before triggering deployment.
    if info.get('id')!=service or origin(info.get('serviceDetails',{}).get('url',''))!=base:
        raise SystemExit('Configured Render URL does not match service metadata')
    result=fetch(endpoint+'/deploys',key,{'commitId':sha})
    deploy_id=result.get('id','')
    if not re.fullmatch(r'dep-[a-zA-Z0-9]+',deploy_id):
        raise SystemExit('No deploy ID returned')
    print('Waiting for deployment',deploy_id)
    deadline=time.monotonic()+1800
    while time.monotonic()<deadline:
        deploy=fetch(endpoint+'/deploys/'+deploy_id,key)
        status=deploy.get('status')
        if status=='live':
            if (deploy.get('commit') or {}).get('id')!=sha:
                raise SystemExit('Render deployed the wrong commit')
            verify(base,sha);return
        if status in {'build_failed','update_failed','pre_deploy_failed','canceled','deactivated'}:
            raise SystemExit('Render deployment failed: '+status)
        time.sleep(15)
    raise SystemExit('Render deployment did not become live in time')

if __name__=='__main__':main()
