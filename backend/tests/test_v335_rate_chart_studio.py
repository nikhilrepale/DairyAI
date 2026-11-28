"""V3.35 studio uses existing auditable chart endpoints; active prices are immutable."""
from datetime import date
from decimal import Decimal

from test_v332_staff_rebate_milk import setup  # noqa: F401
from app.models import MilkRateChart, MilkRateChartEntry


def grid(fats=('3.5','3.6'), snfs=('8.4','8.5'), *, amount='42.0000'):
    return [{'fat_value':f,'snf_value':s,'rate':amount}
            for s in snfs for f in fats]


def request(entries, *, name='Nov 2026 Cow', start='2026-11-21'):
    return {'name':name,'milk_type':'cow','chart_type':'FAT_SNF_MATRIX',
            'effective_from':start,'match_policy':'EXACT_MATCH','entries':entries}


def test_studio_new_version_preserves_original_and_expands_grid(setup):
    client, auth, session, farmer_id, user_id, dairy_id = setup
    with session() as db:
        active=MilkRateChart(dairy_id=dairy_id,version=1,name='Original',
            milk_type='cow',chart_type='FAT_SNF_MATRIX',status='ACTIVE',
            effective_from=date(2026,11,1),created_by=user_id,match_policy='EXACT_MATCH')
        db.add(active);db.flush()
        for line in grid():
            db.add(MilkRateChartEntry(dairy_id=dairy_id,chart_id=active.id,**line))
        db.commit();active_id=active.id
    initial=client.get('/api/rate-charts?milk_type=cow',headers=auth)
    assert initial.status_code==200
    assert initial.json()[0]['entries'][0]['rate']=='42.0000'
    expanded=grid(('3.5','3.6','3.7'),('8.4','8.5','8.6'))
    expanded[-1]['rate']='43.1250'
    created=client.post('/api/rate-charts',headers=auth,json=request(expanded))
    assert created.status_code==201,created.text
    draft_id=created.json()['id']
    assert created.json()['status']=='DRAFT'
    assert created.json()['version']==2
    assert len(created.json()['entries'])==9
    with session() as db:
        before=db.get(MilkRateChart,active_id)
        assert before.status=='ACTIVE' and before.effective_to is None
        assert db.query(MilkRateChartEntry).filter_by(chart_id=active_id).count()==4
        assert all(x.rate==Decimal('42.0000') for x in before.entries)
    # Additional edit replaces only the new DRAFT, never active version.
    expanded[0]['rate']='42.4321'
    updated=client.put(f'/api/rate-charts/{draft_id}',headers=auth,
        json=request(expanded,name='Corrected draft'))
    assert updated.status_code==200,updated.text
    assert len(updated.json()['entries'])==9
    assert any(x['rate']=='42.4321' for x in updated.json()['entries'])
    forbidden=client.put(f'/api/rate-charts/{active_id}',headers=auth,
        json=request(expanded))
    assert forbidden.status_code==409
    activate=client.post(f'/api/rate-charts/{draft_id}/activate',headers=auth)
    assert activate.status_code==200,activate.text
    with session() as db:
        old=db.get(MilkRateChart,active_id)
        assert old.effective_to==date(2026,11,20)
        assert all(e.rate==Decimal('42.0000') for e in old.entries)
        assert db.get(MilkRateChart,draft_id).status=='ACTIVE'


def test_studio_incomplete_grid_not_marked_active(setup):
    c,auth,_,*_=setup
    # Backend validates all entries and rejects missing rates / bad numbers.
    incomplete=request(grid())
    incomplete['entries'][0]['rate']='wrong'
    assert c.post('/api/rate-charts',headers=auth,json=incomplete).status_code==422
    # Even if a legacy client creates a sparse matrix draft, activation fails.
    sparse=request(grid()[:-1])
    created=c.post('/api/rate-charts',headers=auth,json=sparse)
    assert created.status_code==201
    # The backend recognizes only submitted axis coordinates; the UI requires
    # all FAT x SNF intersections before sending any draft to this endpoint.
    assert len(created.json()['entries'])==3
    assert c.post(f"/api/rate-charts/{created.json()['id']}/activate",headers=auth).status_code==409
