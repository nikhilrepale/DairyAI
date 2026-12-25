"""Read-only, farmer-scoped annual and advance views. No new ledger or cache table."""
from datetime import date
from decimal import Decimal
from sqlalchemy import func, or_, and_
from ..models import (Advance, AdvanceRepayment, AdvanceCashRepayment, AnamatEntry, BillingPeriod, CustomerBill,
                      ScanRow, ScanBatch, V3MilkCollection, V3MilkValuation)
from .bill_presentation import dec
from .platform_remittance import india_today

ZERO = Decimal('0')


def annual_summary(db, did, fid, year, *, today=None):
    today = today or india_today()
    start, end = date(year, 1, 1), min(date(year, 12, 31), today)
    litres = earnings = eligible = ZERO
    milk_complete = eligible_complete = True
    # Finalized snapshots are immutable. Exclude their periods from live rows
    # even for older bills whose collection linkage was not populated.
    bills = db.query(CustomerBill.snapshot, BillingPeriod.start_date, BillingPeriod.end_date).join(
        BillingPeriod, and_(BillingPeriod.id == CustomerBill.period_id, BillingPeriod.dairy_id == did)
    ).filter(CustomerBill.dairy_id == did, CustomerBill.customer_id == fid,
             BillingPeriod.status == 'FINALIZED', BillingPeriod.start_date <= end,
             BillingPeriod.end_date >= start).all()
    for snap, first, last in bills:
        if first >= start and last <= end and snap.get('litres') is not None and snap.get('milk_amount') is not None:
            litres += dec(snap['litres'])
            withheld = snap.get('bakshis_withheld')
            if withheld is None:
                withheld = sum((dec(line.get('bakshis_withheld')) for line in snap.get('milk_lines', [])), ZERO)
            earnings += dec(snap['milk_amount']) - dec(withheld)
        elif snap.get('milk_lines'):
            for line in snap['milk_lines']:
                if start.isoformat() <= str(line.get('date')) <= end.isoformat():
                    litres += dec(line.get('litres'))
                    earnings += dec(line.get('amount')) - dec(line.get('bakshis_withheld'))
        else:
            milk_complete = False
        details = snap.get('anamat_rate_details')
        if not details and (dec(snap.get('anamat_amount')) or dec(snap.get('anamat_due_current')) or dec(snap.get('anamat_rate'))):
            eligible_complete = False
        for detail in details or []:
            if start.isoformat() <= str(detail.get('date')) <= end.isoformat() and dec(detail.get('rate')) > 0:
                eligible += dec(detail.get('litres'))

    def open_day(column):
        return ~db.query(BillingPeriod.id).filter(BillingPeriod.dairy_id == did,
            BillingPeriod.status == 'FINALIZED', BillingPeriod.start_date <= column,
            BillingPeriod.end_date >= column).exists()

    # Only approved legacy milk and farmer-visible, priced V3 milk. A legacy
    # row matching a V3 slot wins, as in settlement reconciliation.
    legacy = db.query(ScanRow).join(ScanBatch, and_(ScanBatch.id == ScanRow.batch_id,
        ScanBatch.dairy_id == did)).filter(ScanRow.dairy_id == did, ScanRow.customer_id == fid,
        ScanRow.approved.is_(True), ScanRow.settled_bill_id.is_(None),
        ScanBatch.kind.in_(['milk', 'MILK_REGISTER']), ScanRow.collection_date.between(start, end))
    l, m = legacy.filter(open_day(ScanRow.collection_date)).with_entities(
        func.coalesce(func.sum(ScanRow.quantity), 0),
        func.coalesce(func.sum(func.coalesce(ScanRow.calculated_amount, ScanRow.amount, 0) -
                               func.coalesce(ScanRow.bakshis_withheld, 0)), 0)).one()
    litres += dec(l)
    earnings += dec(m)
    duplicate = legacy.filter(ScanRow.collection_date == V3MilkCollection.collection_date,
        or_(ScanRow.session.is_(None), ScanRow.milk_type.is_(None),
            and_(ScanRow.session == V3MilkCollection.shift, ScanRow.milk_type == V3MilkCollection.milk_type))).exists()
    l, m = db.query(func.coalesce(func.sum(V3MilkCollection.quantity_litres), 0),
        func.coalesce(func.sum(V3MilkValuation.amount - func.coalesce(V3MilkValuation.bakshis_withheld, 0)), 0)
    ).join(V3MilkValuation, and_(V3MilkValuation.collection_id == V3MilkCollection.id,
        V3MilkValuation.dairy_id == did)).filter(V3MilkCollection.dairy_id == did,
        V3MilkCollection.farmer_id == fid, V3MilkCollection.state == 'PRICED',
        V3MilkCollection.delivery_state == 'SENT', V3MilkCollection.settled_bill_id.is_(None),
        V3MilkCollection.collection_date.between(start, end), open_day(V3MilkCollection.collection_date),
        ~duplicate).one()
    litres += dec(l)
    earnings += dec(m)
    deposits = db.query(func.coalesce(func.sum(AnamatEntry.amount), 0)).filter(
        AnamatEntry.dairy_id == did, AnamatEntry.customer_id == fid,
        AnamatEntry.entry_type == 'withheld', AnamatEntry.entry_date.between(start, end)).scalar()
    return {'year':year, 'through':str(end), 'litres':str(litres) if milk_complete else None,
            'milk_earnings':str(earnings.quantize(Decimal('0.01'))) if milk_complete else None,
            'anamat_eligible_litres':str(eligible) if eligible_complete else None,
            'anamat_deposited':str(deposits), 'anamat_scope':'FINALIZED',
            'complete':milk_complete and eligible_complete}


def advance_summary(db, did, fid):
    principal, outstanding = db.query(func.coalesce(func.sum(Advance.principal),0),
        func.coalesce(func.sum(Advance.outstanding),0)).filter(Advance.dairy_id==did, Advance.customer_id==fid).one()
    return {'principal':str(principal), 'outstanding':str(outstanding),
            'repaid':str(dec(principal)-dec(outstanding))}


def advance_history(db, did, fid):
    advances = db.query(Advance).filter_by(dairy_id=did, customer_id=fid).order_by(
        Advance.advance_date.desc(), Advance.id.desc()).all()
    payments = {}
    transactions = [{'id':a.id,'kind':'issue','date':str(a.advance_date),'amount':str(a.principal)} for a in advances]
    for p, start, end in db.query(AdvanceRepayment, BillingPeriod.start_date, BillingPeriod.end_date).join(
        Advance, and_(Advance.id == AdvanceRepayment.advance_id, Advance.dairy_id == did)
    ).join(CustomerBill, and_(CustomerBill.id == AdvanceRepayment.bill_id, CustomerBill.dairy_id == did,
        CustomerBill.customer_id == fid)).join(BillingPeriod, and_(BillingPeriod.id == CustomerBill.period_id,
        BillingPeriod.dairy_id == did)).filter(AdvanceRepayment.dairy_id == did, Advance.customer_id == fid,
        BillingPeriod.status == 'FINALIZED').order_by(BillingPeriod.end_date.desc()).all():
        payments.setdefault(p.advance_id, []).append({'start':str(start), 'end':str(end),
            'principal':str(p.amount), 'interest':str(p.interest), 'kind':'bill'})
        if p.amount > 0: transactions.append({'id':p.id,'kind':'bill','date':str(end),'amount':str(p.amount)})
    for p in db.query(AdvanceCashRepayment).filter_by(dairy_id=did, customer_id=fid).order_by(AdvanceCashRepayment.paid_on.desc()).all():
        transactions.append({'id':p.id,'kind':'repay','date':str(p.paid_on),'amount':str(p.amount)})
        for a in p.allocations:
            payments.setdefault(a['advance_id'], []).append({'start':str(p.paid_on),'end':str(p.paid_on),'principal':a['amount'],'interest':'0','kind':'direct'})
    running = ZERO
    for tr in sorted(transactions,key=lambda t:(t['date'],t['kind']!='issue',t['id'])):
        running += dec(tr['amount']) if tr['kind']=='issue' else -dec(tr['amount'])
        tr['balance'] = str(running)
    principal = sum((a.principal for a in advances), ZERO)
    balance = sum((a.outstanding for a in advances), ZERO)
    return {'principal':str(principal), 'outstanding':str(balance), 'repaid':str(principal-balance),
            'transactions':sorted(transactions,key=lambda t:(t['date'],t['kind']!='issue',t['id']),reverse=True),
            'advances':[{'id':a.id,'date':str(a.advance_date),'principal':str(a.principal),
                'outstanding':str(a.outstanding),'repaid':str(a.principal-a.outstanding),
                'installment':str(a.installment), 'repayments':payments.get(a.id,[])} for a in advances]}
