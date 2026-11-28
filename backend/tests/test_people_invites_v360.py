"""V360: dairy-scoped farmer WhatsApp invitation, collector-centre enforcement,
          and owner-managed collector provisioning without a known password."""
from urllib.parse import parse_qs, urlsplit
from test_ecosystem_flow import env, setup


def test_collector_creates_farmer_and_can_issue_only_own_centre_invite(env, monkeypatch):
    owner, actors, farmer, other = setup(env)
    monkeypatch.setenv('PUBLIC_APP_BASE_URL', 'https://dairyai-test.example')
    made = env.post('/api/v3/collector/farmers', headers=actors['COLLECTOR'], json={
        'code': '9001', 'name': 'Farmer for invite', 'phone': '9876543210',
        'village': 'Test Village', 'milk_category': 'COW1'})
    assert made.status_code == 201, made.text
    fid = made.json()['id']
    url = f'/api/v3/onboarding/staff/farmers/{fid}/invite'
    result = env.post(url, headers=actors['COLLECTOR'])
    assert result.status_code == 200, result.text
    body = result.json()
    assert body['phone'] == '9876543210'
    assert body['url'].startswith('https://dairyai-test.example/onboarding/join.html?invite=')
    old = parse_qs(urlsplit(body['url']).query)['invite'][0]
    assert len(old) > 30
    second = env.post(url, headers=actors['COLLECTOR'])
    assert second.status_code == 200, second.text
    assert second.json()['url'] != body['url']
    # Optional link-only activation does not require an SMS provider.
    monkeypatch.setenv('FARMER_MAGIC_LINK_ENABLED','1')
    active_token=parse_qs(urlsplit(second.json()['url']).query)['invite'][0]
    activated=env.post('/api/v3/onboarding/invite/activate',json={'invite':active_token})
    assert activated.status_code == 200,activated.text
    assert activated.json()['role']=='FARMER'
    assert env.post('/api/v3/onboarding/invite/activate',json={'invite':active_token}).status_code==401
    # Even if a farmer can list their own data, they cannot create invites.
    assert env.post(url, headers=actors['FARMER']).status_code == 403
    # Cannot issue an invitation for a farmer in another assigned centre.
    c2 = env.post('/api/v3/centers', headers=owner, json={'code':'C2','name':'West Centre'}).json()['id']
    assert env.put(f'/api/v3/centers/{c2}/farmers/{fid}', headers=owner).status_code == 200
    assert env.post(url, headers=actors['COLLECTOR']).status_code == 404
    assert env.post(url, headers=owner).status_code == 200


def test_owner_can_provision_collector_without_password(env):
    owner, actors, _, _ = setup(env)
    from app.database import SessionLocal
    from app.models import DairyCenter, User
    with SessionLocal() as db:
        center = db.query(DairyCenter).first()
        center_id = center.id
    req={'employee_code':'C-360','full_name':'Test Milk Collector',
         'phone':'9876543211','role':'MILK_COLLECTOR','monthly_salary':'3000',
         'center_id':center_id,'active':True}
    created=env.post('/api/v2/payroll/collector-workers',headers=owner,json=req)
    assert created.status_code==201,created.text
    user_id=created.json()['collector_user_id']
    with SessionLocal() as db:
        user=db.get(User,user_id)
        assert user.phone=='9876543211'
        assert user.password_hash and '9876543211' not in user.password_hash
    # No owner-set password was provisioned for an unauthorized direct login.
    denied=env.post('/api/auth/login',json={'identifier':'9876543211',
                                           'dairy_code':'D01','password':'123456'})
    assert denied.status_code in (401,403,422),denied.text
