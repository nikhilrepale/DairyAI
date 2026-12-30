"""Real release-to-release migration/replay regression.

Run with DAIRYAI_PREVIOUS_SOURCES=/absolute/v458:/absolute/v459:/absolute/v464
(the roots of previous checkouts). Only disposable SQLite DBs and test users.
The older process commits some operations and loses the response. Other
operations remain unsubmitted. Migrate, start current backend, then replay both.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
from decimal import Decimal

import pytest

HERE = Path(__file__).resolve()
CURRENT = HERE.parents[2]
DAY = '2026-11-14'
OWNER = '/api/v3/owner/workflow/manual/batch'
COLLECTOR = '/api/v3/collector/collections/batch'
FEED = '/api/feed/sales'
COLLECTOR_FEED = '/api/v3/collector/feed-sales/batch'


def post(client, path, auth, body):
    r = client.post(path, headers=auth, json=body)
    assert 200 <= r.status_code < 300, r.text
    return r.json()


def seed(path):
    from app.main import app
    from fastapi.testclient import TestClient
    from test_ecosystem_flow import setup
    from app.database import SessionLocal
    from app.models import FeedProduct, DairyCenter
    with TestClient(app) as client:
        owner, users, farmer, other = setup(client, 'UPGRADE465')
        collector = users['COLLECTOR']
        with SessionLocal() as db:
            center = db.query(DairyCenter).one()
            center_id = center.id
            product = FeedProduct(dairy_id=center.dairy_id, product_name='Upgrade feed', product_code='UP465',
                category='Feed', unit='BAG', purchase_price=100, selling_price=150,
                stock_quantity=50, average_cost=100, low_stock_threshold=2, active=True)
            db.add(product); db.commit(); pid = product.id
        def manual(roll,fid,shift,day=DAY):
            return dict(roll=roll, expected_farmer_id=fid, center_id=center_id, milk_type='cow',
                collection_date=day, shift=shift, quantity_litres='5.125', fat='3.525',
                snf='8.625', client_request_id=str(uuid4()))
        def milk(fid,shift,day=DAY):
            return dict(farmer_id=fid, collection_date=day, shift=shift, milk_type='cow',
                quantity_litres='8.125', collector_fat='3.525', collector_snf='8.625',
                client_request_id=str(uuid4()), operation='CREATE')
        def feed(fid, day=DAY):
            return dict(customer_id=fid,sale_date=day,idempotency_key=str(uuid4()),
                items=[dict(product_id=pid,quantity='2.000')])
        # Responses lost before frontend acknowledges -> no local deletion.
        old_owner=manual('101',farmer,'morning')
        # v462-v464 had an internal one-decimal PrepareIn bug; commit a valid
        # one-decimal old entry, but leave a three-decimal older entry queued.
        old_owner.update(quantity_litres='5.1',fat='3.5',snf='8.6')
        old_owner_id=post(client,OWNER,owner,{'entries':[old_owner]})['results'][0]['record']['id']
        old_milk=milk(other,'morning')
        old_milk_id=post(client,COLLECTOR,collector,{'entries':[old_milk]})['results'][0]['record']['id']
        old_correction={**old_milk,'client_request_id':str(uuid4()),'operation':'CORRECT',
                        'collection_id':old_milk_id,'expected_version':1,'quantity_litres':'7.125'}
        assert post(client,COLLECTOR,collector,{'entries':[old_correction]})['confirmed']==1
        old_feed=feed(farmer)
        old_feed_id=post(client,FEED,owner,old_feed)['sale']['id']
        old_collector_feed=feed(other)
        assert post(client,COLLECTOR_FEED,collector,{'sales':[old_collector_feed]})['confirmed']==1
        # Saved offline but never sent, including one older roll-only operation.
        pending_owner=manual('101',farmer,'evening')
        pending_milk=milk(other,'evening')
        # A distinct queued sale must be on a different day: v487
        # rejects same-farmer/same-product/same-day duplicate entries.
        pending_feed=feed(farmer,'2026-11-15')
        pending_collector_feed=feed(other,'2026-11-15')
        ambiguous=manual('101',farmer,'morning','2026-11-15')
        del ambiguous['expected_farmer_id'];del ambiguous['milk_type']
        path.write_text(json.dumps(dict(owner=owner,collector=collector,old_owner=old_owner,
            old_owner_id=old_owner_id,old_milk=old_milk,old_milk_id=old_milk_id,
            old_correction=old_correction,old_feed=old_feed,old_feed_id=old_feed_id,
            old_collector_feed=old_collector_feed,pending_owner=pending_owner,pending_milk=pending_milk,
            pending_feed=pending_feed,pending_collector_feed=pending_collector_feed,
            ambiguous=ambiguous,pid=pid)))


def replay(path):
    from app.main import app
    from app.database import SessionLocal
    from app.models import V3MilkCollection,V3MilkValuation,FeedSale,FeedProduct,LedgerEntry
    from fastapi.testclient import TestClient
    fixture=json.loads(path.read_text())
    owner,collector=fixture['owner'],fixture['collector']
    def versioned(key,owner_milk=False):
        return {**fixture[key],'payload_schema_version':1,**({'offline_replay':True} if owner_milk else {})}
    with TestClient(app) as client:
        version=client.get('/api/version').json()
        assert version['schema_ready'] is True and version['offline_payload_versions']==[1,2]
        # Old clients may still submit the original unversioned format;
        # updated clients send an envelope version, never a new id.
        for _ in range(2):
            r=post(client,OWNER,owner,{'entries':[versioned('old_owner',True),versioned('pending_owner',True),versioned('ambiguous',True)]})
            assert r['confirmed']==2 and r['needs_review']==1,r
            assert r['results'][0]['record']['id']==fixture['old_owner_id'] and not r['results'][0]['record']['created']
            assert r['results'][2]['status_code']==409
            # Original old payload is still accepted.
            assert post(client,OWNER,owner,{'entries':[fixture['old_owner']]})['confirmed']==1
            assert post(client,COLLECTOR,collector,{'entries':[versioned('old_milk'),versioned('pending_milk')]})['confirmed']==2
            assert post(client,COLLECTOR,collector,{'entries':[versioned('old_correction')]})['confirmed']==1
            assert post(client,FEED,owner,versioned('old_feed'))['sale']['id']==fixture['old_feed_id']
            post(client,FEED,owner,versioned('pending_feed'))
            # A genuinely duplicate offline draft must still fail closed.
            duplicate={**versioned('old_feed'),'idempotency_key':str(uuid4())}
            response=client.post(FEED,headers=owner,json=duplicate)
            assert response.status_code==409,response.text
            assert post(client,COLLECTOR_FEED,collector,{'sales':[versioned('old_collector_feed'),versioned('pending_collector_feed')]})['confirmed']==2
        # Older collector entries must also survive downstream owner approval,
        # not just upload; preserve exact quantities and post once.
        with SessionLocal() as db:
            pending={str(r.id):r.version for r in db.query(V3MilkCollection).all() if r.delivery_state!='SENT'}
        if pending:
            result=post(client,'/api/v3/owner/workflow/pending-confirm',owner,{'entries':pending})
            assert len(result['confirmed_ids'])==len(pending),result
            assert not post(client,'/api/v3/owner/workflow/pending-confirm',owner,{'entries':pending})['confirmed_ids']
        unknown={**versioned('pending_owner',True),'payload_schema_version':99}
        assert client.post(OWNER,headers=owner,json={'entries':[unknown]}).status_code==422
        with SessionLocal() as db:
            assert db.query(V3MilkCollection).count()==4
            assert db.query(V3MilkValuation).count()==4
            assert db.query(V3MilkCollection).filter_by(id=fixture['old_milk_id']).one().quantity_litres==Decimal('7.125')
            assert db.query(V3MilkCollection).filter_by(client_request_id=fixture['pending_owner']['client_request_id']).one().quantity_litres==Decimal('5.125')
            assert db.query(FeedSale).count()==4
            assert db.get(FeedProduct,fixture['pid']).stock_quantity==Decimal('42.000')
            assert db.query(LedgerEntry).filter_by(entry_type='feed_debit').count()==4


PREVIOUS=[Path(p) for p in os.getenv('DAIRYAI_PREVIOUS_SOURCES','').split(os.pathsep) if p]


@pytest.mark.parametrize('previous',PREVIOUS or [None])
def test_real_previous_release_upgrade(tmp_path,previous):
    if previous is None:
        pytest.skip('Set DAIRYAI_PREVIOUS_SOURCES to previous release checkouts')
    env=dict(os.environ,DATABASE_URL='sqlite:///'+str(tmp_path/'upgrade.db'),
             DAIRYAI_ENV='test',JWT_SECRET_KEY='upgrade465-test-'+'x'*50,
             REPORT_WORKER_ENABLED='0',DAIRYAI_FCM_INLINE_DISPATCH='0',MILK_SYNC_BURST='100')
    fixture=tmp_path/'outbox.json'
    def run(root,*args):
        backend=root/'backend'
        result=subprocess.run([sys.executable,*args],cwd=backend,
            env=dict(env,PYTHONPATH=os.pathsep.join([str(backend),str(backend/'tests'),env.get('PYTHONPATH','')])),
            capture_output=True,text=True,timeout=100)
        assert result.returncode==0,result.stdout+'\n'+result.stderr
    run(previous,'-m','alembic','-c','alembic.ini','upgrade','head')
    run(previous,str(HERE),'seed',str(fixture))
    # Current build must reject a database still on an older migration head.
    run(CURRENT,str(HERE),'preflight',str(fixture))
    run(CURRENT,'-m','alembic','-c','alembic.ini','upgrade','head')
    run(CURRENT,'-m','alembic','-c','alembic.ini','upgrade','head') # repeat is harmless
    run(CURRENT,str(HERE),'replay',str(fixture))


def preflight(_path):
    from app.main import deployment_version
    from fastapi import Response
    v=deployment_version(Response())
    assert v['shell_ready'] is True,v
    assert v['schema_ready']==(v['required_schema_revisions']==v['database_schema_revisions']),v
    assert v['database_schema_revisions'],v


if __name__=='__main__':
    {'seed':seed,'replay':replay,'preflight':preflight}[sys.argv[1]](Path(sys.argv[2]))
