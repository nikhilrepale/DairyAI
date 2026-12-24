"""Dairy-owned farmer adjustments and audited annual rebates."""
from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (AnnualMilkRebate, BillingPeriod, Customer, Dairy, FarmerMilkDifference,
                      ScanBatch, ScanRow, Advance, PlatformFarmerFee, PlatformDairyPricing)
from ..security import OwnerDep, TenantDep, EcosystemDep
from ..services.audit import record_audit
from ..services.settlements import SettlementService, cash, dec
from ..services.finance_v39 import selected_at

router = APIRouter(prefix='/api/v2/finance', tags=['farmer financial adjustments'])


def _customer(db, dairy_id, farmer_id):
    row = db.query(Customer).filter_by(id=farmer_id, dairy_id=dairy_id, active=True).first()
    if row is None: raise HTTPException(404, 'Farmer not found')
    return row


def _is_locked(db, dairy_id, day):
    return db.query(BillingPeriod.id).filter(BillingPeriod.dairy_id == dairy_id,
        BillingPeriod.status == 'FINALIZED', BillingPeriod.start_date <= day,
        BillingPeriod.end_date >= day).first() is not None


class DifferenceIn(BaseModel):
    effective_from: date
    per_litre: Decimal = Field(ge=-100, le=100, max_digits=10, decimal_places=4)
    note: str = Field(min_length=3, max_length=255)


class ProfileDifferenceIn(BaseModel):
    per_litre: Decimal = Field(ge=-100, le=100, max_digits=10, decimal_places=4)
    effective_from: date | None = None


def add_difference_rule(db, context, farmer_id, body: DifferenceIn):
    # Caller owns the transaction. The dairy lock also serializes date selection.
    if context.membership.role != 'OWNER':
        raise HTTPException(403, 'Only the owner can change milk rate difference')
    db.query(Dairy.id).filter_by(id=context.dairy.id).with_for_update().one()
    _customer(db, context.dairy.id, farmer_id)
    if _is_locked(db, context.dairy.id, body.effective_from) or body.effective_from < date.today():
        raise HTTPException(409, 'Use a current/future effective date; finalized or backdated adjustments are blocked')
    row = db.query(FarmerMilkDifference).filter_by(dairy_id=context.dairy.id,
        customer_id=farmer_id, effective_from=body.effective_from).first()
    if row:
        raise HTTPException(409, 'Rule already exists for this effective date. Use a new dated version.')
    row = FarmerMilkDifference(dairy_id=context.dairy.id, customer_id=farmer_id,
       effective_from=body.effective_from, per_litre=body.per_litre, note=body.note.strip(),
       created_by=context.user.id)
    db.add(row)
    db.flush()
    record_audit(db,context.dairy.id,context.user.id,'milk_difference_set','customer',farmer_id,
        {'effective_from':str(body.effective_from),'per_litre':str(body.per_litre),'note':body.note})
    return row


def save_profile_difference(db, context, farmer_id, body: ProfileDifferenceIn):
    if context.membership.role != 'OWNER':
        raise HTTPException(403, 'Only the owner can change milk rate difference')
    db.query(Dairy.id).filter_by(id=context.dairy.id).with_for_update().one()
    day = max(date.today(), datetime.now(ZoneInfo('Asia/Kolkata')).date())
    from ..services.kapat import at, start_for
    next_term=start_for(db,context.dairy.id)
    if at(db,context.dairy.id,next_term) is not None:
        row=db.query(FarmerMilkDifference).filter_by(dairy_id=context.dairy.id,customer_id=farmer_id,effective_from=next_term).first()
        if row:
            row.per_litre=body.per_litre
            record_audit(db,context.dairy.id,context.user.id,'milk_difference_set','customer',farmer_id,{'effective_from':str(next_term),'per_litre':str(body.per_litre)})
            return row
        return add_difference_rule(db,context,farmer_id,DifferenceIn(effective_from=next_term,per_litre=body.per_litre,note='Farmer profile rate adjustment'))
    effective = body.effective_from
    if effective is None:
        frozen = db.query(func.max(BillingPeriod.end_date)).filter_by(
            dairy_id=context.dairy.id, status='FINALIZED').scalar()
        effective = max(day, frozen + timedelta(days=1)) if frozen else day
        existing = {r[0] for r in db.query(FarmerMilkDifference.effective_from).filter(
            FarmerMilkDifference.dairy_id == context.dairy.id,
            FarmerMilkDifference.customer_id == farmer_id,
            FarmerMilkDifference.effective_from >= effective).all()}
        # Never silently override a previously scheduled rule. Continue the
        # dated sequence unless the owner explicitly selects another free date.
        if existing:
            effective = max(effective, max(existing) + timedelta(days=1))
    return add_difference_rule(db, context, farmer_id, DifferenceIn(
        effective_from=effective, per_litre=body.per_litre, note='Farmer profile rate adjustment'))


@router.put('/farmers/{farmer_id}/difference')
def set_difference(farmer_id: int, body: DifferenceIn,
                   context: OwnerDep, db: Session = Depends(get_db)):
    row = add_difference_rule(db, context, farmer_id, body)
    db.commit()
    return {'id':row.id,'per_litre':str(row.per_litre),'effective_from':str(row.effective_from)}


@router.get('/farmers/{farmer_id}/difference')
def list_differences(farmer_id: int, context: TenantDep, db: Session = Depends(get_db)):
    _customer(db,context.dairy.id,farmer_id)
    rows = db.query(FarmerMilkDifference).filter_by(dairy_id=context.dairy.id,customer_id=farmer_id).order_by(
        FarmerMilkDifference.effective_from.desc()).limit(30).all()
    return {'rules':[{'effective_from':str(r.effective_from),'per_litre':str(r.per_litre),
                      'note':r.note} for r in rows]}


class RebateIn(BaseModel):
    year: int = Field(ge=2020,le=2100)
    per_litre: Decimal = Field(ge=0,le=100,max_digits=10,decimal_places=4)
    payout_start: date
    payout_end: date

    @model_validator(mode='after')
    def valid(self):
        if (self.payout_end-self.payout_start).days > 10 or self.payout_end < self.payout_start:
            raise ValueError('Choose a valid 10-day term')
        if self.payout_start < date(self.year,12,21) or self.payout_end < date(self.year,12,31):
            raise ValueError('Annual rebate must be attached to the year-ending term')
        return self


@router.post('/farmers/{farmer_id}/annual-rebate',status_code=201)
def draft_rebate(farmer_id: int, body: RebateIn, context: OwnerDep, db: Session = Depends(get_db)):
    _customer(db,context.dairy.id,farmer_id)
    if _is_locked(db,context.dairy.id,body.payout_end):
        raise HTTPException(409,'Billing term has already been finalized')
    if db.query(AnnualMilkRebate).filter_by(dairy_id=context.dairy.id,customer_id=farmer_id,year=body.year).first():
        raise HTTPException(409,'Rebate already exists for this farmer/year; duplicate annual awards blocked')
    row=AnnualMilkRebate(dairy_id=context.dairy.id,customer_id=farmer_id,year=body.year,
         per_litre=body.per_litre,payout_start=body.payout_start,payout_end=body.payout_end,
         status='DRAFT',created_by=context.user.id)
    db.add(row);db.flush()
    record_audit(db,context.dairy.id,context.user.id,'annual_rebate_drafted','annual_rebate',row.id,
         {'rate':str(body.per_litre),'year':body.year,'period':[str(body.payout_start),str(body.payout_end)]})
    db.commit()
    return {'id':row.id,'status':'DRAFT'}


def _year_litres(db,dairy_id,farmer_id,year):
    rows = db.query(func.coalesce(func.sum(ScanRow.quantity),0)).join(
        ScanBatch,ScanBatch.id==ScanRow.batch_id).filter(
        ScanRow.dairy_id==dairy_id, ScanRow.customer_id==farmer_id,
        ScanRow.approved.is_(True),ScanBatch.kind.in_(['milk','MILK_REGISTER']),
        (ScanRow.bakshis_mode.is_(None) | (ScanRow.bakshis_mode=='DEFERRED')),
        ScanRow.collection_date.between(date(year,1,1),date(year,12,31))).scalar()
    return dec(rows)


@router.post('/annual-rebates/{rebate_id}/approve')
def approve_rebate(rebate_id: int,context:OwnerDep,db:Session=Depends(get_db)):
    db.query(Dairy.id).filter_by(id=context.dairy.id).with_for_update().one()
    row=db.query(AnnualMilkRebate).filter_by(id=rebate_id,dairy_id=context.dairy.id).with_for_update().first()
    if row is None: raise HTTPException(404,'Rebate not found')
    if row.status!='DRAFT': raise HTTPException(409,'This rebate was already approved')
    if date.today() < date(row.year,12,31):
        raise HTTPException(409,'The full calendar year must finish before freezing a rebate')
    if _is_locked(db,context.dairy.id,row.payout_end):
        raise HTTPException(409,'Rebate payout term has already been finalized')
    from ..models import V3MilkCollection
    if db.query(V3MilkCollection.id).filter(V3MilkCollection.dairy_id==context.dairy.id,
            V3MilkCollection.farmer_id==row.customer_id,
            V3MilkCollection.collection_date.between(date(row.year,1,1),date(row.year,12,31))).first():
        raise HTTPException(409,'V3 milk collections must be reconciled before calculating annual rebate')
    # Legacy yearly snapshot must never reclaim litres already allocated to V3.13 awards.
    from ..models import MilkBonusAllocation, ScanRow
    overlapping = db.query(MilkBonusAllocation.id).join(
        ScanRow,ScanRow.id==MilkBonusAllocation.scan_row_id).filter(
        MilkBonusAllocation.dairy_id==context.dairy.id,
        ScanRow.customer_id==row.customer_id,
        ScanRow.collection_date.between(date(row.year,1,1),date(row.year,12,31))).first()
    if overlapping:
        raise HTTPException(409,'Some milk litres already received a special/year-end bonus; legacy full-year rebate cannot reuse them')
    row.litres_snapshot=_year_litres(db,context.dairy.id,row.customer_id,row.year)
    row.amount_snapshot=cash(dec(row.litres_snapshot)*dec(row.per_litre))
    row.status='APPROVED';row.approved_at=datetime.now(timezone.utc);row.approved_by=context.user.id
    record_audit(db,context.dairy.id,context.user.id,'annual_rebate_approved','annual_rebate',row.id,
        {'litres':str(row.litres_snapshot),'amount':str(row.amount_snapshot)})
    db.commit()
    return {'id':row.id,'litres':str(row.litres_snapshot),'amount':str(row.amount_snapshot),'status':row.status}


@router.get('/farmers/{farmer_id}/annual-rebates')
def list_rebates(farmer_id:int,context:TenantDep,db:Session=Depends(get_db)):
    _customer(db,context.dairy.id,farmer_id)
    rows=db.query(AnnualMilkRebate).filter_by(dairy_id=context.dairy.id,customer_id=farmer_id).order_by(
        AnnualMilkRebate.year.desc()).limit(20).all()
    return {'rebates':[{'id':r.id,'year':r.year,'per_litre':str(r.per_litre),
        'payout_start':str(r.payout_start),'payout_end':str(r.payout_end),'status':r.status,
        'litres':str(r.litres_snapshot) if r.litres_snapshot is not None else None,
        'amount':str(r.amount_snapshot) if r.amount_snapshot is not None else None} for r in rows]}

@router.get('/farmer-self/term')
def farmer_term_statement(context: EcosystemDep,start:date,end:date,
                          db:Session=Depends(get_db)):
    """Private V2 financial statement, NOT a reconciliation of separate V3 records."""
    if context.membership.role!='FARMER':raise HTTPException(403,'Farmer role required')
    if end < start or (end-start).days>34:raise HTTPException(422,'Date range must be 35 days or fewer')
    from .ecosystem import farmer_scope, _bill_snapshot_with_words
    from ..models import CustomerBill,V3MilkCollection
    farmer_id=farmer_scope(context,db)
    advances=db.query(Advance).filter(Advance.dairy_id==context.dairy.id,
        Advance.customer_id==farmer_id,Advance.outstanding>0).all()
    interest_rates=[{'advance_id':a.id,'outstanding':str(a.outstanding),
        'term_interest_rate':str(a.term_interest_rate) if a.term_interest_rate is not None else None,
        'rate_type':'PER_TERM' if a.term_interest_rate is not None else 'ANNUAL_DAIRY_POLICY'}
        for a in advances]
    period=db.query(BillingPeriod).filter_by(dairy_id=context.dairy.id,start_date=start,
         end_date=end,status='FINALIZED').first()
    if period:
        bill=db.query(CustomerBill).filter_by(dairy_id=context.dairy.id,period_id=period.id,
            customer_id=farmer_id).first()
        return {'available':True,'status':'FINALIZED','bill':_bill_snapshot_with_words(bill.snapshot) if bill else None,
                'advance_rates':interest_rates}
    if db.query(BillingPeriod.id).filter(BillingPeriod.dairy_id==context.dairy.id,
        BillingPeriod.status=='FINALIZED',BillingPeriod.start_date<=end,BillingPeriod.end_date>=start).first():
        return {'available':False,'status':'SPLIT_TERM','note':'View the separately finalized settlement bills.'}
    if db.query(V3MilkCollection.id).filter(V3MilkCollection.dairy_id==context.dairy.id,
        V3MilkCollection.farmer_id==farmer_id,
        V3MilkCollection.collection_date.between(start,end)).first():
        return {'available':False,'status':'UNRECONCILED_V3',
            'note':'Only V3 milk earnings are available. Final term deductions await ledger reconciliation.',
            'advance_rates':interest_rates}
    data=SettlementService(db,context.dairy.id).customer_preview(
        _customer(db,context.dairy.id,farmer_id),start,end)
    return {'available':True,'status':'DRAFT','bill':_bill_snapshot_with_words(data),'advance_rates':interest_rates,
        'note':'Estimate only; not a finalized bank payable'}


@router.get('/platform-fees/pending')
def proposed_platform_fees(context: OwnerDep,db:Session=Depends(get_db)):
    did=context.dairy.id
    proposals=db.query(PlatformDairyPricing).filter_by(dairy_id=did,accepted_at=None).all()
    overrides=db.query(PlatformFarmerFee,Customer.code,Customer.name).join(
        Customer,Customer.id==PlatformFarmerFee.customer_id).filter(
        PlatformFarmerFee.dairy_id==did,PlatformFarmerFee.accepted_at.is_(None)).all()
    return {'dairy_pricing':[{'id':p.id,'effective_from':str(p.effective_from),
        'farmer_term_fee':str(p.farmer_term_fee),'owner_term_fee':str(p.owner_term_fee),'collection_cycle':p.collection_cycle} for p in proposals],
      'farmer_overrides':[{'id':r.id,'code':code,'name':name,'fee':str(r.fee),
        'effective_from':str(r.effective_from)} for r,code,name in overrides]}


class FeeAcceptanceIn(BaseModel):
    pricing_ids:list[int]=Field(default_factory=list,max_length=100)
    farmer_override_ids:list[int]=Field(default_factory=list,max_length=1000)
    acknowledge:str=Field(pattern='^I_ACCEPT_PLATFORM_FEES$')
    farmer_authorization_confirmed:bool=False


@router.post('/platform-fees/accept')
def accept_platform_fees(body:FeeAcceptanceIn,context:OwnerDep,db:Session=Depends(get_db)):
    """Owner must explicitly accept any proposed fees; platform cannot levy unapproved charges."""
    if len(body.pricing_ids)!=len(set(body.pricing_ids)) or len(body.farmer_override_ids)!=len(set(body.farmer_override_ids)):
        raise HTTPException(422,'Duplicate fee rule IDs')
    did=context.dairy.id
    from ..models import Dairy
    db.query(Dairy).filter_by(id=did).with_for_update().first()
    p=db.query(PlatformDairyPricing).filter(PlatformDairyPricing.dairy_id==did,
        PlatformDairyPricing.id.in_(body.pricing_ids),PlatformDairyPricing.accepted_at.is_(None)).all() if body.pricing_ids else []
    f=db.query(PlatformFarmerFee).filter(PlatformFarmerFee.dairy_id==did,
        PlatformFarmerFee.id.in_(body.farmer_override_ids),PlatformFarmerFee.accepted_at.is_(None)).all() if body.farmer_override_ids else []
    if len(p)!=len(body.pricing_ids) or len(f)!=len(body.farmer_override_ids):
        raise HTTPException(409,'Some proposed fees are missing or were already accepted')
    if (any(x.farmer_term_fee>0 for x in p) or any(x.fee>0 for x in f)) and not body.farmer_authorization_confirmed:
        raise HTTPException(422,'Confirm documented farmer deduction authorization')
    now=datetime.now(timezone.utc)
    for rule in [*p,*f]:
        if db.query(BillingPeriod.id).filter(BillingPeriod.dairy_id==did,BillingPeriod.status=='FINALIZED',BillingPeriod.end_date>=rule.effective_from).first():
            raise HTTPException(409,'Cannot approve charges retroactively for finalized periods')
        rule.accepted_at=now;rule.accepted_by=context.user.id
    record_audit(db,did,context.user.id,'platform_fees_accepted','dairy',did,
        {'pricing_ids':body.pricing_ids,'override_ids':body.farmer_override_ids,'farmer_authorization_confirmed':body.farmer_authorization_confirmed})
    db.commit()
    return {'accepted_pricing':len(p),'accepted_overrides':len(f)}


@router.get('/platform-fees/remittances')
def owner_remittances(context:OwnerDep,db:Session=Depends(get_db)):
    from ..services.platform_remittance import history
    return {'remittances':history(db,context.dairy.id)}
