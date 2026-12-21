"""The compact register and single-centre import remain tenant-scoped and bounded."""
import hashlib
import json
from datetime import date, timedelta
from decimal import Decimal

from test_v429_production import env
from test_v441_workbook_import import authority


def test_compact_financial_settings_match_full_register(env):
    from app.models import Dairy, User, FarmerMasterProfile, FarmerMilkDifference, Customer
    client, tokens, ids, foreign, _, center, session, _ = env
    with session() as db:
        did = db.query(Dairy.id).filter_by(dairy_code='T429').scalar()
        owner = db.query(User.id).filter_by(email='OWNER@example.invalid').scalar()
        foreign_dairy = db.query(Customer.dairy_id).filter_by(id=foreign).scalar()
        db.add_all([
            FarmerMasterProfile(dairy_id=did, farmer_id=ids[0], bachat_per_litre=Decimal('1.125'), term_interest_rate=Decimal('0')),
            FarmerMasterProfile(dairy_id=did, farmer_id=ids[1], bachat_per_litre=Decimal('0.500'), term_interest_rate=Decimal('1.25')),
            FarmerMasterProfile(dairy_id=foreign_dairy, farmer_id=foreign, bachat_per_litre=Decimal('99'), term_interest_rate=Decimal('99')),
        ])
        for days, value in [(-2, '0.2'),(-1,'-0.125'),(1,'9.9')]:
            db.add(FarmerMilkDifference(dairy_id=did, customer_id=ids[0], per_litre=Decimal(value),
                                      effective_from=date.today()+timedelta(days=days), created_by=owner))
        db.commit()
    path='/api/v3/owner/farmer-register'
    def get(params,role='OWNER'):
        res=client.get(path,params=params,headers=tokens[role])
        assert res.status_code==200,res.text
        return {r['id']:r for r in res.json()['rows']}
    compact=get({'compact':True,'center_id':center})
    full=get({'center_id':center})
    f=compact[ids[0]]
    assert Decimal(f['bachat_per_litre'])==Decimal('1.125')
    assert Decimal(f['difference_per_litre'])==Decimal('-0.125')
    assert Decimal(f['term_interest_rate'])==0
    assert compact[ids[2]]['term_interest_rate'] is None
    for fid,row in compact.items():
        for key in ('bachat_per_litre','difference_per_litre','term_interest_rate'):
            assert Decimal(row[key])==Decimal(full[fid][key]) if row[key] is not None else full[fid][key] is None
        assert 'masked_account' not in row
    assert foreign not in compact
    assert set(get({'compact':True},'OWNER2'))=={foreign}
    assert ids[0] in get({'compact':True,'q':'1','center_id':center})
    assert not get({'compact':True,'q':'nonexistent'})


def test_single_centre_csv_without_centre_column_requires_one_mapping(env):
    from app.models import Customer
    client, tokens, _, _, _, center, session, _ = env
    did, admin = authority(client, session)
    payload=b'roll,name\n025,Alpha Farmer\n26,Beta Farmer\n'
    path=f'/api/platform/dairies/{did}/setup/farmers/workbook'
    def request(mapping,commit=False,row_centers=None,body=payload):
        return client.post(path,headers=admin,files={'file':('single.csv',body,'text/csv')},
                    data={'mapping':json.dumps(mapping),'row_centers':json.dumps(row_centers or {}),
                          'commit':str(commit).lower(),'expected_digest':hashlib.sha256(body).hexdigest()})
    preview=request({}).json()
    assert preview['centers']==[{'code':'','count':2}]
    assert preview['counts']=={'unmapped':2}
    assert request({},True).status_code==409
    dest={'':{'id':center}}
    pre=request(dest).json()
    assert pre['counts']=={'ready':2}
    assert {r['target'] for r in pre['rows']}=={center}
    # Per-row destination is an explicit exception, not a duplicate inherited mapping.
    override={'3':{'name':'Second centre'}}
    pre=request(dest,row_centers=override).json()
    assert {r['target'] for r in pre['rows']}=={center,'Second centre'}
    result=request(dest,True)
    assert result.status_code==200,result.text
    assert result.json()['imported']==2
    assert request(dest,True).json()['imported']==0
    with session() as db:
        added=db.query(Customer).filter_by(dairy_id=did,center_id=center).filter(Customer.code.in_(['025','26'])).all()
        assert {f.code for f in added}=={'025','26'}
    # Repeated rolls in same inherited centre are still blocked.
    duplicate=b'roll,name\n28,Alpha Farmer\n28,Beta Farmer\n'
    assert request(dest,body=duplicate).json()['counts']=={'blocked':2}
    assert request(dest,True,body=duplicate).status_code==409
