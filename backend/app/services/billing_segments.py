"""A one-off close splits a calendar term; it never changes its cadence."""
from datetime import timedelta
from fastapi import HTTPException
from ..models import BillingPeriod, CustomerBill, SettlementCreditDraft, AnnualMilkRebate, MilkBonusAward, AuditLog, DairyRuleRelease

def calendar_bounds(day,db=None,did=None):
    from .settlements import term_for
    return term_for(day,db,did)

def open_segment(db, did, day):
    start,end=calendar_bounds(day,db,did)
    cursor=start
    periods=db.query(BillingPeriod).filter(BillingPeriod.dairy_id==did,
        BillingPeriod.status=='FINALIZED', BillingPeriod.start_date<=end,
        BillingPeriod.end_date>=start).order_by(BillingPeriod.start_date).all()
    for period in periods:
        if period.start_date>cursor:break
        cursor=max(cursor,period.end_date+timedelta(days=1))
    return cursor,end

def segment_info(db,did,start,end):
    """Only normal-calendar-contained intervals use the split accounting policy."""
    normal_start,normal_end=calendar_bounds(start,db,did)
    if end>normal_end:return None
    if end==normal_end and start==normal_start:return None
    # Earlier arbitrary historical periods retain legacy calculations unless
    # explicitly split, or following a recorded partial close.
    earlier=db.query(BillingPeriod).filter_by(dairy_id=did,status='FINALIZED').filter(
        BillingPeriod.start_date>=normal_start,BillingPeriod.end_date<start).order_by(BillingPeriod.end_date).all()
    earlier=[p for p in earlier if recorded_early(db,did,p.start_date,p.end_date)]
    return normal_start,normal_end,earlier

def recorded_early(db,did,start,end):
    period=db.query(BillingPeriod.id).filter_by(dairy_id=did,start_date=start,end_date=end,status='FINALIZED').first()
    if not period:return False
    return any(a.details and a.details.get('early_close') is True
               for a in db.query(AuditLog).filter_by(dairy_id=did,action='bills_finalized',
                   entity_type='billing_period',entity_id=str(period[0])).all())

def is_early_segment(db,did,start,end):
    from .platform_remittance import india_today
    info=segment_info(db,did,start,end)
    return bool(info and end<info[1] and (info[2] or recorded_early(db,did,start,end)
                    or start==info[0] and calendar_bounds(india_today(),db,did)[0]==info[0]))

def is_closing_window(db,did,start,end):
    return (start,end)==calendar_bounds(start,db,did) or (start,end)==open_segment(db,did,start)

def validate_close(db,did,start,end,today,early_close):
    normal_start,normal_end=calendar_bounds(start,db,did)
    if end>today:raise HTTPException(409,'Cannot finalize a period that has not ended yet')
    cursor,calendar_end=open_segment(db,did,start)
    if end<normal_end and (early_close or normal_start==calendar_bounds(today,db,did)[0]):
        if not early_close:raise HTTPException(422,'Explicit early close confirmation required')
        if start!=cursor or end<start or end>calendar_end or normal_start!=calendar_bounds(today,db,did)[0]:
            raise HTTPException(409,'Early close must begin with the first unsettled date in the current term')
        return True
    if early_close:raise HTTPException(422,'Use normal finalization at the calendar term end')
    if (start!=normal_start and end==normal_end or segment_info(db,did,start,end) and segment_info(db,did,start,end)[2]) and cursor!=start:
        raise HTTPException(409,'Choose the first unsettled date; do not skip milk days')
    return False

def prior_segment_litres(db,did,start,prior_periods):
    from .settlements import dec
    if not prior_periods:return {}
    result={}
    for bill in db.query(CustomerBill).filter(CustomerBill.dairy_id==did,
            CustomerBill.period_id.in_([p.id for p in prior_periods])).all():
        result[bill.customer_id]=result.get(bill.customer_id,0)+dec(bill.snapshot.get('litres'))
    return result

def defer_scheduled_credits(db,did,start,end):
    """Keep full-term approved distributions on its original closing date."""
    _,normal_end=calendar_bounds(start,db,did)
    if end>=normal_end:return
    # These full-term credits belong to the remainder, not the early payout.
    next_start=end+timedelta(days=1)
    for row in db.query(DairyRuleRelease).filter_by(dairy_id=did,term_start=start,term_end=normal_end,posted_bill_id=None):
        row.term_start=next_start
    for model,ss,ee in ((SettlementCreditDraft,'start_date','end_date'),
                        (AnnualMilkRebate,'payout_start','payout_end'),
                        (MilkBonusAward,'payout_start','payout_end')):
        q=db.query(model).filter(model.dairy_id==did,
            getattr(model,ss)==start,getattr(model,ee)==normal_end)
        if model is not SettlementCreditDraft:q=q.filter(model.status.in_(['DRAFT','APPROVED']))
        for row in q.all():setattr(row,ss,next_start)
