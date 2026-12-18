"""V3.13: immutable eligible-litre awards, broadcasts and one-step collector provisioning."""
import sys
from datetime import date, timedelta
from decimal import Decimal
import pytest


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL',f'sqlite:///{tmp_path / "v313.db"}')
    monkeypatch.setenv('JWT_SECRET_KEY','v313-secret-'+'s'*60)
    monkeypatch.setenv('OTP_HASH_PEPPER','v313-otp-pepper-'+'q'*60)
    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.setenv('OTP_DEV_ECHO','1')
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','http://localhost:8000')
    for module in list(sys.modules):
        if module=='app' or module.startswith('app.'):
            del sys.modules[module]
    from app.database import Base, engine, SessionLocal
    from app import models  # noqa
    from app.main import app
    from fastapi.testclient import TestClient
    Base.metadata.create_all(engine)
    with TestClient(app) as client:
        r=client.post('/api/auth/register',json={'dairy_name':'Test Dairy','dairy_code':'TESTFARM',
               'name':'Owner','email':'owner313@test.invalid','password':'secure-test-password-123456'})
        assert r.status_code==201,r.text
        owner={'Authorization':'Bearer '+r.json()['access_token']}
        did=r.json()['dairy']['id']
        from app.models import PlatformAdministrator, User
        with SessionLocal() as db:
            u=db.query(User).filter_by(email='owner313@test.invalid').one()
            db.add(PlatformAdministrator(user_id=u.id,active=True));db.commit()
        login=client.post('/api/platform/login',json={'identifier':'owner313@test.invalid','password':'secure-test-password-123456'})
        assert login.status_code==200,login.text
        platform={'Authorization':'Bearer '+login.json()['access_token']}
        yield client, SessionLocal, did, owner, platform
    engine.dispose()


def seed_farmer(db, did, code='F1', phone='9876543210'):
    from app.models import Customer
    person=Customer(dairy_id=did,code=code,name='A farmer',phone=phone,active=True)
    db.add(person);db.flush();return person


def seed_rows(db, did, farmer, rows):
    from app.models import ScanRow, ScanBatch
    batch=ScanBatch(dairy_id=did,kind='milk',filename='v313-seed')
    db.add(batch);db.flush()
    for day,qty in rows:
        db.add(ScanRow(dairy_id=did,batch_id=batch.id,customer_id=farmer.id,
            quantity=qty,approved=True,collection_date=day,
            rate_per_litre=Decimal('40'),calculated_amount=Decimal(str(qty))*40,
            fat=4.2,snf=8.5,milk_type='cow',session='morning'))
    db.commit()


def body(fid, kind, start, end, payout_start, payout_end, rate='1'):
    return {'farmer_id':fid,'kind':kind,'description':'Test bonus',
       'period_start':str(start),'period_end':str(end),
       'payout_start':str(payout_start),'payout_end':str(payout_end),'per_litre':rate}


def award(client, owner, payload):
    d=client.post('/api/v2/bonus/draft',headers=owner,json=payload)
    assert d.status_code==201,d.text
    a=client.post(f'/api/v2/bonus/{d.json()["id"]}/approve',headers=owner)
    assert a.status_code==200,a.text
    return a.json()


def test_special_then_year_end_skips_awarded_rows(pilot):
    client, SessionLocal, did, owner,_=pilot
    with SessionLocal() as db:
        f=seed_farmer(db,did)
        seed_rows(db,did,f,[(date(2025,3,2),8.5),(date(2025,11,3),7.5)])
        fid=f.id
    a=award(client,owner,body(fid,'SPECIAL',date(2025,1,1),date(2025,6,30),date(2026,1,1),date(2026,1,10)))
    assert a['litres']=='8.5' or Decimal(a['litres'])==Decimal('8.5')
    before=client.post('/api/v2/bonus/preview',headers=owner,
        json=body(fid,'YEAR_END',date(2025,1,1),date(2025,12,31),date(2026,1,11),date(2026,1,20)))
    assert before.status_code==200,before.text
    assert Decimal(before.json()['eligible_litres'])==Decimal('7.5')
    assert before.json()['excluded_rows']==1
    end=award(client,owner,body(fid,'YEAR_END',date(2025,1,1),date(2025,12,31),date(2026,1,11),date(2026,1,20)))
    assert Decimal(end['amount'])==Decimal('7.50')
    later=client.post('/api/v2/bonus/preview',headers=owner,
        json=body(fid,'YEAR_END',date(2025,1,1),date(2025,12,31),date(2026,2,1),date(2026,2,10)))
    assert later.status_code==200
    assert Decimal(later.json()['eligible_litres'])==0
    assert later.json()['excluded_rows']==2
    from app.models import MilkBonusAllocation
    with SessionLocal() as db: assert db.query(MilkBonusAllocation).filter_by(dairy_id=did).count()==2
    history=client.get(f'/api/v2/bonus/farmers/{fid}',headers=owner)
    assert history.status_code==200 and len(history.json()['awards'])==2


def test_bonus_in_target_terms_and_replay_blocked(pilot):
    client,SessionLocal,did,owner,_=pilot
    with SessionLocal() as db:
        farmer=seed_farmer(db,did);seed_rows(db,did,farmer,[(date(2025,9,1),12)])
        fid=farmer.id
    result=award(client,owner,body(fid,'SPECIAL',date(2025,8,1),date(2025,9,30),date(2026,1,11),date(2026,1,20),'2'))
    from app.services.settlements import SettlementService
    with SessionLocal() as db:
        a=SettlementService(db,did).term_preview(date(2026,1,11),date(2026,1,20))['bills'][0]
        b=SettlementService(db,did).term_preview(date(2026,1,1),date(2026,1,10))['bills'][0]
        assert Decimal(a['annual_rebate'])==24
        assert Decimal(a['special_bonus'])==24
        assert Decimal(b['annual_rebate'])==0
        assert a['has_activity']
    replay=client.post(f'/api/v2/bonus/{result["id"]}/approve',headers=owner)
    assert replay.status_code==409


def test_legacy_year_rebate_protected_from_reuse(pilot):
    client,SessionLocal,did,owner,_=pilot
    from app.models import AnnualMilkRebate
    with SessionLocal() as db:
        f=seed_farmer(db,did);seed_rows(db,did,f,[(date(2024,4,1),5)])
        fid=f.id
        uid=db.query(AnnualMilkRebate).first()
        from app.models import User
        ownerid=db.query(User).filter_by(email='owner313@test.invalid').one().id
        db.add(AnnualMilkRebate(dairy_id=did,customer_id=fid,year=2024,per_litre=1,
            payout_start=date(2024,12,21),payout_end=date(2024,12,31),
            litres_snapshot=5,amount_snapshot=5,status='APPROVED',created_by=ownerid))
        db.commit()
    out=client.post('/api/v2/bonus/preview',headers=owner,
        json=body(fid,'YEAR_END',date(2024,1,1),date(2024,12,31),date(2026,2,1),date(2026,2,10)))
    assert out.status_code==200 and Decimal(out.json()['eligible_litres'])==0


def test_broadcast_scoped_to_one_farmer_and_authorized_only(pilot):
    client, SessionLocal, did, owner, admin=pilot
    from app.models import User, DairyMembership, V3FarmerLogin, Dairy, CenterFarmer, DairyCenter
    from app.security import hash_password, create_access_token
    with SessionLocal() as db:
        f1=seed_farmer(db,did)
        f2=seed_farmer(db,did,code='F2',phone='9876543211')
        center=DairyCenter(dairy_id=did,code='C1',name='Center');db.add(center);db.flush()
        db.add(CenterFarmer(dairy_id=did,center_id=center.id,farmer_id=f1.id))
        u=User(name='Farmer',phone='9876543210',password_hash=hash_password('test-farmer-long-password'))
        db.add(u);db.flush();db.add(DairyMembership(dairy_id=did,user_id=u.id,role='FARMER'))
        db.add(V3FarmerLogin(dairy_id=did,user_id=u.id,farmer_id=f1.id))
        token=create_access_token(u.id,did)
        db.commit();fid1=f1.id;centerid=center.id
    farmer_header={'Authorization':'Bearer '+token}
    denied=client.post('/api/v3/messages/send',headers=farmer_header,json={'message':'Unauthorized'})
    assert denied.status_code==403
    sent=client.post('/api/v3/messages/send',headers=owner,json={'message':'दिवाळीच्या शुभेच्छा','center_id':centerid})
    assert sent.status_code==201,sent.text
    assert sent.json()['recipients']==1
    got=client.get('/api/v3/messages/mine',headers=farmer_header)
    assert got.status_code==200 and len(got.json()['messages'])==1
    allfarms=client.post('/api/v3/messages/send',headers=owner,json={'message':'All farmers'})
    assert allfarms.status_code==201 and allfarms.json()['recipients']==2
    assert len(client.get('/api/v3/messages/mine',headers=farmer_header).json()['messages'])==2


def test_platform_collector_otp_and_auto_center_assignment(pilot,monkeypatch):
    monkeypatch.setenv('COLLECTOR_OTP_ENABLED','1')
    client,SessionLocal,did,owner,admin=pilot
    root=f'/api/platform/dairies/{did}/setup'
    forbidden=client.post(root+'/centers',headers=owner,json={'name':'Center One','code':'C01'})
    assert forbidden.status_code in (401,403)
    center=client.post(root+'/centers',headers=admin,json={'name':'Center One','code':'C01'})
    assert center.status_code==201,center.text
    cid=center.json()['id']
    user=client.post(root+'/collectors',headers=admin,json={'name':'Collector One','phone':'9876543210','center_id':cid,'password':'Fixture2026'})
    assert user.status_code==201,user.text
    assert user.json()['login_method']=='PASSWORD'
    otp=client.post('/api/auth/collector-otp/start',json={'phone':'9876543210','dairy_code':'TESTFARM'})
    assert otp.status_code==200,otp.text
    verified=client.post('/api/auth/collector-otp/verify',json={'challenge_id':otp.json()['challenge_id'],
                                                               'code':otp.json()['dev_otp']})
    assert verified.status_code==200,verified.text
    second=client.post('/api/auth/collector-otp/verify',json={'challenge_id':otp.json()['challenge_id'],
                                                             'code':otp.json()['dev_otp']})
    assert second.status_code==401
    collector={'Authorization':'Bearer '+verified.json()['access_token']}
    added=client.post('/api/v3/collector/farmers',headers=collector,json={'name':'New Farmer',
                   'code':'NEW1','phone':'9876543211'})
    assert added.status_code==201,added.text
    assert added.json()['center_id']==cid
    from app.models import CenterFarmer
    with SessionLocal() as db:
        row=db.query(CenterFarmer).filter_by(dairy_id=did,farmer_id=added.json()['id']).one()
        assert row.center_id==cid
    assert client.post('/api/v3/messages/send',headers=collector,json={'message':'No permission'}).status_code==403


def test_invalid_payout_term_and_future_year_blocked(pilot):
    client,SessionLocal,did,owner,_=pilot
    with SessionLocal() as db:
        f=seed_farmer(db,did);seed_rows(db,did,f,[(date(2025,1,2),5)]);fid=f.id
    bad=client.post('/api/v2/bonus/preview',headers=owner,
        json=body(fid,'YEAR_END',date(2025,1,1),date(2025,12,31),date(2026,1,1),date(2026,1,9)))
    assert bad.status_code==422
    future=client.post('/api/v2/bonus/draft',headers=owner,
        json=body(fid,'YEAR_END',date(2027,1,1),date(2027,12,31),date(2028,1,1),date(2028,1,10)))
    assert future.status_code==409  # Future year has no eligible approved milk


def test_zero_value_bonus_rejected_without_consuming_litres(pilot):
    client,SessionLocal,did,owner,_=pilot
    with SessionLocal() as db:
        farmer=seed_farmer(db,did);seed_rows(db,did,farmer,[(date(2025,1,2),1)]);fid=farmer.id
    zero=client.post('/api/v2/bonus/preview',headers=owner,
        json=body(fid,'YEAR_END',date(2025,1,1),date(2025,12,31),date(2026,1,1),date(2026,1,10),'0'))
    assert zero.status_code==422
    too_small=client.post('/api/v2/bonus/draft',headers=owner,
        json=body(fid,'YEAR_END',date(2025,1,1),date(2025,12,31),date(2026,1,1),date(2026,1,10),'0.0001'))
    assert too_small.status_code==422
    from app.models import MilkBonusAllocation
    with SessionLocal() as db:assert db.query(MilkBonusAllocation).filter_by(dairy_id=did).count()==0
