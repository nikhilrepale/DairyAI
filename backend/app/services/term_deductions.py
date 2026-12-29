"""Term-scoped recovery instructions, backed by the existing auditable journal.

No finance postings occur until the normal settlement finalization. A limit is
a cap on recovery, not a waiver or new loan. Explicit zero differs from null.
The segment start scopes instructions; an early close uses the same caps,
and the next unsettled segment starts with its ordinary recovery policy.
"""
from decimal import Decimal
from fastapi import HTTPException
from ..models import AuditLog, BillingPeriod, Customer, Dairy
from .audit import record_audit
from .recovery import cash, previous_lots, ZERO

ACTION = 'term_recovery_limits_v522'


def read_limits(db, did, start):
    limits, revision = {}, 0
    for event in db.query(AuditLog).filter_by(dairy_id=did, action=ACTION,
        entity_type='term_recovery_limits', entity_id=str(start)).order_by(AuditLog.id):
        for fid, change in event.details['changes'].items():
            if all(value is None for value in change.values()):
                limits.pop(int(fid), None)
            else:
                limits[int(fid)] = change
        revision = event.id
    return limits, revision


def default_advance_due(planned, prior):
    old = {}
    for lot in previous_lots(prior):
        if lot['category'] == 'advance_principal':
            key = lot['advance_id']
            old[key] = old.get(key, ZERO) + cash(lot['amount'])
    return sum(old.values(), ZERO) + sum((min(cash(row['installment']),
        max(ZERO, cash(row['opening_principal']) - old.get(row['advance_id'], ZERO)))
        for row in planned), ZERO)


def boost_installments(planned, prior, target):
    """Make larger one-term requests collectible without duplicating overdue principal."""
    old = {}
    for lot in previous_lots(prior):
        if lot['category'] == 'advance_principal':
            key = lot['advance_id']
            old[key] = old.get(key, ZERO) + cash(lot['amount'])
    available = []
    for row in planned:
        overdue = old.get(row['advance_id'], ZERO)
        headroom = max(ZERO, cash(row['opening_principal']) - overdue)
        due = min(cash(row['installment']), headroom)
        available.append((row, due, headroom))
    extra = max(ZERO, cash(target) - sum(old.values(), ZERO) - sum((x[1] for x in available), ZERO))
    for row, due, headroom in available:
        added = min(extra, headroom - due)
        row['installment'] = str(due + added)
        extra -= added


def scope(db, did, start, end):
    from .billing_segments import open_segment
    from .platform_remittance import india_today
    from .advance_register import check_close
    if end < start or start > india_today() or (start,end) != open_segment(db,did,start):
        raise HTTPException(409, 'Choose an open, unsettled billing term')
    if db.query(BillingPeriod.id).filter_by(dairy_id=did,status='FINALIZED').filter(
        BillingPeriod.start_date <= end, BillingPeriod.end_date >= start).first():
        raise HTTPException(409, 'This term is finalized; deductions are read-only')
    check_close(db,did,end)


def project(bill, customer):
    recovery = bill['recovery']['categories']
    feed = recovery['feed']
    adv = recovery['advance_principal']
    limit = bill['term_deduction_limits']
    return dict(has_activity=bill['has_activity'],customer_id=customer.id, code=customer.code, name=customer.name,
        center_name=bill['center_name'], feed_due=str(cash(feed['old_due'])+cash(feed['new_due'])),
        projection={'available':str(cash(bill['total_earnings'])-cash(bill['bakshis_withheld'])),
            'priority':bill['recovery']['priority'],
            'dues':{k:str(cash(v['old_due'])+cash(v['new_due'])) for k,v in recovery.items()},
            'advance_default':bill['term_default_advance_due'],
            'advance_boost':bill['term_advance_override_allowed']},
        feed_old=feed['old_due'],feed_new=feed['new_due'],
        feed_recovered=feed['recovered'],feed_remaining=feed['outstanding'],
        advance_open=bill['advance_outstanding_before'],advance_recovered=adv['recovered'],
        advance_remaining=bill['advance_outstanding_after'],
        advance_max=bill['advance_outstanding_before'] if bill['term_advance_override_allowed']
            else str(cash(adv['old_due'])+cash(adv['new_due'])),
        feed_limit=limit.get('feed'),advance_limit=limit.get('advance'),
        anamat=bill['anamat_amount'],interest=bill['advance_interest'],
        payable=bill['payable'],gross=bill['total_earnings'],
        # term_preview computes its normal totals even for projected rows.
        **{k:bill[k] for k in ('litres','milk_amount','feed_amount','advance_principal','advance_interest',
          'anamat_amount','difference_amount','annual_rebate','year_end_bonus','special_bonus','platform_fee_due',
          'platform_fee_collected','bakshis_withheld','bakshis_release','management_deduction','ghasara_amount',
          'ghasara_litres','platform_fee_uncollected')})


def preview(db,did,start,end,changes=None,revision=None,save=False,uid=None):
    from .settlements import SettlementService
    if save:
        # Serialize with settlement finalization, including SQLite tests.
        from .feed_inventory import lock_feed_writes
        lock_feed_writes(db,did)
    scope(db,did,start,end)
    current, version = read_limits(db,did,start)
    changes = changes or {}
    updates = {fid: val for fid,val in changes.items() if
               val != current.get(fid, {'feed':None,'advance':None})}
    if revision is not None and revision != version and updates:
        raise HTTPException(409,'Deduction changes were saved elsewhere; reload the term')
    if updates:
        ids = set(r[0] for r in db.query(Customer.id).filter(Customer.dairy_id==did, Customer.id.in_(updates)).all())
        if ids != set(updates):
            raise HTTPException(404,'Farmer not found in this dairy')
    svc=SettlementService(db,did)
    svc._worksheet_projection=True
    svc._deduction_limits[start]=current
    svc._deduction_proposals=updates
    out=svc.term_preview(start,end,isolate_issues=True,project=project)
    items=out['bills']
    by_id={r['customer_id']:r for r in items}
    for fid, val in updates.items():
        row=by_id.get(fid)
        if not row:
            raise HTTPException(409,'Farmer needs settlement review before changing deductions')
        if val.get('feed') is not None and cash(val['feed']) > cash(row['feed_old'])+cash(row['feed_new']):
            raise HTTPException(422, f"{row['name']}: feed deduction exceeds outstanding balance")
        if val.get('advance') is not None and cash(val['advance']) > cash(row['advance_max']):
            raise HTTPException(422, f"{row['name']}: installment exceeds eligible principal")
    if save and updates:
        event=record_audit(db,did,uid,ACTION,'term_recovery_limits',start,
            {'end':str(end),'changes':{str(fid):v for fid,v in updates.items()},
             'previous':{str(fid):current.get(fid) for fid in updates}})
        db.flush()
        version=event.id
        db.commit()
    keys=('litres','gross','feed_due','feed_old','feed_new','feed_recovered','feed_remaining','advance_open',
          'advance_recovered','advance_remaining','anamat','interest','payable')
    return {'start':str(start),'end':str(end),'revision':version,'rows':items,
            'totals':{k:str(sum((Decimal(str(r[k])) if k=='litres' else cash(r[k]) for r in items),ZERO)) for k in keys},
            'issues':out['settlement_issues'],'partial':out['totals_partial']}
