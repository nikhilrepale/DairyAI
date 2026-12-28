"""v498 read-only overview, scoped notifications, and advisory comparisons."""
from datetime import date, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from test_v381_billing_v3_reconciliation import fx, v3
from app.models import (Customer, Dairy, User, V3FarmerLogin, CustomerBill, BillingPeriod,
    Advance, AdvanceRepayment, AnamatEntry, V3MilkValuation, V3Notification, V3OutboxEvent,
    FarmerMasterProfile, FarmerAnamatRule, DairyKapatVersion, DairyWorker, SalaryRun, SalaryLine)
from app.routes.ecosystem import farmer_dashboard, farmer_year_summary, farmer_advance_history
from app.routes.experience import give_advance, AdvanceIn, bill_preview, finalize_billing, DateRange
from app.services.farmer_overview import annual_summary, advance_history
from app.services.rate_charts import RateChartService
from app.services.rate_notices import publish_purchase_change, current_benchmark
from app.services.accounting_comparison import previous_bills, previous_payroll

DAY=date(2026,12,21)
YEND=date(2026,12,24)


def snapshot(db,ctx,f,start,end,*,net='10000',litres='100',milk='4000',held='150',detail=True):
    p=BillingPeriod(dairy_id=ctx.dairy.id,start_date=start,end_date=end,status='FINALIZED')
    db.add(p);db.flush()
    s={'litres':litres,'milk_amount':milk,'bakshis_withheld':held,'anamat_amount':'200',
       'total_earnings':milk,'total_deductions':str(D(milk)-D(net)),'payable':net}
    if detail:s['anamat_rate_details']=[{'date':str(start),'rate':'2','litres':litres,'amount':'200'}]
    bill=CustomerBill(dairy_id=ctx.dairy.id,customer_id=f.id,period_id=p.id,status='FINALIZED',
        milk_amount=D(milk),feed_amount=0,advance_principal=0,advance_interest=0,anamat_amount=200,
        payable=D(net),snapshot=s,created_by=ctx.user.id)
    db.add(bill);db.flush();return bill


def test_annual_summary_finalized_plus_sent_without_double_count(fx):
    db,ctx,f=fx;did=ctx.dairy.id
    bill=snapshot(db,ctx,f,date(2026,12,1),date(2026,12,10),net='3800')
    db.add(AnamatEntry(dairy_id=did,customer_id=f.id,entry_date=date(2026,12,10),amount=200,
        entry_type='withheld',reference='bill-annual',created_by=ctx.user.id))
    # Old unlinked records in finalized date must not be counted twice.
    v3(db,ctx,f,day=date(2026,12,1),litres='100')
    r=v3(db,ctx,f,day=DAY,litres='10')
    val=db.query(V3MilkValuation).filter_by(collection_id=r.id).one();val.bakshis_withheld=D('15')
    v3(db,ctx,f,day=DAY+timedelta(days=1),delivery='READY')
    v3(db,ctx,f,day=DAY+timedelta(days=2),state='RECEIVED',delivery='CHECK')
    second=Customer(dairy_id=did,code='9',name='Other');db.add(second);db.flush();v3(db,ctx,second,day=DAY)
    db.commit()
    a=annual_summary(db,did,f.id,2026,today=YEND)
    assert D(a['litres'])==110 and D(a['milk_earnings'])==4245
    assert D(a['anamat_eligible_litres'])==100 and D(a['anamat_deposited'])==200
    assert D(annual_summary(db,did,f.id,2025,today=YEND)['litres'])==0
    assert D(annual_summary(db,did,second.id,2026,today=YEND)['litres'])==10
    # An unallocated annual rate or missing historical detail is not estimated.
    bill.snapshot={k:v for k,v in bill.snapshot.items() if k!='anamat_rate_details'};db.flush()
    assert annual_summary(db,did,f.id,2026,today=YEND)['anamat_eligible_litres'] is None


def farmer_context(db,ctx,f):
    u=User(name='Farmer',email='v498-farmer@test.invalid',password_hash='x')
    db.add(u);db.flush();db.add(V3FarmerLogin(dairy_id=ctx.dairy.id,user_id=u.id,farmer_id=f.id));db.flush()
    return SimpleNamespace(dairy=ctx.dairy,user=u,membership=SimpleNamespace(role='FARMER'))


def test_advance_notice_and_scoped_history_include_repaid(fx):
    db,ctx,f=fx;did=ctx.dairy.id
    body=AdvanceIn(customer_id=f.id,principal=D('8000'),installment=D('1000'),advance_date=DAY,
        request_id=str(uuid4()),note='test')
    first=give_advance(body,ctx,db);assert give_advance(body,ctx,db)['created'] is False
    assert db.query(V3Notification).filter_by(kind='ADVANCE_DISBURSED').count()==1
    assert db.query(V3OutboxEvent).filter_by(event_type='ADVANCE_DISBURSED').count()==1
    n=db.query(V3Notification).filter_by(kind='ADVANCE_DISBURSED').one()
    assert '8,000.00' in n.message and '21/12/2026' in n.message
    retired=Advance(dairy_id=did,customer_id=f.id,principal=6000,outstanding=0,installment=3000,
        advance_date=date(2026,10,4),created_by=ctx.user.id)
    db.add(retired);db.flush()
    bill=snapshot(db,ctx,f,date(2026,10,21),date(2026,10,31),net='3800')
    db.add(AdvanceRepayment(dairy_id=did,advance_id=retired.id,bill_id=bill.id,amount=6000,interest=100));db.flush()
    fc=farmer_context(db,ctx,f)
    h=farmer_advance_history(fc,db)
    assert D(h['principal'])==14000 and D(h['outstanding'])==8000 and D(h['repaid'])==6000
    assert [x['id'] for x in h['advances']]==[first['id'],retired.id]
    assert h['advances'][1]['repayments'][0]['interest']=='100.00'
    with pytest.raises(HTTPException) as exc:
        farmer_advance_history(SimpleNamespace(dairy=ctx.dairy,user=ctx.user,membership=SimpleNamespace(role='COLLECTOR')),db)
    assert exc.value.status_code==403


def chart(service,rate,day,expected=None,purpose='PURCHASE',kind='cow'):
    return service.save_and_activate(dict(name='Rate',milk_type=kind,purpose=purpose,chart_type='FIXED_RATE',
        match_policy='EXACT_MATCH',fixed_rate=D(rate),effective_from=day,effective_to=None,entries=[]),expected)


def test_rate_benchmark_and_batch_notices_personalized(fx,monkeypatch):
    db,ctx,f=fx;did=ctx.dairy.id
    monkeypatch.setattr('app.services.rate_notices.india_today',lambda:YEND)
    immediate=Customer(dairy_id=did,code='7',name='Immediate')
    buffalo=Customer(dairy_id=did,code='8',name='Buffalo')
    db.add_all([immediate,buffalo]);db.flush()
    db.add_all([FarmerMasterProfile(dairy_id=did,farmer_id=buffalo.id,milk_category='BUFFALO'),
        FarmerAnamatRule(dairy_id=did,farmer_id=f.id,effective_from=DAY,per_litre=D('2'))])
    # Versioned basic policy routes deferred/immediate via Anamat.
    db.add(DairyKapatVersion(dairy_id=did,effective_from=DAY,definition={
        'enabled':['anamat','bonus'],'anamat_rate':'0','bonus_rate':'1.5','bonus_mode':'AUTO_ANAMAT','chart_basis':'BASE'
    },approved_by=ctx.user.id,approval_note='Test approved'))
    db.flush()
    service=RateChartService(db,did,ctx.user.id)
    first=chart(service,'40',date(2026,12,1))
    revised=chart(service,'42',DAY,first.id)
    publish_purchase_change(service,revised,first,repriced=True);db.flush()
    assert db.query(V3Notification).filter_by(kind='RATE_CHANGED').count()==2
    assert db.query(V3OutboxEvent).filter_by(event_type='RATE_CHANGED').count()==2
    note=lambda fid:db.query(V3Notification).filter_by(kind='RATE_CHANGED',farmer_id=fid).one().message
    assert '42.00' in note(f.id) and '43.50' in note(immediate.id)
    assert '21/12/2026' in note(f.id) and '24/12/2026' in note(f.id)
    assert 'अंतिम बिले बदलणार नाहीत' in note(f.id)
    assert D(current_benchmark(db,did,f.id,'COW1',YEND)['rate'])==42
    assert D(current_benchmark(db,did,immediate.id,'COW1',YEND)['rate'])==D('43.5')
    assert current_benchmark(db,did,buffalo.id,'BUFFALO',YEND)['rate'] is None
    future=chart(service,'44',YEND+timedelta(days=1),revised.id)
    publish_purchase_change(service,future,revised);db.flush()
    assert D(current_benchmark(db,did,f.id,'COW1',YEND)['rate'])==42
    assert D(current_benchmark(db,did,f.id,'COW1',YEND+timedelta(days=1))['rate'])==44


def test_prior_term_and_salary_comparison_is_advisory(fx):
    db,ctx,f=fx;did=ctx.dairy.id
    bill=snapshot(db,ctx,f,date(2026,12,1),date(2026,12,10),net='10000',milk='15000')
    p=previous_bills(db,did,date(2026,12,11),date(2026,12,20),today=YEND)
    assert p['rows'][str(f.id)]=={'net':'10000.00','gross':'15000','deductions':'5000','milk':'15000'}
    assert previous_bills(db,did,date(2026,12,11),date(2026,12,19),today=YEND) is None
    assert previous_bills(db,did,date(2026,12,11),date(2026,12,20),today=date(2026,12,19)) is None
    assert previous_bills(db,did+1,date(2026,12,11),date(2026,12,20),today=YEND) is None
    worker=DairyWorker(dairy_id=did,employee_code='W1',full_name='Worker',role='WORKER',monthly_salary=15000)
    db.add(worker);db.flush()
    run=SalaryRun(dairy_id=did,year=2026,month=11,status='FINALIZED',created_by=ctx.user.id)
    db.add(run);db.flush()
    db.add(SalaryLine(dairy_id=did,run_id=run.id,worker_id=worker.id,worker_name_snapshot='Worker',
        worker_code_snapshot='W1',role_snapshot='WORKER',base_salary=15000,allowance=0,deduction=5000,net_salary=10000))
    db.flush()
    assert D(previous_payroll(db,did,2026,12)['rows'][str(worker.id)]['net'])==10000
    assert previous_payroll(db,did+1,2026,12) is None
    assert previous_payroll(db,did,2027,1) is None
    assert bill.snapshot['payable']=='10000'


def test_purchase_activation_routes_notify_once_and_dashboard_has_overview(fx,monkeypatch):
    from app.routes.rate_charts import (save_current_rate_chart, create_rate_chart, activate_rate_chart)
    from app.schemas import SaveActiveRateChartIn, MilkRateChartIn
    db,ctx,f=fx;did=ctx.dairy.id
    monkeypatch.setattr('app.services.rate_notices.india_today',lambda:YEND)
    def body(rate,day,purpose='PURCHASE'):
        return dict(name='Test chart',milk_type='cow',purpose=purpose,chart_type='FIXED_RATE',
                    match_policy='EXACT_MATCH',fixed_rate=D(rate),effective_from=day,entries=[])
    first=save_current_rate_chart(SaveActiveRateChartIn(**body('40',date(2026,12,1)),expected_active_id=None),ctx,db)
    assert db.query(V3Notification).filter_by(kind='RATE_CHANGED').count()==0
    revised=save_current_rate_chart(SaveActiveRateChartIn(**body('42',DAY),expected_active_id=first['id']),ctx,db)
    assert db.query(V3Notification).filter_by(kind='RATE_CHANGED').count()==1
    future=create_rate_chart(MilkRateChartIn(**body('44',date(2026,12,25))),ctx,db)
    assert db.query(V3Notification).filter_by(kind='RATE_CHANGED').count()==1
    activate_rate_chart(future['id'],ctx,db)
    with pytest.raises(HTTPException):
        activate_rate_chart(future['id'],ctx,db)
    assert db.query(V3Notification).filter_by(kind='RATE_CHANGED').count()==2
    sale=save_current_rate_chart(SaveActiveRateChartIn(**body('45',DAY,'SALE'),expected_active_id=None),ctx,db)
    assert db.query(V3OutboxEvent).filter_by(event_type='RATE_CHANGED').count()==2
    fc=farmer_context(db,ctx,f)
    from app.services.platform_remittance import india_today
    today=india_today()
    dashboard=farmer_dashboard(fc,DAY,YEND,db)
    assert dashboard['annual']['year']==today.year
    assert D(dashboard['advance_summary']['outstanding'])==0
    assert dashboard['benchmark']['fat']=='3.5'
    assert dashboard['benchmark']['snf']=='8.5'


def test_v527_current_term_and_today_are_independent_of_historical_range(fx, monkeypatch):
    db, ctx, farmer = fx
    monkeypatch.setattr('app.services.farmer_overview.india_today', lambda: YEND)
    v3(db, ctx, farmer, day=date(2026,12,1), litres='10')
    v3(db, ctx, farmer, day=YEND, litres='15')
    other=Customer(dairy_id=ctx.dairy.id,code='99',name='Other farmer')
    db.add(other);db.flush()
    v3(db, ctx, other, day=YEND, litres='60')
    db.commit()
    fc=farmer_context(db,ctx,farmer)
    dashboard=farmer_dashboard(fc,date(2026,12,1),date(2026,12,10),db)
    assert D(dashboard['summary']['litres'])==10
    assert dashboard['current_term_summary']['start']=='2026-12-21'
    assert dashboard['current_term_summary']['end']=='2026-12-31'
    assert D(dashboard['current_term_summary']['litres'])==15
    assert len(dashboard['today_rows'])==1
    assert D(dashboard['today_rows'][0]['litres'])==15
    assert dashboard['today_rows'][0]['farmer_id']==farmer.id
