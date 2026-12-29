"""Current-policy API regressions for V430, using disposable SQLite tenants."""
from datetime import date
from uuid import uuid4

from test_v429_production import env, configure_test_rates


def test_compact_register_is_paginated_scoped_and_bounded(env):
    client, tokens, ids, foreign, _, center, _, engine = env
    from sqlalchemy import event
    selects = []
    def capture(conn, cursor, statement, *args):
        if statement.lstrip().upper().startswith('SELECT'):
            selects.append(statement)
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        path = '/api/v3/owner/farmer-register'
        full = client.get(path + '?limit=20', headers=tokens['OWNER'])
        assert full.status_code == 200, full.text
        full_count = len(selects)
        selects.clear()
        r = client.get(path + '?compact=true&limit=2&center_id=' + str(center), headers=tokens['OWNER'])
        assert r.status_code == 200, r.text
        small_count = len(selects)
        assert r.json()['total'] == 20
        assert r.json()['next_offset'] == 2
        assert set(r.json()['rows'][0]) == {'id','code','name','phone','whatsapp_phone','village','payout_method','center_id','center_name','bachat_per_litre','difference_per_litre','term_interest_rate','rule_values','bakshis_mode','bakshis_effective_from'}
        selects.clear()
        r = client.get(path + '?compact=true&limit=20', headers=tokens['OWNER'])
        assert {row['id'] for row in r.json()['rows']} == set(ids)
        assert len(selects) == small_count <= 16
        # Compact now includes managed rule values; queries still scale by page, not farmer.
        assert full_count <= 16
        assert {row['id'] for row in client.get(path+'?compact=true',headers=tokens['OWNER2']).json()['rows']} == {foreign}
        assert client.get(path+'?compact=true',headers=tokens['COLLECTOR']).status_code == 403
    finally:
        event.remove(engine, 'before_cursor_execute', capture)


def test_term_batch_replay_type_and_scoped_filter(env):
    client,tokens,ids,foreign,_,center,session,_=env
    configure_test_rates(session, ids[0])
    day=date.today().isoformat()
    a={'client_request_id':str(uuid4()),'roll':'1','center_id':center,'expected_farmer_id':ids[0],
       'collection_date':day,'shift':'morning','quantity_litres':'8.000','fat':'4','snf':'8.5','milk_type':'buffalo'}
    b={**a,'roll':'2','client_request_id':str(uuid4()),'expected_farmer_id':ids[1],'milk_type':'cow'}
    path='/api/v3/owner/workflow/manual/batch'
    r=client.post(path,headers=tokens['OWNER'],json={'entries':[a,b]})
    assert r.status_code==200 and r.json()['confirmed']==2,r.text
    replay=client.post(path,headers=tokens['OWNER'],json={'entries':[a,b]})
    assert replay.json()['confirmed']==2
    changed=client.post(path,headers=tokens['OWNER'],json={'entries':[{**a,'milk_type':'cow'}]})
    assert changed.json()['confirmed']==0
    ledger=f'/api/v3/owner/term-ledger/milk?start={day}&end={day}'
    assert len(client.get(ledger,headers=tokens['OWNER']).json()['rows'])==2
    rows=client.get(ledger+f'&farmer_id={ids[0]}',headers=tokens['OWNER']).json()['rows']
    assert len(rows)==1 and rows[0]['milk_type']=='buffalo'
    assert not client.get(ledger+f'&farmer_id={foreign}',headers=tokens['OWNER']).json()['rows']
    assert not client.get(ledger+f'&farmer_id={ids[0]}',headers=tokens['OWNER2']).json()['rows']
    from app.models import V3MilkCollection
    with session() as db: assert db.query(V3MilkCollection).count()==2


def test_v429_manual_payload_hash_unchanged_without_type(env):
    import hashlib
    import json
    from app.routes.owner_workflow import ManualCreateIn
    from app.services.sync_receipts import digest
    item=ManualCreateIn(client_request_id=str(uuid4()),roll='1',center_id=1,expected_farmer_id=1,
                       quantity_litres='3.5',collection_date=date.today(),shift='morning')
    # v429 serialized the same model, without the new optional milk_type field.
    from decimal import Decimal
    old=item.model_dump(mode='python',exclude={'milk_type','submission_mode','input_precision'})
    old={k:str(v.normalize()) if isinstance(v,Decimal) else v for k,v in old.items()}
    old=json.loads(json.dumps(old,default=str))
    expected=hashlib.sha256(json.dumps(old,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    assert digest(item)==expected
