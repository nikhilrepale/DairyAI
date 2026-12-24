"""Exact, historical Anamat and Bakshis release. Never multiply old milk by today's rate.

Funded Anamat and old reserves are consumed by dated FIFO lots. Modern bonus
allocations use immutable milk snapshots and the existing unique allocation
tables. Only finalized accumulation is eligible; current-term collections
remain available when their bill is finalized.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
import re
from fastapi import HTTPException
from ..models import (AnamatEntry, LedgerEntry, CustomerBill, BillingPeriod, Customer,
    MilkBonusAllocation, MilkBonusV3Allocation, AnnualMilkRebate, MilkBonusAward, SettlementCreditDraft)
from .settlements import ZERO, dec, cash

KINDS=('ANAMAT','BAKSHIS','BAKSHIS_EX')
def snapshot_id(reference):
    m=re.match(r'bill-(\d+)-',reference or '')
    return int(m.group(1)) if m else None

def _window(snapshot):
    v=(snapshot or {}).get('distribution_source')
    return (date.fromisoformat(v['start']),date.fromisoformat(v['end'])) if v else None

def _consume(lots,amount,window=None):
    # Older releases without explicit dates use FIFO, including manual payouts.
    for lot in lots:
        if amount<=0:break
        if window and not window[0]<=lot['day']<=window[1]:continue
        take=min(lot['amount'],amount)
        if take:
            if lot['litres'] is not None:lot['litres']*=1-take/lot['amount']
            lot['amount']-=take;amount-=take
    return amount

def _anamat_lots(entry,snapshot):
    left=cash(entry.amount);lots=[]
    # Funded, rather than nominal, savings. Carry recovery or old manual
    # deposits lacking milk detail are credited as money, with litres unknown.
    for line in (snapshot or {}).get('anamat_rate_details',[]):
        due=cash(line.get('amount'))
        if due<=0 or left<=0:continue
        part=min(due,left)
        lots.append(dict(day=entry.entry_date,amount=part,litres=dec(line.get('litres'))*part/due))
        left-=part
    if left>0:lots.append(dict(day=entry.entry_date,amount=left,litres=None))
    return lots

def entitlement(db,did,target_start,source_start,source_end,fid=None):
    if source_end>=target_start or source_end<source_start:
        raise HTTPException(422,'Choose accumulated dates before the open bill')
    def scope(q,model):
        return q.filter(model.customer_id==fid) if fid is not None else q
    # Load previous frozen snapshots and later payouts as well, so an already
    # released balance cannot be paid again when selecting earlier dates.
    bills=scope(db.query(CustomerBill,BillingPeriod.end_date).join(BillingPeriod,
        BillingPeriod.id==CustomerBill.period_id).filter(CustomerBill.dairy_id==did,
        BillingPeriod.dairy_id==did,BillingPeriod.status=='FINALIZED'),CustomerBill).all()
    by_bill={b.id:b.snapshot for b,_ in bills}
    savings=defaultdict(list);old_bonus=defaultdict(list)
    debts=defaultdict(lambda:ZERO);bonus_debts=defaultdict(lambda:ZERO)
    for entry in scope(db.query(AnamatEntry).filter_by(dairy_id=did),AnamatEntry).order_by(AnamatEntry.entry_date,AnamatEntry.id):
        lots=savings[entry.customer_id];amount=cash(entry.amount)
        if amount>0:
            if entry.entry_date>=target_start:continue
            lots.extend(_anamat_lots(entry,by_bill.get(snapshot_id(entry.reference))))
            if debts[entry.customer_id]:debts[entry.customer_id]=_consume(lots,debts[entry.customer_id])
        elif amount<0:
            remainder=_consume(lots,-amount,_window(by_bill.get(snapshot_id(entry.reference))))
            if remainder:debts[entry.customer_id]+=_consume(lots,remainder)
    for entry in scope(db.query(LedgerEntry).filter(LedgerEntry.dairy_id==did,
            LedgerEntry.entry_type.in_(['bakshis_withheld','bakshis_release'])),LedgerEntry).order_by(LedgerEntry.entry_date,LedgerEntry.id):
        lots=old_bonus[entry.customer_id];amount=cash(entry.amount)
        if entry.entry_type=='bakshis_withheld' and amount<0 and entry.entry_date<target_start:
            snap=by_bill.get(snapshot_id(entry.reference)) or {}
            litres=sum((dec(l.get('litres')) for l in snap.get('milk_lines',[])
                if dec(l.get('bakshis_withheld'))>0 and not l.get('modern_deferred')),ZERO)
            lots.append(dict(day=entry.entry_date,amount=-amount,litres=litres or None))
            if bonus_debts[entry.customer_id]:bonus_debts[entry.customer_id]=_consume(lots,bonus_debts[entry.customer_id])
        elif entry.entry_type=='bakshis_release' and amount>0:
            rem=_consume(lots,amount,_window(by_bill.get(snapshot_id(entry.reference))))
            if rem:bonus_debts[entry.customer_id]+=_consume(lots,rem)
    used_v2={r[0] for r in db.query(MilkBonusAllocation.scan_row_id).filter_by(dairy_id=did)}
    used_v3={r[0] for r in db.query(MilkBonusV3Allocation.collection_id).filter_by(dairy_id=did)}
    years=set(db.query(AnnualMilkRebate.customer_id,AnnualMilkRebate.year).filter_by(dairy_id=did,status='APPROVED'))
    exact=defaultdict(list);seen=set()
    for b,day in bills:
        if not source_start<=day<=source_end:continue
        for line in (b.snapshot or {}).get('milk_lines',[]):
            if not line.get('modern_deferred') or dec(line.get('bakshis_withheld'))<=0:continue
            milkday=date.fromisoformat(line['date'])
            if (b.customer_id,milkday.year) in years:continue
            v3=line.get('v3_collection_id');v2=line.get('scan_row_id')
            if (v3 is None)==(v2 is None):continue
            key=('V3',v3) if v3 is not None else ('V2',v2)
            if key in seen or (v3 in used_v3 if v3 is not None else v2 in used_v2):continue
            seen.add(key)
            exact[b.customer_id].append(dict(source=key[0],id=key[1],day=milkday,
                amount=cash(line['bakshis_withheld']),litres=dec(line['litres'])))
    def selected(lots):return [l for l in lots if l['amount']>0 and source_start<=l['day']<=source_end]
    result={}
    for farmer_id in savings.keys()|old_bonus.keys()|exact.keys():
        a=selected(savings[farmer_id]);b=selected(old_bonus[farmer_id]);e=exact[farmer_id]
        av=cash(sum((l['amount'] for l in a),ZERO));bv=cash(sum((l['amount'] for l in b),ZERO));ev=cash(sum((l['amount'] for l in e),ZERO))
        if av+bv+ev<=0:continue
        result[farmer_id]=dict(anamat=av,legacy_bonus=bv,exact_bonus=ev,
            eligible_litres=None if any(l['litres'] is None for l in a) else sum((l['litres'] for l in a),ZERO).quantize(Decimal('0.001')),
            bonus_litres=None if any(l['litres'] is None for l in b) else (sum((l['litres'] for l in b+e),ZERO)).quantize(Decimal('0.001')),
            exact_lines=e)
    return result

def read_register(db,did,start,end,source_start,source_end):
    from .billing_segments import is_closing_window,open_segment
    from .platform_remittance import india_today
    from ..routes.bonus_messages import _assert_payout_unlocked
    if not is_closing_window(db,did,start,end) or (start,end)!=open_segment(db,did,india_today()):
        raise HTTPException(422,'Choose the current open closing bill')
    _assert_payout_unlocked(db,did,start,end)
    eligible=entitlement(db,did,start,source_start,source_end)
    saved=defaultdict(dict)
    for row in db.query(SettlementCreditDraft).filter_by(dairy_id=did,start_date=start,end_date=end):
        if row.kind in KINDS and row.value>0:saved[row.customer_id][row.kind]=row
    # Show any older staged rows so they can be deliberately cleared/replaced.
    rows=[]
    for f in db.query(Customer).filter_by(dairy_id=did).order_by(Customer.code):
        avail=eligible.get(f.id);old=saved.get(f.id,{})
        if not avail and not old:continue
        avail=avail or dict(anamat=ZERO,legacy_bonus=ZERO,exact_bonus=ZERO,eligible_litres=ZERO,bonus_litres=ZERO)
        rows.append({'id':f.id,'code':f.code,'name':f.name,
            **{k:str(avail[k]) if avail[k] is not None else None for k in ('anamat','legacy_bonus','exact_bonus','eligible_litres','bonus_litres')},
            'bakshis':str(avail['legacy_bonus']+avail['exact_bonus']),
            'selected':bool(old) and all(r.source_start==source_start and r.source_end==source_end for r in old.values()),
            'has_saved':bool(old)})
    old_window=next((r for v in saved.values() for r in v.values() if r.source_start is not None),None)
    return {'rows':rows,'start':str(start),'end':str(end),'source_start':str(source_start),'source_end':str(source_end),
        'saved_source_start':str(old_window.source_start) if old_window else None,'saved_source_end':str(old_window.source_end) if old_window else None}

def validate_selected(db,did,fid,start,rows):
    selected=[r for r in rows if r.kind in KINDS and r.source_start is not None and r.value>0]
    if not selected:return [],ZERO,None
    if len({(r.source_start,r.source_end) for r in selected})!=1:raise ValueError('Distribution dates changed; preview again')
    first,last=selected[0].source_start,selected[0].source_end
    current=entitlement(db,did,start,first,last,fid).get(fid,{})
    fields={'ANAMAT':'anamat','BAKSHIS':'legacy_bonus','BAKSHIS_EX':'exact_bonus'}
    for r in selected:
        if cash(r.value)!=cash(current.get(fields[r.kind])):raise ValueError('Accumulated balance changed; review distribution again')
    exact=next((cash(r.value) for r in selected if r.kind=='BAKSHIS_EX'),ZERO)
    if exact and any(r.kind=='REBATE' and r.value>0 for r in rows):raise ValueError('Review the existing rebate before distributing Bakshis')
    return current.get('exact_lines',[]) if exact else [],exact,{'start':str(first),'end':str(last)}

def post_exact(db,did,fid,start,end,credit_rows,bill_id,user_id):
    from datetime import datetime,timezone
    lines,amount,window=validate_selected(db,did,fid,start,credit_rows)
    if not amount:return
    # Existing per-entry unique allocation constraints prevent duplicate awards,
    # including any compatibility REBATE/annual award endpoint.
    litres=sum((l['litres'] for l in lines),ZERO)
    award=MilkBonusAward(dairy_id=did,customer_id=fid,kind='YEAR_END',description='Exact accumulated Bakshis',
        period_start=min(l['day'] for l in lines),period_end=max(l['day'] for l in lines),
        payout_start=start,payout_end=end,per_litre=ZERO,litres_snapshot=litres,amount_snapshot=amount,
        deferred_amount_snapshot=amount,status='APPROVED',created_by=user_id,approved_by=user_id,approved_at=datetime.now(timezone.utc))
    db.add(award);db.flush()
    for l in lines:
        if l['source']=='V3':db.add(MilkBonusV3Allocation(dairy_id=did,award_id=award.id,collection_id=l['id'],litres_snapshot=l['litres']))
        else:db.add(MilkBonusAllocation(dairy_id=did,award_id=award.id,scan_row_id=l['id'],litres_snapshot=l['litres']))
