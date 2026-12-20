"""PDF exports must use finalized, dairy-scoped snapshots and never bank details."""
import os
os.environ.setdefault('DATABASE_URL', 'sqlite:///:memory:')

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
import re
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (Dairy, User, Customer, BillingPeriod, CustomerBill,
                        V3FarmerLogin)
from app.routes.experience import download_finalized_bills_pdf
from app.routes.ecosystem import download_farmer_bills_pdf, farmer_advance_request_pdf, farmer_dashboard
from app.services.pdf_statements import build_farmer_bills_pdf


def test_pdf_builder_marathi_and_multi_farmer():
    snapshot={'code':'009','name':'सारिका पाटील','has_activity':True,
              'litres':'10','milk_amount':'400','feed_amount':'20','payable':'380',
              'milk_lines':[{'date':'2026-11-01','session':'morning','litres':'10',
                             'fat':'4','snf':'8.5','rate':'40','amount':'400'}]}
    result=build_farmer_bills_pdf('चाचणी डेअरी',[
        {'start':'2026-11-01','end':'2026-11-10','snapshot':snapshot},
        {'start':'2026-11-01','end':'2026-11-10','snapshot':dict(snapshot,code='010')}])
    assert result.startswith(b'%PDF-') and result.rstrip().endswith(b'%%EOF')
    assert len(result)>10_000
    assert len(re.findall(rb'/Type\s*/Page\b', result)) == 1

    start=date(2026,11,1)
    lines=[{'date':(start+timedelta(days=day)).isoformat(),'session':shift,
            'milk_type':'cow','litres':'5.000','fat':'4','snf':'8.5','rate':'40','amount':'200'}
           for day in range(10) for shift in ('morning','evening')]
    compact=build_farmer_bills_pdf('चाचणी डेअरी',[{'start':start.isoformat(),
        'end':(start+timedelta(days=9)).isoformat(),
        'snapshot':dict(snapshot,milk_lines=lines,payable_in_words='तीन हजार आठशे पंच्याण्णव रुपये')}])
    assert len(re.findall(rb'/Type\s*/Page\b', compact)) == 1
    # Daily rows have grouped morning/evening headings and separate metric columns.
    from app.services.pdf_statements import _styles, _label
    styles = _styles(shaping=True)
    assert _label('फॅट', styles['compact_bold']).getPlainText() == 'फॅट'
    assert _label('SNF', styles['compact_bold']).getPlainText() == 'SNF'


def test_mixed_marathi_and_latin_runs_shape_without_reportlab_type1_failure():
    from app.services.pdf_statements import _label, _styles
    styles=_styles(shaping=True)
    for label in ('शेतकरी सही: ________________________',
                  'केंद्र: MH1 / तारीख 2026-12-01',
                  'तुम्हाला मिळणारी रक्कम रु. 5,935.00',
                  'सकाळ / गाय / फॅट 4.2'):
        width,height=_label(label,styles['body']).wrap(500,700)
        assert width<=500 and height>0


def test_owner_and_farmer_pdf_endpoints_are_scoped_and_finalized_only():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        dairy=Dairy(name='चाचणी डेअरी',dairy_code='PDF1')
        other=Dairy(name='Different',dairy_code='PDF2')
        user=User(name='सारिका पाटील',email='farmer-pdf@test.invalid',password_hash='x')
        db.add_all([dairy,other,user]);db.flush()
        farmer=Customer(dairy_id=dairy.id,code='009',name='सारिका पाटील')
        db.add(farmer);db.flush()
        db.add(V3FarmerLogin(dairy_id=dairy.id,user_id=user.id,farmer_id=farmer.id))
        term=BillingPeriod(dairy_id=dairy.id,start_date=date(2026,11,1),
                           end_date=date(2026,11,10),status='FINALIZED')
        draft=BillingPeriod(dairy_id=dairy.id,start_date=date(2026,11,11),
                            end_date=date(2026,11,20),status='DRAFT')
        db.add_all([term,draft]);db.flush()
        snapshot={'customer_id':farmer.id,'code':farmer.code,'name':farmer.name,
                  'has_activity':True,'litres':'10','milk_amount':'400',
                  'feed_amount':'20','payable':'380'}
        db.add(CustomerBill(dairy_id=dairy.id,customer_id=farmer.id,period_id=term.id,
                            milk_amount=Decimal('400'),feed_amount=Decimal('20'),
                            advance_principal=Decimal('0'),advance_interest=Decimal('0'),
                            anamat_amount=Decimal('0'),payable=Decimal('380'),
                            snapshot=snapshot,created_by=user.id))
        db.commit()
        owner=SimpleNamespace(dairy=dairy)
        own=download_finalized_bills_pdf(term.id,owner,None,db)
        assert own.media_type=='application/pdf'
        assert own.body.startswith(b'%PDF-')
        assert 'All_Farmers' in own.headers['content-disposition']
        assert download_finalized_bills_pdf(term.id,owner,farmer.id,db).body.startswith(b'%PDF-')
        assert download_finalized_bills_pdf(term.id,owner,farmer.id,db,layout='detail').body.startswith(b'%PDF-')
        for p,ctx in [(draft.id,owner),(term.id,SimpleNamespace(dairy=other))]:
            with pytest.raises(HTTPException) as failure:
                download_finalized_bills_pdf(p,ctx,None,db)
            assert failure.value.status_code==404
        with pytest.raises(HTTPException) as failure:
            download_finalized_bills_pdf(term.id,owner,farmer.id+1,db)
        assert failure.value.status_code==404

        member=SimpleNamespace(role='FARMER')
        farmer_context=SimpleNamespace(dairy=dairy,user=user,membership=member)
        dashboard=farmer_dashboard(farmer_context,date(2026,11,1),date(2026,11,10),db)
        assert dashboard['finance']['status']=='FINALIZED'
        assert len(dashboard['finalized_bills'])==1
        assert dashboard['finalized_bills'][0]['snapshot']['milk_amount']==snapshot['milk_amount']
        assert dashboard['finalized_bills'][0]['snapshot']['payable_in_words']=='तीनशे ऐंशी रुपये'
        result=download_farmer_bills_pdf(farmer_context,date(2026,11,1),date(2026,11,10),db)
        assert result.media_type=='application/pdf' and result.body.startswith(b'%PDF-')
        advance=farmer_advance_request_pdf(farmer_context,Decimal('20000'),db)
        assert advance.media_type=='application/pdf'
        assert advance.body.startswith(b'%PDF-')
        with pytest.raises(HTTPException) as failure:
            download_farmer_bills_pdf(farmer_context,date(2026,11,11),date(2026,11,20),db)
        assert failure.value.status_code==404
        with pytest.raises(HTTPException) as failure:
            farmer_advance_request_pdf(SimpleNamespace(dairy=dairy,membership=SimpleNamespace(role='COLLECTOR')),
                                       Decimal('500'),db)
        assert failure.value.status_code==403
    engine.dispose()


def test_pdf_render_retry_rebuilds_without_shaping(monkeypatch):
    from app.services import pdf_statements as pdf
    original = pdf._pdf
    attempts = []
    def fail_once(story, pagesize=None):
        attempts.append(story[0].style.shaping)
        if len(attempts) == 1:
            raise RuntimeError('simulated shaping failure')
        return original(story, pagesize=pagesize) if pagesize else original(story)
    monkeypatch.setattr(pdf, '_pdf', fail_once)
    result = pdf.build_advance_request_pdf('चाचणी', 'सारिका', '1', 500, date(2026, 12, 4))
    assert attempts == [1, 0]
    assert result.startswith(b'%PDF-')
