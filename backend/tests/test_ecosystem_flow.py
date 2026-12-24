"""V3 vertical slice: two shifts, individual quality, farmer isolation and outbox."""
import os
import sys
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path / "v3.db"}')
    monkeypatch.setenv('JWT_SECRET_KEY','v3-pilot-test-'+'q'*50)
    for mod in list(sys.modules):
        if mod == 'app' or mod.startswith('app.'):
            del sys.modules[mod]
    from app.database import Base, engine
    from app import models  # noqa: F401
    from app.main import app
    from fastapi.testclient import TestClient
    Base.metadata.create_all(engine)
    with TestClient(app) as client:
        yield client
    engine.dispose()


def setup(env, code='D01'):
    owner = env.post('/api/auth/register',json={
        'dairy_name':'Test Dairy', 'dairy_code':code, 'name':'Owner',
        'email':f'owner-{code.lower()}@example.test','password':'test-password-123456',
    })
    assert owner.status_code == 201, owner.text
    token = {'Authorization':'Bearer '+owner.json()['access_token']}
    farmer_id = env.post('/api/customers', headers=token,json={'code':'101','name':'Farmer One'}).json()['id']
    second = env.post('/api/customers', headers=token,json={'code':'102','name':'Farmer Two'}).json()['id']
    chart = env.post('/api/rate-charts',headers=token,json={
        'name':'Pilot','milk_type':'cow','chart_type':'FIXED_RATE','fixed_rate':'40',
        'effective_from':'2026-01-01','match_policy':'EXACT_MATCH','entries':[],
    })
    assert chart.status_code == 201, chart.text
    assert env.post(f'/api/rate-charts/{chart.json()["id"]}/activate',headers=token).status_code == 200
    users={}
    for role, name, fid in [('COLLECTOR','Collector',None),('TESTER','Tester',None),('FARMER','Farmer',farmer_id)]:
        email=f'{role.lower()}-{code.lower()}@example.test'
        res=env.post('/api/v3/admin/accounts',headers=token,json={
            'name':name,'email':email,'password':'sample-password-123',
            'role':role, 'farmer_id':fid,
        })
        assert res.status_code==201,res.text
        if role == 'FARMER':
            # Passwordless is intentional since v460; domain fixtures use a
            # signed scoped test token, never a production password bypass.
            from app.database import SessionLocal
            from app.models import User, DairyMembership
            from app.security import create_access_token
            with SessionLocal() as session:
                user=session.get(User,res.json()['user_id'])
                member=session.query(DairyMembership).filter_by(user_id=user.id).one()
                users[role]={'Authorization':'Bearer '+create_access_token(user.id,member.dairy_id,password_hash=user.password_hash)}
        else:
            login=env.post('/api/auth/login',json={'identifier':email,'password':'sample-password-123'})
            assert login.status_code==200,login.text
            users[role]={'Authorization':'Bearer '+login.json()['access_token']}
    center=env.post('/api/v3/centers',headers=token,json={'code':'C01','name':'Main Center'})
    assert center.status_code==201,center.text
    center_id=center.json()['id']
    for fid in (farmer_id,second):
        assigned=env.put(f'/api/v3/centers/{center_id}/farmers/{fid}',headers=token)
        assert assigned.status_code==200,assigned.text
    # Collector user ID can be obtained from assigned staff login context via registration.
    from app.database import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        collector=db.query(User).filter_by(email=f'collector-{code.lower()}@example.test').first()
        assigned=env.put(f'/api/v3/centers/{center_id}/collector',headers=token,json={'user_id':collector.id})
        assert assigned.status_code==200,assigned.text
    return token, users, farmer_id, second


def collect(client, auth, farmer, shift, uid=None, qty='8.5', day='2026-11-08', quality=None):
    return client.post('/api/v3/collections',headers=auth,json={
        'farmer_id':farmer,'shift':shift,'milk_type':'cow','quantity_litres':qty,
        'collection_date':day,'client_request_id':uid or str(uuid4()), **(quality or {}),
    })


def test_two_shifts_individual_quality_and_inbox(env):
    owner, actors, farmer, _ = setup(env)
    a=collect(env,actors['COLLECTOR'],farmer,'morning')
    b=collect(env,actors['COLLECTOR'],farmer,'evening',qty='9')
    assert a.status_code==201 and b.status_code==201,(a.text,b.text)
    assert a.json()['status']=='RECEIVED'
    day=env.get('/api/v3/day-summary?collection_date=2026-11-08',headers=owner)
    assert day.json()['collections']==2 and day.json()['pending_quality']==2
    pending=env.get('/api/v3/quality/pending?collection_date=2026-11-08&limit=1',headers=owner).json()
    assert len(pending['rows'])==1 and pending['next_cursor'] is not None
    approved=env.post(f'/api/v3/collections/{a.json()["id"]}/quality',headers=actors['TESTER'],json={'fat':'4.2','snf':'8.5'})
    assert approved.status_code==201,approved.text
    assert approved.json()['amount']=='340.00'
    assert approved.json()['delivery_state']=='READY'
    assert env.get('/api/v3/notifications',headers=actors['FARMER']).json()['notifications']==[]
    sent=env.post('/api/v3/owner/workflow/send',headers=owner,json={'collection_date':'2026-11-08','shift':'morning'})
    assert sent.status_code==200 and sent.json()['sent']==1
    after=env.get('/api/v3/day-summary?collection_date=2026-11-08',headers=owner).json()
    assert after['pending_quality']==1 and after['confirmed_amount']=='340.00'
    rows=env.get('/api/v3/collections?start=2026-11-08&end=2026-11-08',headers=actors['FARMER'])
    assert rows.status_code==200 and rows.json()['count']==1,rows.text
    assert {x['status'] for x in rows.json()['rows']}=={'PRICED'}
    notes=env.get('/api/v3/notifications',headers=actors['FARMER'])
    assert [n['kind'] for n in notes.json()['notifications']]==[
        'EARNINGS_SENT_V2'
    ]
    summary=env.get('/api/v3/farmer/summary?start=2026-11-08&end=2026-11-08',headers=actors['FARMER'])
    assert summary.json()['milk_earnings']=='340.00'
    from app.database import SessionLocal
    from app.models import V3OutboxEvent
    with SessionLocal() as db:
        assert db.query(V3OutboxEvent).count()==1


def test_retry_duplicate_and_conflicting_payload(env):
    owner, actors, farmer, _=setup(env)
    uid=str(uuid4())
    assert collect(env,actors['COLLECTOR'],farmer,'morning',uid=uid).status_code==201
    assert collect(env,actors['COLLECTOR'],farmer,'morning',uid=uid).status_code==201
    assert collect(env,actors['COLLECTOR'],farmer,'morning',uid=uid,qty='10').status_code==409
    assert collect(env,actors['COLLECTOR'],farmer,'morning').status_code==409
    row=env.get('/api/v3/collections?start=2026-11-08&end=2026-11-08&farmer_id='+str(farmer),headers=owner)
    assert row.json()['count']==1


def test_role_permissions_and_farmer_privacy(env):
    owner, actors, farmer, other = setup(env)
    result=collect(env,actors['COLLECTOR'],other,'morning')
    assert result.status_code==201
    assert env.post('/api/v3/collections',headers=actors['FARMER'],json={
        'farmer_id':farmer,'shift':'morning','collection_date':'2026-11-08',
        'client_request_id':str(uuid4()),'quantity_litres':'9',
    }).status_code==403
    assert env.get('/api/customers',headers=actors['FARMER']).status_code==403
    assert env.get('/api/v2/home',headers=actors['COLLECTOR']).status_code==403
    assert env.get('/api/v3/recent/'+str(other),headers=actors['FARMER']).status_code==403
    assert env.get('/api/v3/collections?start=2026-11-08&end=2026-11-08&farmer_id='+str(other),headers=actors['FARMER']).status_code==403
    assert env.get('/api/v3/notifications',headers=actors['TESTER']).status_code==403
    assert env.post(f'/api/v3/collections/{result.json()["id"]}/quality',headers=actors['COLLECTOR'],json={'fat':'4.0','snf':'8.5'}).status_code==403


def test_repeated_quality_and_invalid_input(env):
    owner, actors, farmer, _=setup(env)
    saved=collect(env,actors['COLLECTOR'],farmer,'morning')
    path=f'/api/v3/collections/{saved.json()["id"]}/quality'
    assert env.post(path,headers=actors['TESTER'],json={'fat':'4.1','snf':'8.5'}).status_code==201
    assert env.post(path,headers=actors['TESTER'],json={'fat':'4.1','snf':'8.5'}).status_code==409
    assert collect(env,actors['COLLECTOR'],farmer,'evening',qty='0').status_code==422


def test_cross_dairy_collection_and_quality_are_isolated(env):
    owner_a, staff_a, farmer_a, _ = setup(env, 'DA1')
    owner_b, staff_b, farmer_b, _ = setup(env, 'DB2')
    saved=collect(env,staff_a['COLLECTOR'],farmer_a,'morning')
    assert saved.status_code==201,saved.text
    # IDs are global; possession of another dairy's ID is not authorization.
    assert env.get('/api/v3/recent/'+str(farmer_a),headers=staff_b['COLLECTOR']).status_code==404
    forbidden=env.post(f'/api/v3/collections/{saved.json()["id"]}/quality',
                       headers=staff_b['TESTER'],json={'fat':'4.2','snf':'8.5'})
    assert forbidden.status_code==404
    read=env.get('/api/v3/collections?start=2026-11-08&end=2026-11-08',headers=owner_b)
    assert read.status_code==200 and read.json()['count']==0
    assert env.get('/api/v3/day-summary?collection_date=2026-11-08',headers=owner_b).json()['collections']==0
