"""Collector permissions and historical values remain authoritative after owner approval."""
from uuid import uuid4

from test_ecosystem_flow import env, setup, collect


def test_exact_register_and_owner_confirmation_blocks_replay(env):
    owner, actors, farmer, other = setup(env)
    from app.database import SessionLocal
    from app.models import Customer, V3MilkCollection
    with SessionLocal() as db:
        db.get(Customer, farmer).code = '1'
        db.get(Customer, other).code = '10'
        db.commit()
    auth = actors['COLLECTOR']
    day = '2026-11-08'
    register = '/api/v3/collector/register?collection_date='+day+'&shift=morning'
    for q in ('1', '१'):
        result = env.get(register+'&q='+q, headers=auth)
        assert result.status_code == 200, result.text
        assert [row['code'] for row in result.json()['rows']] == ['1']
    created = collect(env, auth, farmer, 'morning', qty='8.5',
                      quality={'collector_fat':'4.0','collector_snf':'8.5'})
    assert created.status_code == 201, created.text
    entry = created.json()
    rid = entry['id']
    row = env.get(register+'&q=1', headers=auth).json()['rows'][0]
    assert row['editable'] and row['fat']=='4.000'
    corrected = env.patch(f'/api/v3/collections/{rid}', headers=auth, json={
        'expected_version': entry['version'], 'quantity_litres':'9.0',
        'collector_fat':'4.0', 'collector_snf':'8.5'})
    assert corrected.status_code == 200, corrected.text
    before = corrected.json()
    # A collector's correction remains a pending owner review, not a notification.
    assert before['status'] == 'RECEIVED'
    approval = env.post(f'/api/v3/collections/{rid}/quality', headers=actors['TESTER'],
                        json={'fat':'4.2','snf':'8.5'})
    assert approval.status_code == 201, approval.text
    row = env.get(register+'&q=1', headers=auth).json()['rows'][0]
    assert row['editable'] is False
    assert row['fat']=='4.200' and row['snf']=='8.500'
    assert float(row['rate'])==40 and float(row['amount'])==360
    progress = env.get('/api/v3/collector/shift/progress?collection_date='+day+'&shift=morning', headers=auth)
    assert progress.status_code==200, progress.text
    historic = next(f for f in progress.json()['farmers'] if f['farmer_id']==farmer)['entries'][0]
    assert historic['editable'] is False and historic['fat']=='4.200'
    history = env.get(f'/api/v3/collections?start={day}&end={day}&farmer_id={farmer}', headers=auth).json()['rows'][0]
    assert history['editable'] is False and history['amount']==row['amount']
    direct = env.patch(f'/api/v3/collections/{rid}', headers=auth, json={
        'expected_version':row['version'], 'quantity_litres':'10.0'})
    assert direct.status_code == 409, direct.text
    pending = {'client_request_id':str(uuid4()), 'farmer_id':farmer,
               'collection_date':day, 'shift':'morning', 'milk_type':'cow',
               'quantity_litres':'11.0', 'operation':'CORRECT',
               'collection_id':rid,'expected_version':before['version']}
    replay = env.post('/api/v3/collector/collections/batch', headers=auth, json={'entries':[pending]})
    assert replay.status_code==200, replay.text
    assert replay.json()['results'][0]['state']=='conflict'
    with SessionLocal() as db:
        assert str(db.get(V3MilkCollection,rid).quantity_litres)=='9.000'


def test_confirmed_history_and_out_of_center_permissions(env):
    owner, actors, farmer, other = setup(env)
    auth = actors['COLLECTOR']
    another = env.post('/api/v3/centers', headers=owner, json={'code':'ZZ','name':'Other'})
    assert another.status_code == 201, another.text
    moved = env.put(f'/api/v3/centers/{another.json()["id"]}/farmers/{other}', headers=owner)
    assert moved.status_code == 200, moved.text
    history = env.get(f'/api/v3/collections?start=2026-11-01&end=2026-11-10&farmer_id={other}', headers=auth)
    assert history.status_code == 404, history.text
    data = env.get('/api/v3/collector/register?collection_date=2026-11-08&shift=morning',headers=auth)
    assert data.status_code==200,data.text
    assert other not in {r['id'] for r in data.json()['rows']}
