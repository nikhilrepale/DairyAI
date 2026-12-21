"""Checks the production API flow without a push provider or financial payouts."""
from uuid import uuid4

from test_ecosystem_flow import env, setup, collect


def test_check_ready_send_correction_and_history(env):
    owner, users, farmer, second = setup(env, 'FLOWA')
    past = collect(env, users['COLLECTOR'], farmer, 'morning', day='2026-11-10')
    assert past.status_code == 201, past.text
    first = collect(env, users['COLLECTOR'], farmer, 'morning', day='2026-11-11')
    assert first.status_code == 201, first.text
    fid = first.json()['id']
    root='/api/v3/owner/workflow'
    grid=env.get(root+'/register?stage=CHECK&collection_date=2026-11-11&shift=morning',headers=owner)
    assert grid.status_code==200,grid.text
    assert any(r['id']==fid and r['fat'] is None for r in grid.json()['rows'])
    assert grid.json()['history'][str(farmer)][0]['date']=='2026-11-10'
    version=first.json()['version']
    prep=env.post(root+f'/collections/{fid}/prepare',headers=owner,json={
        'expected_version':version, 'quantity_litres':'8.500','fat':'4.200','snf':'8.500'})
    assert prep.status_code==200,prep.text
    assert prep.json()['stage']=='READY'
    ready=env.get(root+'/register?stage=READY&collection_date=2026-11-11',headers=owner)
    assert ready.status_code==200 and any(x['id']==fid for x in ready.json()['rows'])
    # No earnings announcement until the explicit batch-send action.
    inbox=env.get('/api/v3/notifications',headers=users['FARMER']).json()['notifications']
    assert not any(n['kind'].startswith('EARNINGS_SENT') for n in inbox)
    sent=env.post(root+'/send',headers=owner,json={'collection_date':'2026-11-11','shift':'morning'})
    assert sent.status_code==200 and sent.json()['sent']==1,sent.text
    assert sent.json()['push_delivered'] is False
    again=env.post(root+'/send',headers=owner,json={'collection_date':'2026-11-11','shift':'morning'})
    assert again.status_code==200 and again.json()['sent']==0
    terms=env.get(root+'/term?start=2026-11-11&end=2026-11-20',headers=owner)
    assert terms.status_code==200 and terms.json()['total_amount']=='340.00',terms.text
    # Previously sent values require a reason, and are queued for another send.
    correction=env.post(root+f'/collections/{fid}/prepare',headers=owner,json={
        'expected_version':prep.json()['version'], 'quantity_litres':'8.500',
        'fat':'4.300','snf':'8.600'})
    assert correction.status_code==422,correction.text
    correction=env.post(root+f'/collections/{fid}/prepare',headers=owner,json={
        'expected_version':prep.json()['version'], 'quantity_litres':'8.500',
        'fat':'4.300','snf':'8.600','correction_reason':'Test correction'})
    assert correction.status_code==200 and correction.json()['stage']=='READY',correction.text
    terms=env.get(root+'/term?start=2026-11-11&end=2026-11-20',headers=owner)
    assert terms.json()['total_entries']==0
    assert env.post(root+'/send',headers=owner,json={'collection_date':'2026-11-11','shift':'morning'}).json()['sent']==1
    inbox=env.get('/api/v3/notifications',headers=users['FARMER']).json()['notifications']
    assert len([n for n in inbox if n['kind'].startswith('EARNINGS_SENT')])==2


def test_manual_entry_center_roles_and_duplicate(env):
    owner, users, farmer, second = setup(env, 'FLOWB')
    root='/api/v3/owner/workflow'
    body={'roll':'101','quantity_litres':'9.100','collection_date':'2026-11-12',
          'shift':'evening','client_request_id':str(uuid4()),'fat':'3.5','snf':'8.5'}
    assert env.post(root+'/manual',headers=owner,json={**body,'fat':None}).status_code==422
    created=env.post(root+'/manual',headers=owner,json=body)
    assert created.status_code==201 and created.json()['stage']=='CHECK',created.text
    lookup=root+f'/farmers/{farmer}/entry?collection_date=2026-11-12&shift=evening&milk_type=cow'
    existing=env.get(lookup,headers=owner)
    assert existing.status_code==200 and existing.json()['entry']['id']==created.json()['id']
    assert env.get(lookup,headers=users['FARMER']).status_code==403
    repeated=env.post(root+'/manual',headers=owner,json=body)
    assert repeated.status_code==201 and repeated.json()['created'] is False
    assert env.post(root+'/manual',headers=users['COLLECTOR'],json=body).status_code==403
    unauthorized=env.get(root+'/register?collection_date=2026-11-12',headers=users['FARMER'])
    assert unauthorized.status_code==403
    assert env.post(root+'/manual',headers=owner,json={**body,'client_request_id':str(uuid4())}).status_code==409


def test_scanned_batch_rejects_unreviewed_ambiguity(env):
    owner, users, farmer, second = setup(env, 'FLOWC')
    from app.database import SessionLocal
    from app.models import ScanBatch, ScanRow, DairyMembership
    with SessionLocal() as db:
        membership=db.query(DairyMembership).filter_by(role='OWNER').first()
        dairy_id=membership.dairy_id
        batch=ScanBatch(dairy_id=dairy_id,kind='milk',filename='fictional.jpg',raw_text='',status='pending')
        db.add(batch);db.flush()
        row=ScanRow(dairy_id=dairy_id,batch_id=batch.id,customer_id=farmer,extracted_code='101',
                    quantity=8.5,confidence=0.51,approval_status='pending')
        db.add(row);db.commit();batch_id=batch.id;row_id=row.id
    result=env.post(f'/api/v3/owner/workflow/scans/{batch_id}/to-check',headers=owner,json={
        'row_ids':[row_id],'collection_date':'2026-11-12','shift':'morning'})
    assert result.status_code==422,result.text
