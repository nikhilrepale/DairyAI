from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace as NS
import pytest
from fastapi import HTTPException
from test_v513_feed_accounts import fx513
from app.models import (Advance, BillingPeriod, CustomerBill, Customer, Dairy,
                        AuditLog, LedgerEntry, V3Notification, FarmerTermKapat)
from app.services.advance_worksheet import worksheet, save_agreements, AgreementBatch

DAY=date(2026,12,29)

def test_reconcile_actual_and_current_agreements(fx513, monkeypatch):
    from app.services import platform_remittance, advance_worksheet
    monkeypatch.setattr(platform_remittance,'india_today',lambda:DAY)
    monkeypatch.setattr(advance_worksheet,'india_today',lambda:DAY)
    db=fx513
    db.add(Advance(id=1,dairy_id=1,customer_id=1,principal=D(10000),outstanding=D(9000),
                   installment=D(1000),advance_date=date(2026,12,1),created_by=1))
    db.add(BillingPeriod(id=1,dairy_id=1,start_date=date(2026,12,1),end_date=date(2026,12,10),status='FINALIZED'))
    db.add(CustomerBill(dairy_id=1,customer_id=1,period_id=1,milk_amount=D(2000),feed_amount=D(0),
       advance_principal=D(1000),advance_interest=D(12),anamat_amount=D(0),payable=D(988),created_by=1,
       snapshot={'recovery':{'categories':{'advance_principal':{'old_due':'0','new_due':'1000'}}}}))
    db.commit()
    history=worksheet(db,1,date(2026,12,5),'term')['rows'][0]
    assert D(history['opening'])==0 and D(history['issued'])==10000
    assert D(history['balance'])==9000 and D(history['bill_repaid'])==1000 and D(history['actual_interest'])==12
    current=worksheet(db,1,DAY)['rows'][0]
    assert D(current['balance'])==9000 and current['settings']['values']['installment_total']=='1000.00'
    assert len(worksheet(db,1,DAY,'detail',1)['rows'])==3
    ctx=NS(dairy=db.get(Dairy,1),membership=NS(role='OWNER'),user=NS(id=1))
    batch=AgreementBatch(changes=[dict(customer_id=1,expected=current['settings']['expected'],installment_total='2000')])
    assert save_agreements(db,ctx,batch,advance_only=True)['saved']==1
    assert db.get(FarmerTermKapat,(1,1,date(2026,12,21))).installment_total==2000
    assert db.get(Advance,1).outstanding==9000
    assert db.query(CustomerBill).one().advance_principal==1000
    assert db.query(V3Notification).count()==db.query(LedgerEntry).count()==0
    with pytest.raises(HTTPException) as stale:
        save_agreements(db,ctx,batch,advance_only=True)
    assert stale.value.status_code==409
    db.rollback()
    ctx.membership.role='MANAGER'
    with pytest.raises(HTTPException) as denied:
        save_agreements(db,ctx,batch,advance_only=True)
    assert denied.value.status_code==403
    with pytest.raises(HTTPException):
        worksheet(db,1,DAY,'detail',2)


def test_farmer_directory_batch_is_atomic_and_preserves_history(fx513, monkeypatch):
    from app.services import advance_worksheet, platform_remittance, bakshis
    from app.models import FarmerAnamatRule, FarmerMasterProfile, FarmerMilkDifference
    from app.routes.centers import owner_farmer_register
    monkeypatch.setattr(platform_remittance,'india_today',lambda:DAY)
    monkeypatch.setattr(advance_worksheet,'india_today',lambda:DAY)
    monkeypatch.setattr(bakshis,'today',lambda:DAY)
    db=fx513
    ctx=NS(dairy=db.get(Dairy,1),membership=NS(role='OWNER'),user=NS(id=1))
    db.add(Customer(id=3,dairy_id=1,code='13',name='Second'))
    db.add(FarmerAnamatRule(dairy_id=1,farmer_id=1,effective_from=date(2026,12,1),per_litre=D(2)))
    db.commit()
    people=[db.get(Customer,i) for i in (1,3)]
    opts=advance_worksheet.settings(db,1,people,date(2026,12,21),full=True)
    bad=AgreementBatch(changes=[dict(customer_id=1,expected=opts[1]['expected'],anamat='3',difference='-1.5'),
                                dict(customer_id=3,expected='0'*64,installment_total='100')])
    with pytest.raises(HTTPException) as stale:
        save_agreements(db,ctx,bad)
    assert stale.value.status_code==409
    db.rollback()
    assert db.query(FarmerMasterProfile).count()==0
    assert db.query(FarmerMilkDifference).count()==0
    good=AgreementBatch(changes=[dict(customer_id=1,expected=opts[1]['expected'],anamat='3',difference='-1.5'),
                                 dict(customer_id=3,expected=opts[3]['expected'],installment_total='100')])
    assert save_agreements(db,ctx,good)['saved']==2
    assert db.query(FarmerAnamatRule).filter_by(farmer_id=1,effective_from=date(2026,12,1)).one().per_litre==2
    assert db.query(FarmerAnamatRule).filter_by(farmer_id=1,effective_from=date(2026,12,21)).one().per_litre==3
    assert db.query(FarmerMilkDifference).one().per_litre==D('-1.5')
    assert db.query(V3Notification).count()==db.query(LedgerEntry).count()==0
    data=owner_farmer_register(ctx,db,q='',center_id=None,offset=0,limit=250,compact=True,edit_values=True,bakshis_mode=None)
    assert len(data['rows'])==2
    assert D(data['rows'][0]['settings']['values']['anamat'])==3
    assert D(data['rows'][0]['settings']['values']['difference'])==D('-1.5')
