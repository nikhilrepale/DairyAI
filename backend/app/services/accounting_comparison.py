"""Advisory comparisons; no mutation of bills, payroll or eligibility."""
from datetime import date, timedelta
from ..models import BillingPeriod, CustomerBill, SalaryRun, SalaryLine
from .settlements import term_for
from .platform_remittance import india_today


def previous_bills(db, did, start, end, *, today=None):
    # Do not compare unfinished or split terms, or periods of different length.
    if (start,end) != term_for(start,db,did) or end > (today or india_today()):
        return None
    prior_start, prior_end = term_for(start-timedelta(days=1),db,did)
    if end-start != prior_end-prior_start:
        return None
    period = db.query(BillingPeriod.id).filter_by(dairy_id=did, start_date=prior_start,
        end_date=prior_end, status='FINALIZED').first()
    if not period:
        return None
    rows = {}
    for fid, snap, payable in db.query(CustomerBill.customer_id, CustomerBill.snapshot, CustomerBill.payable).filter_by(
            dairy_id=did, period_id=period.id, status='FINALIZED').yield_per(50):
        if snap.get('total_earnings') is None or snap.get('total_deductions') is None:
            continue
        rows[str(fid)] = {'net':str(payable), 'gross':str(snap['total_earnings']),
            'deductions':str(snap['total_deductions']), 'milk':str(snap['milk_amount']) if snap.get('milk_amount') is not None else None}
    return {'start':str(prior_start), 'end':str(prior_end), 'rows':rows}


def previous_payroll(db, did, year, month):
    last = date(year,month,1)-timedelta(days=1)
    run = db.query(SalaryRun.id).filter_by(dairy_id=did,year=last.year,month=last.month,status='FINALIZED').first()
    if not run:
        return None
    rows = {str(x.worker_id):{'net':str(x.net_salary),'gross':str(x.base_salary+x.allowance),
            'deductions':str(x.deduction)} for x in db.query(SalaryLine).filter_by(dairy_id=did,run_id=run.id)}
    return {'start':str(last.replace(day=1)), 'end':str(last), 'rows':rows}
