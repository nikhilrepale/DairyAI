"""V3.28 collector measurement writes must be idempotent and must not price milk."""
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from pydantic import ValidationError


def test_provisional_quality_batch_survives_retry_and_owner_can_review():
    from app.database import Base
    from app.models import (Dairy, User, DairyMembership, DairyCenter, CenterCollector,
                            Customer, CenterFarmer, V3MilkCollection, V3MilkQualityTest,
                            V3MilkValuation, V3Notification)
    from app.security import TenantContext
    from app.routes.collector_sync import SyncBatch, save_batch, reconcile
    from app.routes.owner_workflow import workflow_register

    engine = create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        dairy=Dairy(name='V328 Test Dairy', dairy_code='V328D');db.add(dairy);db.flush()
        user=User(name='Collector',email='collector-v328@example.invalid',password_hash='not-used');db.add(user);db.flush()
        owner=User(name='Owner',email='owner-v328@example.invalid',password_hash='not-used');db.add(owner);db.flush()
        membership=DairyMembership(dairy_id=dairy.id,user_id=user.id,role='COLLECTOR');db.add(membership)
        owner_member=DairyMembership(dairy_id=dairy.id,user_id=owner.id,role='OWNER');db.add(owner_member)
        center=DairyCenter(dairy_id=dairy.id,name='Main Center',code='C01');db.add(center);db.flush()
        db.add(CenterCollector(dairy_id=dairy.id,user_id=user.id,center_id=center.id))
        farmer=Customer(dairy_id=dairy.id,name='Farmer',code='104',active=True);db.add(farmer);db.flush()
        db.add(CenterFarmer(dairy_id=dairy.id,center_id=center.id,farmer_id=farmer.id))
        db.commit()
        collector_ctx=TenantContext(user=user,dairy=dairy,membership=membership)
        owner_ctx=TenantContext(user=owner,dairy=dairy,membership=owner_member)
        first_id=str(uuid4())
        first=SyncBatch.model_validate({'entries':[{
            'client_request_id':first_id,'farmer_id':farmer.id,'collection_date':'2026-11-19',
            'shift':'morning','milk_type':'cow','quantity_litres':'7.250',
            'collector_fat':'4.200','collector_snf':'8.500','operation':'CREATE',
        }]})
        result=save_batch(first,collector_ctx,db)
        assert result['confirmed']==1,result
        record=result['results'][0]['record']
        assert record['collector_fat']=='4.200' and record['collector_snf']=='8.500'
        assert record['status']=='RECEIVED'
        assert db.query(V3MilkQualityTest).count()==0
        assert db.query(V3MilkValuation).count()==0
        assert reconcile(first,collector_ctx,db)['results'][0]['state']=='confirmed'
        assert save_batch(first,collector_ctx,db)['confirmed']==1
        assert db.query(V3MilkCollection).count()==1
        owner_rows=workflow_register(owner_ctx,stage='CHECK',collection_date=date(2026,11,19),shift='morning',center_id=center.id,q='',cursor=None,limit=80,db=db)
        owner_row=owner_rows['rows'][0]
        assert owner_row['fat']=='4.200' and owner_row['snf']=='8.500'
        assert owner_row['quality_source']=='COLLECTOR_DRAFT'
        change=SyncBatch.model_validate({'entries':[{
            'client_request_id':str(uuid4()),'farmer_id':farmer.id,'collection_date':'2026-11-19',
            'shift':'morning','milk_type':'cow','quantity_litres':'8.000',
            'collector_fat':'4.500','collector_snf':'8.750','operation':'CORRECT',
            'collection_id':record['id'],'expected_version':record['version'],
        }]})
        assert save_batch(change,collector_ctx,db)['confirmed']==1
        assert reconcile(change,collector_ctx,db)['results'][0]['state']=='confirmed'
        updated=db.get(V3MilkCollection,record['id'])
        assert updated.collector_fat==Decimal('4.500') and updated.collector_snf==Decimal('8.750')
        assert db.query(V3MilkQualityTest).count()==0
        # Older clients omit collector_fat/snf; omission must preserve readings.
        old_client=SyncBatch.model_validate({'entries':[{
            'client_request_id':str(uuid4()),'farmer_id':farmer.id,
            'collection_date':'2026-11-19','shift':'morning','milk_type':'cow',
            'quantity_litres':'8.000','operation':'CORRECT','collection_id':updated.id,
            'expected_version':updated.version,
        }]})
        assert save_batch(old_client,collector_ctx,db)['confirmed']==1
        assert updated.collector_fat==Decimal('4.500')
        # Explicit null is a real correction that clears FAT but retains SNF.
        clear_fat=SyncBatch.model_validate({'entries':[{
            'client_request_id':str(uuid4()),'farmer_id':farmer.id,
            'collection_date':'2026-11-19','shift':'morning','milk_type':'cow',
            'quantity_litres':'8.000','operation':'CORRECT','collection_id':updated.id,
            'expected_version':updated.version,'collector_fat':None,
        }]})
        assert save_batch(clear_fat,collector_ctx,db)['confirmed']==1
        assert reconcile(clear_fat,collector_ctx,db)['results'][0]['state']=='confirmed'
        assert updated.collector_fat is None
        assert updated.collector_snf==Decimal('8.750')
    engine.dispose()


def test_invalid_fat_snf_are_rejected_and_duplicate_batch_does_not_partially_post():
    from app.routes.collector_sync import SyncBatch
    original={'client_request_id':str(uuid4()),'farmer_id':2,'collection_date':'2026-11-19',
             'shift':'evening','milk_type':'cow','quantity_litres':'8.000',
             'operation':'CREATE','collector_fat':'4.2','collector_snf':'8.5'}
    for field,value in [('collector_fat','16'),('collector_snf','21'),('collector_fat','-1')]:
        with pytest.raises(ValidationError):
            SyncBatch.model_validate({'entries':[{**original,field:value}]})
    with pytest.raises(ValidationError):
        SyncBatch.model_validate({'entries':[original,original]})
