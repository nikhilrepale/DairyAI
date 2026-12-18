"""Exercise Admin -> Owner -> Collector on a local *development* DairyAI instance.

This creates ONE synthetic center, farmer and collector and posts ONE synthetic milk
entry. Use only on a disposable LOCAL database. It does not edit real farmer data.

python -m scripts.local_three_role_smoke --apply --confirm LOCAL_PILOT
"""
from __future__ import annotations

import argparse
import getpass
import os
import secrets
from datetime import date
from urllib.parse import urlsplit, parse_qs
from uuid import uuid4
import requests


def flow(send, *, admin_email, admin_password, owner_email, owner_password):
    """API-level regression; send(method, path, payload=None, token=None) returns JSON."""
    admin = send('POST', '/api/platform/login',
                 {'identifier':admin_email,'password':admin_password})['access_token']
    owner = send('POST', '/api/auth/login',
                 {'identifier':owner_email,'password':owner_password})['access_token']
    tenant = send('GET','/api/v3/me', token=owner)
    assert tenant['role'] == 'OWNER', f"Wrong owner role: {tenant['role']}"
    dairies = send('GET','/api/platform/dairies',token=admin)['dairies']
    dairy = next(d for d in dairies if d['id'] == tenant['dairy_id'])

    # Unique synthetic data; never reuse an existing farmer's code or phone.
    suffix = uuid4().hex[:9].upper()
    center = send('POST','/api/v3/centers', {'code': 'T'+suffix[:7],
                  'name':'Local Smoke Center'},token=owner)
    farmer = send('POST','/api/v3/owner/farmers',{
        'code':'T'+suffix, 'name':'Local Test Farmer', 'milk_category':'COW1',
        'bachat_per_litre':'0','center_id':center['id'],'verified':False},token=owner)
    phone = '9' + ''.join(str(secrets.randbelow(10)) for _ in range(9))
    collector_pin = ''.join(secrets.SystemRandom().sample('013456789', 4))
    while collector_pin == phone[-4:] or collector_pin in '0123456789' or collector_pin in '9876543210':
        collector_pin = ''.join(secrets.SystemRandom().sample('013456789', 4))
    collector = send('POST','/api/v3/owner/collectors',{
        'name':'Local Test Collector','phone':phone,'center_id':center['id']},token=owner)
    invitation = send('POST',f"/api/v3/owner/collectors/{collector['user_id']}/invite",token=owner)
    invite = parse_qs(urlsplit(invitation['url']).fragment)['invite'][0]
    send('POST','/api/staff-activation/activate',{'invite':invite,'pin':collector_pin,'confirm_pin':collector_pin})
    collector_token = send('POST','/api/auth/collector-otp/password-login',{
        'phone':phone,'dairy_code':dairy['code'],'password':collector_pin})['access_token']
    device = send('GET','/api/v3/collector/offline/bootstrap',token=collector_token)
    assert device['center']['id'] == center['id']
    assert any(f['id'] == farmer['id'] for f in device['farmers'])

    day = date.today().isoformat()
    request_id = str(uuid4())
    entry = {'client_request_id':request_id,'farmer_id':farmer['id'],
             'collection_date':day,'shift':'morning','milk_type':'cow',
             'quantity_litres':'8.500','operation':'CREATE'}
    payload = {'entries':[entry]}
    posted = send('POST','/api/v3/collector/collections/batch',payload,token=collector_token)
    retried = send('POST','/api/v3/collector/collections/batch',payload,token=collector_token)
    assert posted['confirmed'] == 1 and retried['confirmed'] == 1, (posted, retried)
    first_id = posted['results'][0]['record']['id']
    retry_id = retried['results'][0]['record']['id']
    assert first_id == retry_id, 'Duplicate retry created a new milk record'

    register = send('GET', f'/api/v3/owner/workflow/register?stage=CHECK&collection_date={day}&shift=morning',token=owner)
    assert any(r['id'] == first_id for r in register['rows']), 'Collector entry missing in owner review'
    report = {'dairy':dairy['code'],'center_id':center['id'],'farmer_id':farmer['id'],
              'collector_id':collector['user_id'],'collection_id':first_id,
              'checks':['admin login','owner login','tenant separation','center',
                        'farmer','collector invitation/PIN login','offline directory',
                        'idempotent milk save','owner CHECK visibility']}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:8000')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--confirm', default='')
    args = parser.parse_args()
    host = urlsplit(args.base_url).hostname
    if host not in ('localhost','127.0.0.1','::1'):
        parser.error('Refusing non-loopback URL')
    if os.getenv('DAIRYAI_ENV','') != 'development':
        parser.error('Requires DAIRYAI_ENV=development')
    from app.database import engine
    target = engine.url
    if (target.get_backend_name() != 'postgresql' or target.host not in ('postgres','127.0.0.1','localhost')
            or target.database != 'dairyai_local'):
        parser.error('Refusing to create synthetic records outside local dairyai_local PostgreSQL')
    if not args.apply or args.confirm != 'LOCAL_PILOT':
        parser.error('Synthetic data writes require --apply --confirm LOCAL_PILOT')
    print('This creates test records in LOCAL PostgreSQL only. Do not use on a real dairy.')
    owner_email = input('Owner email: ').strip()
    owner_password = getpass.getpass('Owner password: ')
    admin_email = input('Platform admin email: ').strip()
    admin_password = getpass.getpass('Platform admin password: ')
    session = requests.Session()
    def send(method, path, data=None, token=None):
        response = session.request(method,args.base_url.rstrip('/')+path,
                headers={'Authorization':'Bearer '+token} if token else None,
                json=data,timeout=20)
        if not response.ok:
            raise RuntimeError(f'{method} {path}: HTTP {response.status_code}: {response.text[:450]}')
        return response.json()
    result = flow(send, admin_email=admin_email,admin_password=admin_password,
                  owner_email=owner_email,owner_password=owner_password)
    print('PASS: ' + ', '.join(result['checks']))
    print('Synthetic IDs:', {k:v for k,v in result.items() if k.endswith('_id')})

if __name__ == '__main__':
    main()
