from urllib.parse import parse_qs, urlsplit
from decimal import Decimal

from test_whatsapp_magic_and_collector_password import pilot, api_token
from app.models import Customer, Dairy, DairyCenter, CenterFarmer, CenterCollector, DairyMembership, User, FarmerRefreshSession
from app.security import hash_password


def test_existing_farmer_logout_and_fresh_link(pilot):
    client, Session, ids = pilot
    owner = {'Authorization': 'Bearer '+api_token(client, 'owner@sample.invalid', 'Owner2026')}
    with Session() as db:
        db.get(Dairy, ids['dairy']).phone = '9876543211'
        db.commit()
    path = f"/api/v3/onboarding/staff/farmers/{ids['farmer']}/invite"
    def activate():
        issued = client.post(path, headers=owner)
        assert issued.status_code == 200, issued.text
        url = urlsplit(issued.json()['url'])
        assert url.path == '/farmer/activate'
        invite = parse_qs(url.query)['invite'][0]
        page = client.get(url.path, params={'invite':invite})
        assert page.status_code == 200 and page.headers['cache-control'] == 'no-store'
        assert 'referrer-policy' in page.headers
        activated = client.post('/api/v3/onboarding/invite/activate', json={'invite':invite})
        assert activated.status_code == 200, activated.text
        me = client.get('/api/v3/me', headers={'Authorization':'Bearer '+activated.json()['access_token']})
        assert me.json()['farmer_id'] == ids['farmer']
        assert me.json()['dairy_phone'] == '9876543211'
        return invite, me.json()['user_id']
    first, uid = activate()
    manifest = client.get('/farmer/manifest.webmanifest').json()
    assert manifest['id'] == '/ecosystem/farmer.html'
    assert manifest == client.get('/farmer-manifest.json').json()
    assert manifest['start_url'] == manifest['scope'] == '/farmer/'
    cookie = client.cookies.get('dairyai_farmer_refresh')
    logged_out = client.post('/api/v3/onboarding/session/logout')
    assert logged_out.status_code == 200
    assert client.post('/api/v3/onboarding/session/refresh').status_code == 401
    assert client.post('/api/v3/onboarding/invite/activate', json={'invite':first}).status_code == 401
    second, same_uid = activate()
    assert first != second and same_uid == uid
    assert client.cookies.get('dairyai_farmer_refresh') != cookie
    assert client.post('/api/v3/onboarding/session/refresh').status_code == 200
    with Session() as db:
        sessions = db.query(FarmerRefreshSession).filter_by(user_id=uid).all()
        assert len(sessions) == 2
        assert sum(s.revoked_at is not None for s in sessions) == 1


def test_centre_counts_and_edit_isolation(pilot):
    client, Session, ids = pilot
    owner = {'Authorization':'Bearer '+api_token(client, 'owner@sample.invalid', 'Owner2026')}
    other = {'Authorization':'Bearer '+api_token(client, 'other@sample.invalid', 'Other2026')}
    did, cid = ids['dairy'], ids['center']
    with Session() as db:
        db.add(CenterFarmer(dairy_id=did, center_id=cid, farmer_id=ids['farmer']))
        inactive = Customer(dairy_id=did,code='INACTIVE',name='Inactive',active=False)
        user = User(name='Collector',phone='9876543212',account_kind='COLLECTOR',password_hash=hash_password('Fixture2026'))
        db.add_all([inactive,user]); db.flush()
        db.add_all([CenterFarmer(dairy_id=did,center_id=cid,farmer_id=inactive.id),
                    DairyMembership(dairy_id=did,user_id=user.id,role='COLLECTOR'),
                    CenterCollector(dairy_id=did,center_id=cid,user_id=user.id)])
        second = DairyCenter(dairy_id=did,code='OTHER',name='Other centre')
        db.add(second);db.commit()
    response = client.get('/api/v3/owner/centres-directory',headers=owner)
    assert response.status_code == 200, response.text
    row = next(x for x in response.json()['centers'] if x['id']==cid)
    assert row['farmer_count']==1 and row['collector_count']==1
    assert client.get('/api/v3/owner/centres-directory',headers=other).json()['centers']==[]
    route = f'/api/v3/centers/{cid}'
    assert client.put(route,headers=other,json={'code':'NEW','name':'New name'}).status_code==404
    assert client.put(route,headers=owner,json={'code':'OTHER','name':'New name'}).status_code==409
    assert client.put(route,headers=owner,json={'code':'NEW','name':'New name'}).status_code==200
    changed = next(x for x in client.get('/api/v3/owner/centres-directory',headers=owner).json()['centers'] if x['id']==cid)
    assert changed['code']=='NEW' and changed['farmer_count']==1 and changed['collector_count']==1


def test_public_referral_offer_and_assets(pilot, monkeypatch):
    from app.services.referrals import code_for
    client, _, ids = pilot
    monkeypatch.setenv('DAIRYAI_PUBLIC_OWNER_TERM_FEE','120.50')
    monkeypatch.setenv('DAIRYAI_PUBLIC_FARMER_TERM_FEE','0.80')
    page = client.get('/ref/'+code_for(ids['dairy']))
    assert page.status_code == 200, page.text
    assert 'data-ref-panel="owner"' in page.text
    assert 'data-ref-panel="farmer" aria-labelledby="ref-farmer-tab" hidden' in page.text
    assert 'data-owner-fee' not in page.text
    assert '₹0.80' not in page.text and '₹120.50' not in page.text
    assert page.headers['cache-control']=='no-store'
    for url in ['/ref-assets/benefits-v440.js','/ref-assets/benefits-v440.css','/ref-assets/benefits-v433.js','/farmer/activation.js']:
        asset = client.get(url)
        assert asset.status_code == 200, asset.text[:100]
    monkeypatch.setenv('DAIRYAI_PUBLIC_OWNER_TERM_FEE','NaN')
    assert 'data-owner-fee' not in client.get('/ref/'+code_for(ids['dairy'])).text
