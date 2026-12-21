"""V3.2 UI data contracts: center grid, private profile, OCR-only preview."""
from test_ecosystem_flow import env, setup, collect


def test_owner_grid_is_center_date_shift_scoped_and_renders_actual_amount(env):
    owner, actors, fid, other = setup(env)
    from app.database import SessionLocal
    from app.models import CenterFarmer, DairyCenter
    with SessionLocal() as db:
        c=DairyCenter(dairy_id=1,code='SECOND',name='Second')
        db.add(c);db.flush()
        location=db.query(CenterFarmer).filter_by(dairy_id=1,farmer_id=other).first()
        location.center_id=c.id
        db.commit();second=c.id
    saved=collect(env,actors['COLLECTOR'],fid,'morning')
    assert saved.status_code == 201
    assert collect(env,owner,other,'morning',quality={'collector_fat':'4.2','collector_snf':'8.5'}).status_code == 201
    first=env.get('/api/v3/owner/quality-grid?collection_date=2026-11-08&shift=morning&q=101',headers=owner)
    assert first.status_code==200,first.text
    assert len(first.json()['rows'])==1 and first.json()['rows'][0]['code']=='101'
    second_result=env.get(f'/api/v3/owner/quality-grid?collection_date=2026-11-08&shift=morning&center_id={second}',headers=owner)
    assert [r['code'] for r in second_result.json()['rows']]==['102']
    assert env.get('/api/v3/owner/quality-grid?collection_date=2026-11-08&shift=morning',headers=actors['COLLECTOR']).status_code==403
    assert env.get('/api/v3/owner/quality-grid?collection_date=2026-11-08&shift=evening',headers=owner).json()['rows']==[]
    assert env.post('/api/v3/collections/'+str(saved.json()['id'])+'/quality',headers=actors['TESTER'],json={'fat':'4.2','snf':'8.5'}).status_code==201
    priced=env.get('/api/v3/owner/quality-grid?collection_date=2026-11-08&shift=morning&only_pending=false&q=101',headers=owner).json()['rows'][0]
    assert priced['rate']=='40.0000' and priced['amount']=='340.00'
    assert env.get('/api/v3/owner/quality-grid?collection_date=2026-11-08&shift=morning&only_pending=true&q=101',headers=owner).json()['rows']==[]


def test_farmer_self_can_read_safe_profile_only(env):
    owner, actors, fid, _ = setup(env)
    assert env.get('/api/v3/farmer/profile-summary',headers=owner).status_code==403
    self=env.get('/api/v3/farmer/profile-summary',headers=actors['FARMER'])
    assert self.status_code==200
    assert self.json()['code']=='101'
    assert 'aadhaar' not in self.text.lower() and 'pan' not in self.text.lower()
    assert 'bank' not in self.text.lower()


def test_collector_photo_preview_is_scoped_and_does_not_save(env,monkeypatch):
    owner, actors, fid, other=setup(env)
    from app.database import SessionLocal
    from app.models import CenterFarmer, DairyCenter
    with SessionLocal() as db:
        c=DairyCenter(dairy_id=1,code='OTHER',name='Other')
        db.add(c);db.flush()
        loc=db.query(CenterFarmer).filter_by(dairy_id=1,farmer_id=other).first()
        loc.center_id=c.id;db.commit()
    from app.services.ocr import OCRService
    monkeypatch.setattr(OCRService,'recognize',lambda *args,**kwargs:{
        'provider':'test-fake', 'structured_extraction':{'extracted_rows':[
            {'customer_code':{'value':'101'},'quantity_litres':{'value':'8.5','confidence':0.95}},
            {'customer_code':{'value':'102'},'quantity_litres':{'value':'7.0','confidence':0.95}},
            {'customer_code':{'value':'101'},'quantity_litres':{'value':'9.0','confidence':0.6}},
        ]}
    })
    r=env.post('/api/v3/collector/scan-preview',headers=actors['COLLECTOR'],files={'file':('milk.jpg',b'fake-data','image/jpeg')})
    assert r.status_code==200,r.text
    assert [x['code'] for x in r.json()['rows']]==['101','101']
    assert r.json()['rows'][1]['needs_review'] is True
    assert r.json()['unmatched_count']==1
    assert env.post('/api/v3/collector/scan-preview',headers=owner,files={'file':('milk.jpg',b'x','image/jpeg')}).status_code==403
    assert env.get('/api/v3/owner/quality-grid?collection_date=2026-11-08&shift=morning',headers=owner).json()['rows']==[]


def test_role_pages_mounted_and_legacy_scans_hidden_from_collectors(env):
    owner, actors, _, _=setup(env)
    for path in ['/ecosystem/collector.html','/ecosystem/owner.html','/ecosystem/farmer.html','/ecosystem/farmers.html']:
        response=env.get(path)
        assert response.status_code==200,path
    assert env.get('/api/v2/scans',headers=actors['COLLECTOR']).status_code==403
    assert env.get('/api/scans/1',headers=actors['COLLECTOR']).status_code==403
    assert env.get('/api/scans/1/image',headers=actors['COLLECTOR']).status_code==403
    assert env.get('/api/v2/scans',headers=owner).status_code==200
