"""Session reason codes are diagnostic only, not new authentication credentials."""
from datetime import timedelta
from fastapi.testclient import TestClient
from app.main import app
from app.models import Customer, Dairy, FarmerRefreshSession
from app.routes import onboarding
from test_v460_farmer_passwordless import make_invite, assert_farmer, BASE, REFRESH, MIGRATE
from test_whatsapp_magic_and_collector_password import pilot
import pytest


def test_valid_credential_survives_new_browser_context_and_extends_idle_expiry(pilot):
    c, Session, ids = pilot
    assert_farmer(c,c.post(BASE+'/claim',json={'invite':make_invite(Session,ids)}))
    raw=c.cookies.get('dairyai_farmer_device')
    with Session() as db:
        row=db.query(FarmerRefreshSession).one()
        row.expires_at=onboarding.now()+timedelta(days=1)
        db.commit()
    with TestClient(app,base_url='https://my-temporary.trycloudflare.com') as new:
        new.cookies.set('dairyai_farmer_device',raw,path='/',domain='my-temporary.trycloudflare.com')
        result=new.post(REFRESH)
        assert_farmer(new,result)
        assert result.json()['identity']['farmer_id']==ids['farmer']
        assert new.cookies.get('dairyai_farmer_device')==raw
        assert 'no-store' in result.headers['cache-control']
        with Session() as db:
            assert db.query(FarmerRefreshSession).one().expires_at>onboarding.now()+timedelta(days=364)


@pytest.mark.parametrize('reason',['missing_cookie','unknown_cookie','expired','revoked','account_inactive','phone_changed','dairy_inactive'])
def test_denial_reports_precise_reason_and_never_issues_token(pilot,reason):
    c, Session, ids = pilot
    assert_farmer(c,c.post(BASE+'/claim',json={'invite':make_invite(Session,ids)}))
    with Session() as db:
        row=db.query(FarmerRefreshSession).one()
        if reason=='expired': row.expires_at=onboarding.now()-timedelta(seconds=1)
        if reason=='revoked': row.revoked_at=onboarding.now()
        if reason=='account_inactive': db.get(Customer,ids['farmer']).active=False
        if reason=='phone_changed': db.get(Customer,ids['farmer']).phone='9876543211'
        if reason=='dairy_inactive': db.get(Dairy,ids['dairy']).active=False
        db.commit()
    if reason in ('missing_cookie','unknown_cookie'):
        c.cookies.clear()
        if reason=='unknown_cookie': c.cookies.set('dairyai_farmer_device','invalid-fixture',path='/')
    result=c.post(REFRESH)
    assert result.status_code==401,result.text
    assert result.headers['x-farmer-session-reason']==reason
    assert result.headers['cache-control']=='no-store'
    assert len(result.headers['x-request-id'])==16
    assert 'access_token' not in result.json()
    if reason not in ('missing_cookie','unknown_cookie'):
        # An older client might call the migration endpoint without understanding
        # the reason. It cannot override a known denied current credential.
        assert c.post(MIGRATE).status_code==401
