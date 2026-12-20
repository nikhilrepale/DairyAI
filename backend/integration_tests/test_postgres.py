"""Real migrated PostgreSQL: concurrency and lock/retry invariants."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import os
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
from test_v429_production import env, item, test_batch_partial_replay_after_correction_and_tenant_isolation
from test_v436_recovery import test_milk_commit_boundary_503_then_same_id, test_feed_partial_commit_replay_preserves_stock_ledger_outbox

@pytest.fixture(autouse=True)
def require_postgres():
    assert os.environ.get('DAIRYAI_CI_POSTGRES') == '1'
    assert os.environ.get('DAIRYAI_CI_POSTGRES_URL')

URL = '/api/v3/collector/collections/batch?include_dispositions=true'

def send(client, token, row):
    return client.post(URL, headers=token, json={'entries':[row]})

def assert_one(session, farmer):
    from app.models import V3MilkCollection, V3Notification, V3OutboxEvent
    with session() as db:
        row=db.query(V3MilkCollection).filter_by(farmer_id=farmer).one()
        assert db.query(V3Notification).filter_by(collection_id=row.id, kind='MILK_COLLECTED').count()==1
        assert db.query(V3OutboxEvent).count()==1
        return row.id

def test_concurrent_same_request(env):
    client,tokens,ids,_,_,_,session,engine=env
    assert engine.dialect.name=='postgresql'
    row=item(ids[0])
    barrier=Barrier(2)
    def request():
        barrier.wait(timeout=10)
        return send(client,tokens['COLLECTOR'],row)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a,b=list(pool.map(lambda _:request(), range(2)))
    for response in (a,b):
        assert response.status_code in (200,503), response.text
    settled=send(client,tokens['COLLECTOR'],row)
    assert settled.status_code==200 and settled.json()['confirmed']==1,settled.text
    assert settled.json()['dispositions']['replayed']==1
    assert_one(session,ids[0])

def test_real_postgres_lock_then_retry(env):
    client,tokens,ids,_,_,_,session,engine=env
    from app.models import Dairy, V3MilkCollection
    row=item(ids[0])
    with session() as db:
        db.query(Dairy).filter_by(dairy_code='T429').with_for_update().one()
        rejected=send(client,tokens['COLLECTOR'],row)
        assert rejected.status_code==503,rejected.text
        db.rollback()
    with session() as db:
        assert db.query(V3MilkCollection).count()==0
    recovered=send(client,tokens['COLLECTOR'],row)
    assert recovered.status_code==200 and recovered.json()['confirmed']==1,recovered.text
    assert recovered.json()['dispositions']['inserted']==1
    assert_one(session,ids[0])
    changed={**row,'quantity_litres':'9.500'}
    conflict=send(client,tokens['COLLECTOR'],changed)
    assert conflict.status_code==200 and conflict.json()['needs_review']==1,conflict.text
    assert_one(session,ids[0])
