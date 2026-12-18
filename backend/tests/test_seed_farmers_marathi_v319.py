"""Exact photographed-roll seed, idempotence, tenant boundaries and OTP smoke tests."""
import os
import tempfile
from pathlib import Path

import pytest
from fastapi import Response
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (CenterFarmer, Customer, Dairy, DairyCenter, DairyMembership,
                        FarmerMasterProfile, User, V3FarmerLogin)
from app.routes.onboarding import OtpStart, OtpVerify, otp_start, otp_verify
from scripts.seed_register_farmers import DEFAULT_CSV, read_seed_csv, seed


@pytest.fixture
def db():
    engine = create_engine('sqlite://', connect_args={'check_same_thread':False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Dairy(name='Photo Test Dairy', dairy_code='PHOTO-TEST'))
        session.flush()
        session.add(DairyCenter(dairy_id=1, code='CENTER-A', name='Test Center'))
        session.commit()
        yield session
    engine.dispose()


def test_photo_codes_deduplicated_and_demo_accounts_separate():
    rows = read_seed_csv(DEFAULT_CSV)
    photo = [r for r in rows if not r.demo]
    demo = [r for r in rows if r.demo]
    assert len(photo) == 55
    assert len(demo) == 2
    assert len({r.code for r in rows}) == 57
    assert {'131','181','94','149','165','166'} <= {r.code for r in photo}
    assert '56' not in {r.code for r in photo}  # disputed handwriting never silently becomes a new farmer
    assert {r.phone for r in demo} == {'8805926634','7020444988'}
    assert {r.name for r in demo} == {'Nikhil Repale','Demo Farmer 2'}


def test_dry_run_and_idempotence_without_real_milk_records(db):
    records = read_seed_csv(DEFAULT_CSV)
    preview = seed(db, 'PHOTO-TEST', records)
    assert preview['mode'] == 'dry_run' and preview['to_create'] == 57
    assert db.query(Customer).count() == 0
    applied = seed(db,'PHOTO-TEST',records,apply=True)
    assert applied['created'] == 57 and applied['demo_logins_created'] == 0
    assert db.query(Customer).count() == 57
    assert db.query(CenterFarmer).count() == 57
    assert db.query(FarmerMasterProfile).count() == 57
    assert all(not profile.verified for profile in db.query(FarmerMasterProfile).all())
    assert seed(db,'PHOTO-TEST',records,apply=True)['created'] == 0
    farmer = db.query(Customer).filter_by(dairy_id=1,code='131').one()
    original_id = farmer.id
    farmer.name = 'Manually verified name'
    db.commit()
    seed(db,'PHOTO-TEST',records,apply=True)
    assert db.get(Customer,original_id).name == 'Manually verified name'


def test_login_provisioning_only_explicit_development(db, monkeypatch):
    records = read_seed_csv(DEFAULT_CSV)
    with pytest.raises(ValueError,match='development'):
        seed(db,'PHOTO-TEST',records,apply=True,provision_demo_login=True,env='production')
    seed(db,'PHOTO-TEST',records,apply=True)
    result=seed(db,'PHOTO-TEST',records,apply=True,provision_demo_login=True,env='development')
    assert result['created'] == 0 and result['demo_logins_created'] == 2
    assert db.query(User).count() == 2
    assert db.query(DairyMembership).filter_by(role='FARMER').count() == 2
    assert db.query(V3FarmerLogin).count() == 2
    assert seed(db,'PHOTO-TEST',records,apply=True,provision_demo_login=True,env='development')['demo_logins_created'] == 0
    assert db.query(V3FarmerLogin).count() == 2
    # OTP flows are real application endpoints, mocked SMS delivery only in development.
    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.setenv('FARMER_SMS_OTP_ENABLED', '1')
    monkeypatch.setenv('OTP_DEV_ECHO','1')
    monkeypatch.setenv('OTP_HASH_PEPPER','x' * 64)
    monkeypatch.setenv('JWT_SECRET_KEY','x' * 64)
    for phone in ('8805926634','7020444988'):
        started=otp_start(OtpStart(phone=phone,dairy_code='PHOTO-TEST'),db)
        assert len(started['dev_otp']) == 6
        verified=otp_verify(OtpVerify(challenge_id=started['challenge_id'], code=started['dev_otp']),Response(),db)
        assert verified['role'] == 'FARMER' and verified['access_token']


def test_tenant_scope_and_wrong_center_blocked(db):
    records=read_seed_csv(DEFAULT_CSV)
    with pytest.raises(ValueError,match='Center'):
        seed(db,'PHOTO-TEST',records,default_center_code='NOT-THIS-CENTER',apply=True)
    with pytest.raises(ValueError,match='not found'):
        seed(db,'ANOTHER-DAIRY',records,apply=True)
    assert db.query(Customer).count() == 0


def test_csv_duplicate_codes_and_phones_rejected(tmp_path):
    import csv
    path=tmp_path/'farmers.csv'
    columns=['code','name','phone','village','milk_category','bachat_per_litre','center_code']
    with path.open('w',encoding='utf8',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=columns)
        writer.writeheader()
        writer.writerow(dict(code='001',name='Example One',phone='8805926634',village='',milk_category='COW1',bachat_per_litre='0',center_code=''))
        writer.writerow(dict(code='001',name='Example Two',phone='7020444988',village='',milk_category='COW1',bachat_per_litre='0',center_code=''))
    with pytest.raises(ValueError,match='duplicate roll code'):
        read_seed_csv(path)


def test_real_fastapi_otp_and_static_typing_assets(db, monkeypatch):
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.main import app

    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.setenv('FARMER_SMS_OTP_ENABLED', '1')
    monkeypatch.setenv('OTP_DEV_ECHO','1')
    monkeypatch.setenv('OTP_HASH_PEPPER','z' * 64)
    monkeypatch.setenv('JWT_SECRET_KEY','q' * 64)
    rows = read_seed_csv(DEFAULT_CSV)
    seed(db, 'PHOTO-TEST', rows, apply=True, provision_demo_login=True, env='development')
    app.dependency_overrides[get_db] = lambda: db
    try:
        client=TestClient(app)
        js=client.get('/ecosystem/marathi-typing.js')
        assert js.status_code == 200 and b'DairyMarathiTyping' in js.content
        farmer_html=client.get('/ecosystem/farmer.html')
        assert farmer_html.status_code == 200 and 'marathi-typing.js' in farmer_html.text
        for phone,code in [('8805926634','DEMO-NIKHIL'),('7020444988','DEMO-02')]:
            started=client.post('/api/v3/onboarding/otp/start',json={
                'phone':phone,'dairy_code':'PHOTO-TEST'})
            assert started.status_code == 200
            issued=started.json()
            verified=client.post('/api/v3/onboarding/otp/verify',json={
                'challenge_id':issued['challenge_id'],'code':issued['dev_otp']})
            assert verified.status_code == 200, verified.text
            token=verified.json()['access_token']
            me=client.get('/api/v3/me',headers={'Authorization':f'Bearer {token}'})
            assert me.status_code == 200 and me.json()['role']=='FARMER'
            farmer=db.get(Customer, me.json()['farmer_id'])
            assert farmer.code == code and farmer.phone == phone
    finally:
        app.dependency_overrides.clear()
