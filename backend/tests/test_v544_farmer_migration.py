"""Name-only migration, optional fields, existing identities and tenant safety."""
import io
import json
from decimal import Decimal

from test_v429_production import env, configure_test_rates, item
from test_v441_workbook_import import authority

OWNER_PATH = '/api/v3/onboarding/admin/farmers/migration'


def send(client, headers, body, options, *, path=OWNER_PATH, filename='names.csv', digest=None):
    return client.post(path, headers=headers, files={'file':(filename,body,'application/octet-stream')},
                       data={'options':json.dumps(options),'commit':str(digest is not None).lower(),
                             'expected_digest':digest or ''})


def test_names_only_roll_preservation_no_side_effects_and_retry(env):
    from app.models import Customer, CustomerBill, FarmerMasterProfile, CenterFarmer, V3Notification, V3OutboxEvent
    client, tokens, ids, foreign, period, cid, session, _ = env
    with session() as db:
        old=db.get(Customer, ids[-1]);old.active=False
        db.commit()
    opts={'mode':'names','default_center':{'id':cid}}
    body='नाव,रोल नंबर,फोन\nगणेश पाटील,,9876500011\nसुरेश पाटील,021,\n'.encode()
    first=send(client,tokens['OWNER'],body,opts)
    assert first.status_code==200,first.text
    p=first.json()
    assert p['counts']=={'ready':2}
    assert [r['roll'] for r in p['rows']]==['22','021']
    with session() as db:assert db.query(Customer).count()==21
    assert send(client,tokens['COLLECTOR'],body,opts).status_code==403
    assert send(client,tokens['FARMER'],body,opts).status_code==403
    assert send(client,tokens['OWNER2'],body,opts).status_code==422
    assert send(client,tokens['OWNER'],body,opts,digest='wrong').status_code==409
    out=send(client,tokens['OWNER'],body,opts,digest=p['digest'])
    assert out.status_code==200,out.text
    assert out.json()['imported']==2
    with session() as db:
        farmers=db.query(Customer).filter(Customer.name.in_(['गणेश पाटील','सुरेश पाटील'])).all()
        assert {f.code for f in farmers}=={'22','021'}
        assert all(not f.phone and not f.bank_details_encrypted and f.active for f in farmers)
        fids=[f.id for f in farmers];new_id=farmers[0].id
        assert db.query(CenterFarmer).filter(CenterFarmer.farmer_id.in_(fids)).count()==2
        assert db.query(FarmerMasterProfile).filter(FarmerMasterProfile.farmer_id.in_(fids)).count()==2
        assert db.get(Customer,ids[-1]).active is False
        bill=db.query(CustomerBill).filter_by(period_id=period,customer_id=ids[0]).one()
        assert bill.payable==Decimal('400') and bill.snapshot['name']=='Farmer 1'
        assert db.get(Customer,foreign).name=='Other Farmer'
        assert db.query(V3Notification).count()==db.query(V3OutboxEvent).count()==0
    assert send(client,tokens['OWNER'],body,opts,digest=p['digest']).json()['imported']==0
    assert send(client,tokens['OWNER'],body,opts).json()['already_imported']
    # A new name-only file is flagged, not silently merged.
    similar='name\nगणेश पाटील\n'.encode()
    duplicate=send(client,tokens['OWNER'],similar,opts).json()
    assert duplicate['counts']=={'duplicate':1}
    assert send(client,tokens['OWNER'],similar,opts,digest=duplicate['digest']).status_code==409
    skip={**opts,'decisions':{'2':'skip'}}
    reviewed=send(client,tokens['OWNER'],similar,skip).json()
    assert reviewed['counts']=={'skipped':1}
    assert send(client,tokens['OWNER'],similar,skip,digest=reviewed['digest']).json()['imported']==0
    # Collector register accepts a new no-phone farmer.
    configure_test_rates(session,new_id)
    rec=client.post('/api/v3/collector/collections/batch',headers=tokens['COLLECTOR'],
                    json={'entries':[item(new_id)]})
    assert rec.status_code==200,rec.text
    assert rec.json()['confirmed']==1,rec.text
    from datetime import date
    from app.services.settlements import term_for
    r=rec.json()['results'][0]['record']
    confirmed=client.post(f"/api/v3/owner/workflow/collections/{r['id']}/confirm-send",headers=tokens['OWNER'],
                          json={'expected_version':r['version'],'quantity_litres':'8.5','fat':'3.5','snf':'8.5'})
    assert confirmed.status_code==200,confirmed.text
    start,end=term_for(date.today())
    bill=client.get(f'/api/v2/billing/preview?start={start}&end={end}',headers=tokens['OWNER'])
    assert bill.status_code==200,bill.text
    new_bill=next(b for b in bill.json()['bills'] if b['customer_id']==new_id)
    assert Decimal(new_bill['milk_amount'])==Decimal('340')


def test_xlsx_admin_multicentre_and_completion(env):
    from openpyxl import Workbook
    from app.models import Customer, DairyCenter, FarmerMasterProfile
    from app.services.banking import decrypt_details
    client,tokens,ids,foreign,_,cid,session,_=env
    did, admin=authority(client,session)
    path=f'/api/platform/dairies/{did}/setup/farmers/migration'
    wb=Workbook();ws=wb.active
    ws.append(['CenterCode','Code','Name','PhoneNo'])
    ws.append(['A','041','Demo One','9876500041'])
    ws.append(['B','041','Demo Two','9876500042'])
    buf=io.BytesIO();wb.save(buf);body=buf.getvalue()
    opts={'mode':'full','mapping':{'A':{'id':cid},'B':{'name':'Second centre'}}}
    assert send(client,tokens['OWNER'],body,opts,path=path,filename='fixture.xlsx').status_code in (401,403)
    p=send(client,admin,body,opts,path=path,filename='fixture.xlsx')
    assert p.status_code==200,p.text
    assert p.json()['counts']=={'ready':2}
    assert '9876500041' not in p.text
    r=send(client,admin,body,opts,path=path,filename='fixture.xlsx',digest=p.json()['digest'])
    assert r.status_code==200,r.text
    with session() as db:
        fs=db.query(Customer).filter_by(dairy_id=did,code='041').all()
        assert len(fs)==2 and len({f.center_id for f in fs})==2
        assert {f.phone for f in fs}=={'9876500041','9876500042'}
        farmer=next(f for f in fs if f.name=='Demo One');fid=farmer.id
        assert farmer.center_id==cid
    update=b'code,name,phone,village,English Name,A/c No,bank,ifsc,adhar\n041,Demo One,9876500055,Test village,Demo One,001234567890,Test Bank,ABCD0123456,223456789012\n'
    options={'mode':'complete','default_center':{'id':cid},'include_bank':True,'include_identity':True}
    p=send(client,tokens['OWNER'],update,options)
    assert p.status_code==200,p.text
    assert p.json()['counts']=={'update':1}
    assert '001234567890' not in p.text and '223456789012' not in p.text
    r=send(client,tokens['OWNER'],update,options,digest=p.json()['digest'])
    assert r.status_code==200,r.text
    with session() as db:
        f=db.get(Customer,fid)
        assert f.phone=='9876500041' and f.village=='Test village'
        assert decrypt_details(f.bank_details_encrypted)['account_number']=='001234567890'
        assert db.query(FarmerMasterProfile).filter_by(farmer_id=fid).one().aadhaar_last4=='9012'
        assert db.query(Customer).filter_by(dairy_id=did).count()==22


def test_stale_plan_conflicts_and_optional_phone(env):
    from app.models import Customer, DairyCenter
    client,tokens,ids,foreign,_,cid,session,_=env
    with session() as db:
        f=db.get(Customer,ids[0]);did=f.dairy_id;f.phone='9876500001'
        db.commit()
    opts={'mode':'full','default_center':{'id':cid}}
    body=b'name,phone\nFresh One,9876500001\nFresh Two,bad\n'
    p=send(client,tokens['OWNER'],body,opts).json()
    assert p['counts']=={'ready':2}
    assert all('phone' not in r['fields'] and r['warnings'] for r in p['rows'])
    with session() as db:
        db.add(Customer(dairy_id=did,center_id=cid,code='21',name='Other addition'));db.commit()
    assert send(client,tokens['OWNER'],body,opts,digest=p['digest']).status_code==409
    p=send(client,tokens['OWNER'],body,opts).json()
    assert send(client,tokens['OWNER'],body,opts,digest=p['digest']).json()['imported']==2
    conflict=b'code,name\n1,Wrong name\n001,Another name\n'
    p=send(client,tokens['OWNER'],conflict,opts).json()
    assert p['counts']=={'blocked':2}
    assert send(client,tokens['OWNER'],conflict,opts,digest=p['digest']).status_code==409
