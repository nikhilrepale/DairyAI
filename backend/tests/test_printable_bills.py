"""Offline assertions: printed bills use only tenant-scoped finalized snapshots."""
import os
os.environ.setdefault('DATABASE_URL', 'sqlite:///:memory:')
from datetime import date
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Dairy, User, Customer, BillingPeriod, CustomerBill
from app.routes.experience import finalized_bills, download_settlement_excel
from app.routes.banking import payment_preview


def test_print_endpoint_restricts_dairy_and_draft():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        d1=Dairy(name='Pilot',dairy_code='P1')
        d2=Dairy(name='Other',dairy_code='P2')
        owner=User(name='Owner',email='owner@test.invalid',password_hash='x')
        db.add_all([d1,d2,owner]);db.flush()
        farmer=Customer(dairy_id=d1.id,code='007',name='सारिका पाटील')
        db.add(farmer);db.flush()
        period=BillingPeriod(dairy_id=d1.id,start_date=date(2026,11,1),end_date=date(2026,11,10),status='FINALIZED')
        draft=BillingPeriod(dairy_id=d1.id,start_date=date(2026,11,11),end_date=date(2026,11,20),status='DRAFT')
        db.add_all([period,draft]);db.flush()
        snapshot={'customer_id':farmer.id,'code':farmer.code,'name':farmer.name,'has_activity':True,
                  'milk_amount':'400.00','payable':'380.00','payout':'380.00',
                  'milk_lines':[{'date':'2026-11-01','session':'morning','litres':'10','fat':'3.5',
                                 'snf':'8.5','rate':'40','amount':'400'}]}
        db.add(CustomerBill(dairy_id=d1.id,customer_id=farmer.id,period_id=period.id,
            milk_amount=Decimal('400'),feed_amount=Decimal('0'),advance_principal=Decimal('0'),
            advance_interest=Decimal('0'),anamat_amount=Decimal('20'),payable=Decimal('380'),
            snapshot=snapshot,created_by=owner.id));db.commit()
        ctx=SimpleNamespace(dairy=d1)
        result=finalized_bills(period.id,ctx,db)
        assert result['bills'][0]['name']=='सारिका पाटील'
        assert result['bills'][0]['milk_lines'][0]['amount']=='400'
        with pytest.raises(HTTPException) as exc:
            finalized_bills(draft.id,ctx,db)
        assert exc.value.status_code==404
        with pytest.raises(HTTPException) as exc:
            finalized_bills(period.id,SimpleNamespace(dairy=d2),db)
        assert exc.value.status_code==404
        # A bank-ready row is not required for a printable farmer bill.
        preview=payment_preview(period.id,ctx,Response(),None,db)
        assert preview['eligible']==1
        assert preview['ready']==0
        assert any(x['code']=='DAIRY' for x in preview['missing'])
        excel=download_settlement_excel(period.id,ctx,db)
        assert excel.media_type.endswith('spreadsheetml.sheet')
        with ZipFile(BytesIO(excel.body)) as archive:
            xml=ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
            cells={node.attrib['r']:node for node in xml.iter() if node.tag.endswith('}c')}
            assert 'A2' in cells and 'P2' in cells
            assert '007' in ''.join(cells['A2'].itertext())
            assert '380' in ''.join(cells['T2'].itertext())
        for wrong_period,wrong_tenant in [(draft.id,ctx),(period.id,SimpleNamespace(dairy=d2))]:
            with pytest.raises(HTTPException) as exc:
                download_settlement_excel(wrong_period,wrong_tenant,db)
            assert exc.value.status_code==404

    engine.dispose()
