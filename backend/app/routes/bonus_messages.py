"""Simple owner bonus and farmer-message workflows.

BONUS: snapshots only approved V2 milk rows; each row can receive at most one
rebate/bakshis. Unreconciled V3 data is explicitly rejected, never guessed.
BROADCAST: available *in app* after farmer opens it; WhatsApp click-to-chat is
still a manual Send and is not an automated bulk WhatsApp transmission.
"""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_, and_, func, exists, extract, cast, String, Numeric
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from ..database import get_db
from ..models import (Customer, ScanBatch, ScanRow, AnnualMilkRebate, V3MilkCollection,
                      MilkBonusAward, MilkBonusAllocation, MilkBonusV3Allocation, V3MilkValuation,
                      DairyBroadcast, DairyBroadcastRecipient, DairyCenter, CenterFarmer,
                      V3Notification, V3OutboxEvent)
from ..security import OwnerDep, OwnerManagerDep, EcosystemDep
from ..services.audit import record_audit
from ..services.settlements import cash, dec, term_for

router = APIRouter(prefix='/api/v2/bonus', tags=['milk bonus and special settlement'])
message_router = APIRouter(prefix='/api/v3/messages', tags=['dairy announcements'])


class BonusIn(BaseModel):
    farmer_id: int = Field(gt=0)
    kind: Literal['YEAR_END','SPECIAL']
    description: str = Field(min_length=2,max_length=160)
    period_start: date
    period_end: date
    payout_start: date
    payout_end: date
    per_litre: Decimal = Field(gt=0,le=100,max_digits=10,decimal_places=4)

    @model_validator(mode='after')
    def validate_range(self):
        if self.period_end < self.period_start or (self.period_end-self.period_start).days>365:
            raise ValueError('Bonus milk period must be 1-366 days')
        if self.kind=='YEAR_END' and (self.period_start != date(self.period_start.year,1,1) or
                                     self.period_end != date(self.period_start.year,12,31)):
            raise ValueError('Year-end bonus covers Jan 1 through Dec 31 of one year')
        if not any((self.payout_start,self.payout_end)==term_for(self.payout_start,cycle=c) for c in ('TEN_DAY','HALF_MONTH','MONTHLY')):
            raise ValueError('Payout must be a complete settlement term')
        if self.payout_start <= self.period_end:
            raise ValueError('Payout term must begin after the rewarded milk period')
        return self


def _candidate_rows(db, dairy_id, farmer_id, start, end):
    return db.query(ScanRow).join(ScanBatch,ScanBatch.id==ScanRow.batch_id).filter(
        ScanRow.dairy_id==dairy_id, ScanBatch.dairy_id==dairy_id,
        ScanRow.customer_id==farmer_id, ScanRow.approved.is_(True),
        ScanBatch.kind.in_(['milk','MILK_REGISTER']),
        ScanRow.collection_date.between(start,end)).order_by(ScanRow.id).all()


def _eligible_groups(db, did, start, end, fid=None):
    """Load eligible rows in batches; all award and legacy year exclusions are tenant scoped."""
    from collections import defaultdict
    l = ScanRow
    c = V3MilkCollection
    v = V3MilkValuation
    legacy_q = db.query(l).join(ScanBatch, ScanBatch.id == l.batch_id).filter(
        l.dairy_id == did, ScanBatch.dairy_id == did, l.approved.is_(True),
        ScanBatch.kind.in_(['milk', 'MILK_REGISTER']), l.collection_date.between(start, end))
    v3_q = db.query(c, v.bakshis_mode, v.bakshis_rate_adjustment).join(v, v.collection_id == c.id).filter(
        c.dairy_id == did, v.dairy_id == did, c.collection_date.between(start, end), c.delivery_state == 'SENT')
    old_q = db.query(AnnualMilkRebate.customer_id, AnnualMilkRebate.year).filter_by(dairy_id=did, status='APPROVED')
    used_l = db.query(MilkBonusAllocation.scan_row_id).join(l, l.id == MilkBonusAllocation.scan_row_id).filter(
        MilkBonusAllocation.dairy_id == did, l.dairy_id == did, l.collection_date.between(start, end))
    used_v = db.query(MilkBonusV3Allocation.collection_id).join(c, c.id == MilkBonusV3Allocation.collection_id).filter(
        MilkBonusV3Allocation.dairy_id == did, c.dairy_id == did, c.collection_date.between(start, end))
    if fid is not None:
        legacy_q = legacy_q.filter(l.customer_id == fid)
        v3_q = v3_q.filter(c.farmer_id == fid)
        old_q = old_q.filter(AnnualMilkRebate.customer_id == fid)
        used_l = used_l.filter(l.customer_id == fid)
        used_v = used_v.filter(c.farmer_id == fid)
    years = set(old_q.all())
    used_legacy = {r[0] for r in used_l.all()}
    used_v3 = {r[0] for r in used_v.all()}
    groups = defaultdict(lambda: ([], [], []))
    legacy = legacy_q.all()
    keys = {(r.customer_id, r.collection_date, r.session, r.milk_type) for r in legacy}
    for row in legacy:
        group = groups[row.customer_id]
        if row.bakshis_mode in (None,'DEFERRED') and row.id not in used_legacy and (row.customer_id, row.collection_date.year) not in years and dec(row.quantity) > 0:
            group[0].append(row)
        else:
            group[2].append(row.id)
    for row, mode, adjustment in v3_q.all():
        if (row.farmer_id, row.collection_date, row.shift, row.milk_type) in keys:
            raise HTTPException(409, 'Duplicate legacy/V3 milk rows must be reconciled before bonus')
        group = groups[row.farmer_id]
        # Old deferred milk has a separate fully-funded reserve; new deferred
        # milk is eligible for the discretionary annual award. Immediate is never eligible.
        eligible_mode = mode is None or (mode == 'DEFERRED' and adjustment is not None)
        if eligible_mode and not row.pending_review and row.id not in used_v3 and (row.farmer_id, row.collection_date.year) not in years and dec(row.quantity_litres) > 0:
            group[1].append(row)
        else:
            group[2].append(row.id)
    return groups


def _group_totals(group):
    legacy, v3, excluded = group
    litres = sum((dec(r.quantity) for r in legacy), Decimal('0')) + sum(
        (dec(r.quantity_litres) for r in v3), Decimal('0'))
    return legacy, v3, len(excluded), litres


def _eligibility(db, did, fid, start, end):
    return _group_totals(_eligible_groups(db, did, start, end, fid).get(fid, ([], [], [])))


def eligible_totals(db, did, start, end):
    """Bound memory by farmer count rather than years of collection rows."""
    l, c, v = ScanRow, V3MilkCollection, V3MilkValuation
    legacy_filters = (l.dairy_id==did, ScanBatch.dairy_id==did, l.approved.is_(True),
        ScanBatch.kind.in_(['milk','MILK_REGISTER']), l.collection_date.between(start,end))
    v3_filters = (c.dairy_id==did, v.dairy_id==did, c.delivery_state=='SENT',
                  c.collection_date.between(start,end))
    duplicate = db.query(c.id).join(v,v.collection_id==c.id).join(l,and_(
        l.customer_id==c.farmer_id,l.collection_date==c.collection_date,
        l.session==c.shift,l.milk_type==c.milk_type)).join(ScanBatch,ScanBatch.id==l.batch_id).filter(
        *legacy_filters,*v3_filters).first()
    if duplicate:
        raise HTTPException(409,'Duplicate legacy/V3 milk rows must be reconciled before bonus')
    def old_year(fid,day):
        return exists().where(and_(AnnualMilkRebate.dairy_id==did, AnnualMilkRebate.customer_id==fid,
            AnnualMilkRebate.year==extract('year',day), AnnualMilkRebate.status=='APPROVED'))
    legacy = db.query(l.customer_id,cast(func.sum(cast(l.quantity, Numeric(14,4))),Numeric(14,4))).join(
        ScanBatch,ScanBatch.id==l.batch_id).filter(*legacy_filters,l.quantity>0,
        or_(l.bakshis_mode.is_(None),l.bakshis_mode=='DEFERRED'),
        ~exists().where(and_(MilkBonusAllocation.dairy_id==did,MilkBonusAllocation.scan_row_id==l.id)),
        ~old_year(l.customer_id,l.collection_date)).group_by(l.customer_id).all()
    v3 = db.query(c.farmer_id,func.sum(c.quantity_litres)).join(v,v.collection_id==c.id).filter(
        *v3_filters,c.quantity_litres>0,
        or_(v.bakshis_mode.is_(None),and_(v.bakshis_mode=='DEFERRED',v.bakshis_rate_adjustment.isnot(None))),
        or_(c.pending_review.is_(None),cast(c.pending_review,String)=='null'),
        ~exists().where(and_(MilkBonusV3Allocation.dairy_id==did,MilkBonusV3Allocation.collection_id==c.id)),
        ~old_year(c.farmer_id,c.collection_date)).group_by(c.farmer_id).all()
    totals={}
    for fid,qty in legacy+v3:
        totals[fid]=totals.get(fid,Decimal('0'))+dec(qty)
    return totals


def _unreconciled_v3(db,did,fid,start,end):
    return db.query(V3MilkCollection.id).filter(
        V3MilkCollection.dairy_id==did,V3MilkCollection.farmer_id==fid,
        V3MilkCollection.collection_date.between(start,end),
        or_(V3MilkCollection.delivery_state!='SENT',and_(V3MilkCollection.pending_review.isnot(None),cast(V3MilkCollection.pending_review,String)!='null'))).first() is not None


def _assert_payout_unlocked(db,did,start,end):
    from ..models import BillingPeriod
    if db.query(BillingPeriod.id).filter(
        BillingPeriod.dairy_id==did,BillingPeriod.status=='FINALIZED',
        BillingPeriod.start_date<=end,BillingPeriod.end_date>=start).first():
        raise HTTPException(409,'Payout term is finalized. Choose a future, open settlement term')


def _preview(db,did,body):
    if (body.payout_start,body.payout_end)!=term_for(body.payout_start,db,did):
        raise HTTPException(422,"Select a complete dairy billing period")
    farmer=db.query(Customer).filter_by(id=body.farmer_id,dairy_id=did,active=True).first()
    if farmer is None: raise HTTPException(404,'Farmer not found in this dairy')
    _assert_payout_unlocked(db,did,body.payout_start,body.payout_end)
    if _unreconciled_v3(db,did,farmer.id,body.period_start,body.period_end):
        raise HTTPException(409,'V3 milk must be reconciled into V2 billing before awarding a bonus')
    legacy,v3,excluded,litres=_eligibility(db,did,farmer.id,body.period_start,body.period_end)
    if (legacy or v3) and cash(litres*body.per_litre)<=0:
        raise HTTPException(422,'Bonus must total at least Rs 0.01; raise the per-litre amount')
    return {'farmer_id':farmer.id,'farmer_name':farmer.name,'period_start':str(body.period_start),
            'period_end':str(body.period_end),'eligible_rows':len(legacy)+len(v3),
            'excluded_rows':excluded,'eligible_litres':str(litres),
            'per_litre':str(body.per_litre),'amount':str(cash(litres*body.per_litre)),
            'payout_start':str(body.payout_start),'payout_end':str(body.payout_end)}


@router.post('/preview')
def preview_bonus(body:BonusIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    return _preview(db,ctx.dairy.id,body)


@router.post('/draft',status_code=201)
def draft_bonus(body:BonusIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    data=_preview(db,ctx.dairy.id,body)
    if not data['eligible_rows']:raise HTTPException(409,'No unawarded approved milk rows in this period')
    if db.query(MilkBonusAward.id).filter_by(dairy_id=ctx.dairy.id,customer_id=body.farmer_id,
            kind=body.kind,period_start=body.period_start,period_end=body.period_end,
            status='DRAFT').first():
        raise HTTPException(409,'Edit the existing draft instead of creating another')
    award=MilkBonusAward(dairy_id=ctx.dairy.id,customer_id=body.farmer_id,kind=body.kind,
       description=body.description.strip(),period_start=body.period_start,period_end=body.period_end,
       payout_start=body.payout_start,payout_end=body.payout_end,per_litre=body.per_litre,
       status='DRAFT',created_by=ctx.user.id)
    db.add(award);db.flush()
    record_audit(db,ctx.dairy.id,ctx.user.id,'bonus_drafted','milk_bonus',award.id,
                 {'kind':body.kind,'period':data['period_start']+'..'+data['period_end']})
    db.commit()
    return {'id':award.id,'status':'DRAFT',**data}


@router.post('/{award_id}/approve')
def approve_bonus(award_id:int,ctx:OwnerDep,db:Session=Depends(get_db)):
    from ..models import Dairy
    db.query(Dairy.id).filter_by(id=ctx.dairy.id).with_for_update().one()
    award=db.query(MilkBonusAward).filter_by(id=award_id,dairy_id=ctx.dairy.id).with_for_update().first()
    if award is None:raise HTTPException(404,'Bonus not found')
    if award.status!='DRAFT':raise HTTPException(409,'Bonus already approved')
    if datetime.now(ZoneInfo('Asia/Kolkata')).date()<=award.period_end:raise HTTPException(409,'Cannot approve until the full milk period is over')
    # Lock the farmer row to serialize two different awards approved concurrently.
    farmer=db.query(Customer).filter_by(id=award.customer_id,dairy_id=ctx.dairy.id,active=True).with_for_update().first()
    if farmer is None:raise HTTPException(404,'Farmer not found')
    _assert_payout_unlocked(db,ctx.dairy.id,award.payout_start,award.payout_end)
    if _unreconciled_v3(db,ctx.dairy.id,farmer.id,award.period_start,award.period_end):
        raise HTTPException(409,'V3 collections must be reconciled before calculating the bonus')
    eligible,eligible_v3,_,litres=_eligibility(db,ctx.dairy.id,farmer.id,award.period_start,award.period_end)
    if not (eligible or eligible_v3):raise HTTPException(409,'No previously unawarded milk litres remain')
    if len(eligible)+len(eligible_v3)>20000:raise HTTPException(422,'Bonus exceeds safe limit; split the period')
    for row in eligible:
        db.add(MilkBonusAllocation(dairy_id=ctx.dairy.id,award_id=award.id,scan_row_id=row.id,
                                   litres_snapshot=dec(row.quantity)))
    for row in eligible_v3:
        db.add(MilkBonusV3Allocation(dairy_id=ctx.dairy.id,award_id=award.id,
                                    collection_id=row.id,litres_snapshot=dec(row.quantity_litres)))
    award.litres_snapshot=litres
    award.amount_snapshot=cash(litres*dec(award.per_litre))
    from ..services.settlement_credits import deferred_liability
    award.deferred_amount_snapshot=deferred_liability(db,ctx.dairy.id,eligible,eligible_v3)
    award.approved_at=datetime.now(timezone.utc)
    award.approved_by=ctx.user.id
    award.status='APPROVED'
    notice=DairyBroadcast(dairy_id=ctx.dairy.id,created_by=ctx.user.id,
        message=f'बक्षीस मंजूर: {award.period_start} ते {award.period_end}, '
                f'{litres} L × ₹{award.per_litre} = ₹{award.amount_snapshot}. '
                f'देय टर्म: {award.payout_start} ते {award.payout_end}.')
    db.add(notice);db.flush()
    db.add(DairyBroadcastRecipient(dairy_id=ctx.dairy.id,broadcast_id=notice.id,farmer_id=farmer.id))
    record_audit(db,ctx.dairy.id,ctx.user.id,'bonus_approved','milk_bonus',award.id,
                 {'farmer_id':farmer.id,'litres':str(litres),'amount':str(award.amount_snapshot),
                  'included_row_count':len(eligible)+len(eligible_v3)})
    try:db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409,'Milk row already used by another award; refresh and preview again') from exc
    return {'id':award.id,'kind':award.kind,'status':award.status,
            'litres':str(litres),'amount':str(award.amount_snapshot),
            'payout_start':str(award.payout_start),'payout_end':str(award.payout_end)}


@router.get('/annual-register')
def annual_register(ctx:OwnerManagerDep,year:int=Query(2025,ge=2020,le=2100),
                    db:Session=Depends(get_db)):
    start,end=date(year,1,1),date(year,12,31)
    approved_legacy=db.query(ScanRow.customer_id,func.sum(ScanRow.quantity)).join(
        ScanBatch,ScanBatch.id==ScanRow.batch_id).filter(
        ScanRow.dairy_id==ctx.dairy.id,ScanBatch.dairy_id==ctx.dairy.id,
        ScanRow.approved.is_(True),ScanBatch.kind.in_(['milk','MILK_REGISTER']),
        ScanRow.collection_date.between(start,end)).group_by(ScanRow.customer_id).all()
    v3_sent=db.query(V3MilkCollection.farmer_id,func.sum(V3MilkCollection.quantity_litres)).filter(
        V3MilkCollection.dairy_id==ctx.dairy.id,V3MilkCollection.delivery_state=='SENT',
        V3MilkCollection.collection_date.between(start,end)).group_by(V3MilkCollection.farmer_id).all()
    amounts={}
    for fid,qty in approved_legacy+v3_sent:
        amounts[fid]=amounts.get(fid,Decimal('0'))+dec(qty)
    reserved={}
    legacy_used=db.query(ScanRow.customer_id,func.sum(MilkBonusAllocation.litres_snapshot)).join(
        MilkBonusAllocation,MilkBonusAllocation.scan_row_id==ScanRow.id).filter(
        MilkBonusAllocation.dairy_id==ctx.dairy.id,ScanRow.collection_date.between(start,end)).group_by(
        ScanRow.customer_id).all()
    v3_used=db.query(V3MilkCollection.farmer_id,func.sum(MilkBonusV3Allocation.litres_snapshot)).join(
        MilkBonusV3Allocation,MilkBonusV3Allocation.collection_id==V3MilkCollection.id).filter(
        MilkBonusV3Allocation.dairy_id==ctx.dairy.id,V3MilkCollection.collection_date.between(start,end)).group_by(
        V3MilkCollection.farmer_id).all()
    for fid,qty in legacy_used+v3_used:
        reserved[fid]=reserved.get(fid,Decimal('0'))+dec(qty)
    old_year_awards={fid for (fid,) in db.query(AnnualMilkRebate.customer_id).filter_by(
        dairy_id=ctx.dairy.id,year=year,status='APPROVED').all()}
    eligible_by_farmer=eligible_totals(db,ctx.dairy.id,start,end)
    awards=db.query(MilkBonusAward).filter_by(dairy_id=ctx.dairy.id,kind='YEAR_END',
        period_start=start,period_end=end).all()
    by_farmer={}
    for a in sorted(awards,key=lambda row:(row.status=='APPROVED',row.id)):
        by_farmer[a.customer_id]=a
    farmers=db.query(Customer).filter_by(dairy_id=ctx.dairy.id,active=True).order_by(Customer.code).limit(2000).all()
    return {'year':year,'farmers':[{'id':f.id,'code':f.code,'name':f.name,
        'annual_litres':str(amounts.get(f.id,Decimal('0'))),
        'eligible_litres':str(eligible_by_farmer.get(f.id,Decimal('0'))),
        'award':({'id':by_farmer[f.id].id,'status':by_farmer[f.id].status,
          'per_litre':str(by_farmer[f.id].per_litre),
          'amount':str(by_farmer[f.id].amount_snapshot or cash(eligible_by_farmer.get(f.id,Decimal('0'))*dec(by_farmer[f.id].per_litre))),
          'payout_start':str(by_farmer[f.id].payout_start)} if f.id in by_farmer else None)} for f in farmers]}


@router.put('/draft/{award_id}')
def revise_draft(award_id:int,body:BonusIn,ctx:OwnerDep,db:Session=Depends(get_db)):
    award=db.query(MilkBonusAward).filter_by(id=award_id,dairy_id=ctx.dairy.id).with_for_update().first()
    if not award:raise HTTPException(404,'Draft not found')
    if award.status!='DRAFT':raise HTTPException(409,'Only undispatched drafts are editable')
    if (award.customer_id,award.kind,award.period_start,award.period_end)!=(
            body.farmer_id,body.kind,body.period_start,body.period_end):
        raise HTTPException(422,'Draft farmer/year cannot change; create another award')
    data=_preview(db,ctx.dairy.id,body)
    award.per_litre=body.per_litre;award.description=body.description.strip()
    award.payout_start=body.payout_start;award.payout_end=body.payout_end
    record_audit(db,ctx.dairy.id,ctx.user.id,'bonus_draft_revised','milk_bonus',award.id,
        {'rate':str(body.per_litre),'amount_preview':data['amount']})
    db.commit();return {'id':award.id,'status':'DRAFT',**data}


@router.delete('/draft/{award_id}')
def discard_draft(award_id:int,ctx:OwnerDep,db:Session=Depends(get_db)):
    award=db.query(MilkBonusAward).filter_by(id=award_id,dairy_id=ctx.dairy.id).with_for_update().first()
    if not award:raise HTTPException(404,'Draft not found')
    if award.status!='DRAFT':raise HTTPException(409,'Already dispatched, cannot delete')
    record_audit(db,ctx.dairy.id,ctx.user.id,'bonus_draft_deleted','milk_bonus',award.id,{'farmer':award.customer_id})
    db.delete(award);db.commit();return {'deleted':True}


@router.get('/farmers/{farmer_id}')
def list_bonus(farmer_id:int,ctx:OwnerManagerDep,db:Session=Depends(get_db)):
    if not db.query(Customer.id).filter_by(dairy_id=ctx.dairy.id,id=farmer_id).first():raise HTTPException(404,'Farmer not found')
    rows=db.query(MilkBonusAward).filter_by(dairy_id=ctx.dairy.id,customer_id=farmer_id).order_by(MilkBonusAward.id.desc()).limit(40).all()
    return {'awards':[{'id':r.id,'kind':r.kind,'status':r.status,'description':r.description,
             'period_start':str(r.period_start),'period_end':str(r.period_end),
             'payout_start':str(r.payout_start),'payout_end':str(r.payout_end),
             'rate':str(r.per_litre),'litres':str(r.litres_snapshot) if r.litres_snapshot is not None else None,
             'amount':str(r.amount_snapshot) if r.amount_snapshot is not None else None} for r in rows]}


class BroadcastIn(BaseModel):
    message: str = Field(min_length=1,max_length=1000)
    center_id: int | None = Field(default=None,gt=0)


@message_router.post('/send',status_code=201)
def send_message(body:BroadcastIn,ctx:OwnerManagerDep,db:Session=Depends(get_db)):
    text=body.message.strip()
    if not text:raise HTTPException(422,'Enter a message')
    if body.center_id and not db.query(DairyCenter.id).filter_by(
            dairy_id=ctx.dairy.id,id=body.center_id,active=True).first():
        raise HTTPException(404,'Center not found')
    ids=db.query(Customer.id).filter_by(dairy_id=ctx.dairy.id,active=True)
    if body.center_id:
        ids=ids.join(CenterFarmer,CenterFarmer.farmer_id==Customer.id).filter(
            CenterFarmer.dairy_id==ctx.dairy.id,CenterFarmer.center_id==body.center_id)
    farmer_ids=[r[0] for r in ids.all()]
    if not farmer_ids:raise HTTPException(422,'No active farmers in the selected audience')
    event=DairyBroadcast(dairy_id=ctx.dairy.id,created_by=ctx.user.id,
                         center_id=body.center_id,message=text)
    db.add(event);db.flush()
    db.add_all(DairyBroadcastRecipient(dairy_id=ctx.dairy.id,broadcast_id=event.id,
                                      farmer_id=fid) for fid in farmer_ids)
    # The broadcast remains the single in-app record. Create delivery-only
    # notification/outbox rows so the same message reaches registered FCM devices.
    preview=text if len(text)<=300 else text[:297]+'…'
    notices=[V3Notification(dairy_id=ctx.dairy.id,farmer_id=fid,kind='OWNER_MESSAGE',
                            title='डेअरीचा संदेश',message=preview) for fid in farmer_ids]
    db.add_all(notices);db.flush()
    db.add_all(V3OutboxEvent(dairy_id=ctx.dairy.id,notification_id=notice.id,
                             event_type='OWNER_MESSAGE') for notice in notices)
    record_audit(db,ctx.dairy.id,ctx.user.id,'farmer_message_created','dairy_broadcast',event.id,
                 {'center_id':body.center_id,'recipients':len(farmer_ids)})
    db.commit()
    return {'id':event.id,'recipients':len(farmer_ids),'delivery':'IN_APP_AND_PUSH_QUEUED',
            'note':'In-app messages are saved; FCM push is queued for registered devices. WhatsApp is not auto-sent.'}


@message_router.get('/mine')
def my_messages(ctx:EcosystemDep,limit:int=Query(20,ge=1,le=100),db:Session=Depends(get_db)):
    if ctx.membership.role!='FARMER':raise HTTPException(403,'Farmer access required')
    from .ecosystem import farmer_scope
    farmer_id=farmer_scope(ctx,db)
    messages=db.query(DairyBroadcast).join(DairyBroadcastRecipient,
          DairyBroadcastRecipient.broadcast_id==DairyBroadcast.id).filter(
          DairyBroadcast.dairy_id==ctx.dairy.id,DairyBroadcastRecipient.dairy_id==ctx.dairy.id,
          DairyBroadcastRecipient.farmer_id==farmer_id).order_by(DairyBroadcast.id.desc()).limit(limit).all()
    return {'messages':[{'id':r.id,'message':r.message,'created_at':str(r.created_at)} for r in messages]}
