"""Actual frozen financial settlement, notification parity and five farmer modes."""
from datetime import date
from decimal import Decimal as D
import pytest
from test_v381_billing_v3_reconciliation import fx
from test_v473_annual_bakshis import farmer, valued
from app.models import DairyBakshisRule, FarmerAnamatRule, MilkBonusAward, CustomerBill, LedgerEntry, V3MilkCollection
from app.services.settlements import SettlementService
from app.services.bill_presentation import bill_breakdown, farmer_bill
from app.services.milk_display import farmer_milk_message
from app.routes.experience import (finalize_billing, FinalizeBillingIn, credit_register,
                                   save_credit_register, CreditBatch, CreditRow)
START=date(2026,12,21)
END=date(2026,12,23)
REST=date(2026,12,24)
LAST=date(2026,12,31)


@pytest.mark.parametrize('mode,anamat,gross,held,net', [
    ('IMMEDIATE',0,435,0,435), ('DEFERRED',2,435,15,400),
    ('DEFERRED',0,435,15,420), ('NONE',0,420,0,420),
    ('IMMEDIATE',2,435,0,415)])
def test_five_modes_and_notification(fx, mode, anamat, gross, held, net):
    db,ctx,_=fx
    f=farmer(db,ctx,'4',mode)
    from app.models import FarmerBakshisRule
    db.query(FarmerBakshisRule).filter_by(farmer_id=f.id).one().effective_from=START
    db.add_all([DairyBakshisRule(dairy_id=ctx.dairy.id,effective_from=START,
        per_litre=D('1.50'),chart_basis='BASE'),
        FarmerAnamatRule(dairy_id=ctx.dairy.id,farmer_id=f.id,effective_from=START,per_litre=D(anamat))])
    _,v=valued(db,ctx,f,day=START)
    db.commit()
    bill=next(b for b in SettlementService(db,ctx.dairy.id).term_preview(START,END)['bills'] if b['customer_id']==f.id)
    assert (D(bill['milk_amount']),D(bill['bakshis_withheld']),D(bill['anamat_amount']),D(bill['payable']))==(gross,held,anamat*10,net)
    breakdown=bill_breakdown(bill)
    assert not breakdown['bakshis_notes'] and not breakdown['bakshis_cards']
    assert D(breakdown['net_difference'])==0
    assert ('दिवाळी बक्षीस राखीव' in str(breakdown['deductions']))==bool(held)
    shown=farmer_bill(bill)
    assert D(shown['milk_amount'])==gross-held
    assert D(shown['milk_lines'][0]['rate'])==(D(gross-held)/10)
    assert D(shown['milk_lines'][0]['amount'])==gross-held
    assert D(shown['bill_breakdown']['total_deductions'])==anamat*10
    assert D(shown['bill_breakdown']['net_difference'])==0
    assert 'बक्षीस' not in str(shown['bill_breakdown']['deductions'])
    assert 'bakshis_withheld' not in shown and 'bakshis_withheld' not in shown['milk_lines'][0]
    assert D(farmer_bill(shown)['milk_amount'])==gross-held
    message=farmer_milk_message(db,ctx.dairy.id,f.id,START,'morning','cow',10,3.5,8.5,v.rate_per_litre,v.amount,v.bakshis_withheld,v.bakshis_rate)
    assert f'दर: ₹{D(gross-held)/10:.2f}' in message
    assert 'बक्षीस' not in message
    if anamat: assert f'निव्वळ दूध रक्कम: ₹{net:.2f}' in message



def test_split_finalized_deferred_and_distribution_once(fx,monkeypatch):
    db,ctx,_=fx
    now=[END]
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:now[0])
    f=farmer(db,ctx,'4','DEFERRED')
    db.add(DairyBakshisRule(dairy_id=ctx.dairy.id,effective_from=START,per_litre=D('1.5'),chart_basis='BASE'))
    db.add(FarmerAnamatRule(dairy_id=ctx.dairy.id,farmer_id=f.id,effective_from=START,per_litre=D('2')))
    valued(db,ctx,f,day=START)
    db.commit()
    req=FinalizeBillingIn(start=START,end=END,early_close=True)
    first=finalize_billing(req,ctx,db)
    assert finalize_billing(req,ctx,db)['already_finalized']
    bill=db.query(CustomerBill).filter_by(period_id=first['period_id'],customer_id=f.id).one()
    assert D(bill.payable)==400 and len(bill.snapshot['milk_lines'])==1
    assert db.query(V3MilkCollection).filter_by(farmer_id=f.id).one().settled_bill_id==bill.id
    assert db.query(LedgerEntry).filter_by(entry_type='bakshis_deferred').one().amount==-15
    assert credit_register('BAKSHIS',REST,LAST,ctx,db)['rows']==[]
    now[0]=LAST
    rows=credit_register('REBATE',REST,LAST,ctx,db)['rows']
    assert D(rows[0]['available'])==10 and D(rows[0]['deferred_amount'])==15
    save_credit_register('REBATE',CreditBatch(start=REST,end=LAST,rows=[
        CreditRow(farmer_id=f.id,value=D('1.25'),expected_litres=10)]),ctx,db)
    second=finalize_billing(FinalizeBillingIn(start=REST,end=LAST),ctx,db)
    assert db.query(CustomerBill).filter_by(period_id=second['period_id'],customer_id=f.id).one().payable==D('12.50')
    award=db.query(MilkBonusAward).one()
    assert award.deferred_amount_snapshot==15 and award.amount_snapshot==D('12.50')
    assert credit_register('REBATE',date(2027,1,1),date(2027,1,10),ctx,db)['rows']==[]
