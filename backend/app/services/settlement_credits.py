"""Draft credits are posted only in the settlement transaction."""
from datetime import date, datetime, timezone
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import func
from ..models import (SettlementCreditDraft, AnamatEntry, MilkBonusAward,
    MilkBonusAllocation, MilkBonusV3Allocation, V3MilkValuation)
from .settlements import cash, dec, ZERO


def eligible(db, did, fid, end):
    from ..routes.bonus_messages import _eligibility
    return _eligibility(db,did,fid,date(1900,1,1),end)


def deferred_liability(db,did,legacy,v3):
    """Only modern withheld milk belongs to the rate-based Diwali distribution."""
    amount=sum((dec(r.bakshis_withheld) for r in legacy), ZERO)
    ids=[r.id for r in v3]
    for offset in range(0,len(ids),400):
        amount+=dec(db.query(func.sum(V3MilkValuation.bakshis_withheld)).filter(
            V3MilkValuation.dairy_id==did,
            V3MilkValuation.collection_id.in_(ids[offset:offset+400]),
            V3MilkValuation.bakshis_rate_adjustment.isnot(None)).scalar())
    return cash(amount)


def balance(db,did,fid,end):
    return cash(db.query(func.coalesce(func.sum(AnamatEntry.amount),0)).filter(
        AnamatEntry.dairy_id==did,AnamatEntry.customer_id==fid,AnamatEntry.entry_date<=end).scalar())


def drafts(db,did,start,end):
    return db.query(SettlementCreditDraft).filter_by(dairy_id=did,start_date=start,end_date=end).all()


class RebateBalanceChanged(ValueError):
    pass


def credit_values(db,did,fid,start,end, *, rows=None):
    if rows is None: rows=db.query(SettlementCreditDraft).filter_by(dairy_id=did,customer_id=fid,start_date=start,end_date=end).all()
    values={r.kind:dec(r.value) for r in rows}
    distribution=cash(values.get('ANAMAT',ZERO))
    # SettlementService validates the final distribution against actual projected
    # funded savings (not the nominal anamat deduction).
    rate=values.get('REBATE',ZERO)
    rebate=ZERO
    if rate:
        litres=eligible(db,did,fid,end)[3]
        snapshot=next((r.eligible_litres_snapshot for r in rows if r.kind=='REBATE'),None)
        if snapshot is not None and dec(snapshot)!=litres:
            raise RebateBalanceChanged('Eligible milk changed; reopen the annual bonus register and save again')
        rebate=cash(litres*rate)
    return distribution,rebate


def post_credits(db,did,start,end,item,bill_id,user_id):
    fid=item['customer_id']
    distribution=dec(item.get('anamat_distribution',0))
    if distribution:
        db.add(AnamatEntry(dairy_id=did,customer_id=fid,entry_date=end,amount=-distribution,
            entry_type='payout',reference=f'bill-{bill_id}-anamat-distribution',created_by=user_id))
    rate_row=db.query(SettlementCreditDraft).filter_by(dairy_id=did,customer_id=fid,start_date=start,end_date=end,kind='REBATE').first()
    if rate_row and dec(item.get('scheduled_rebate',0))>ZERO:
        legacy,v3,_,litres=eligible(db,did,fid,end)
        amount=cash(litres*dec(rate_row.value))
        if (rate_row.eligible_litres_snapshot is not None and dec(rate_row.eligible_litres_snapshot)!=litres) or amount!=dec(item['scheduled_rebate']):
            raise HTTPException(409,'Eligible milk changed; review rebate')
        award=MilkBonusAward(dairy_id=did,customer_id=fid,kind='YEAR_END',description='Settlement rebate',
            period_start=min(r.collection_date for r in legacy+v3),period_end=end,payout_start=start,payout_end=end,
            per_litre=rate_row.value,litres_snapshot=litres,amount_snapshot=amount,
            deferred_amount_snapshot=deferred_liability(db,did,legacy,v3),status='APPROVED',
            created_by=rate_row.created_by,approved_by=user_id,approved_at=datetime.now(timezone.utc))
        db.add(award);db.flush()
        for r in legacy:
            if dec(r.quantity)>0: db.add(MilkBonusAllocation(dairy_id=did,award_id=award.id,scan_row_id=r.id,litres_snapshot=r.quantity))
        for r in v3:
            if dec(r.quantity_litres)>0: db.add(MilkBonusV3Allocation(dairy_id=did,award_id=award.id,collection_id=r.id,litres_snapshot=r.quantity_litres))
    if dec(item.get('bakshis_exact'))>ZERO:
        from .combined_distribution import post_exact
        rows=db.query(SettlementCreditDraft).filter_by(dairy_id=did,customer_id=fid,start_date=start,end_date=end,kind='BAKSHIS_EX').all()
        post_exact(db,did,fid,start,end,rows,bill_id,user_id)
    db.query(SettlementCreditDraft).filter_by(dairy_id=did,customer_id=fid,start_date=start,end_date=end).delete()
