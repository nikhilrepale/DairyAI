"""Owner's bounded term ledgers with audited, version-checked corrections.

Milk corrections retain their existing workflow state. A previously SENT record is
revalued and its revised result is delivered to the farmer's in-app inbox in the
same transaction. Feed edits never rewrite the original ledger journal: a signed
adjustment is posted for the delta, and inventory receives a compensating movement.
Finalized terms cannot be modified here.
"""
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..models import (
    AuditLog, BillingPeriod, Customer, Dairy, DairyBroadcast, DairyBroadcastRecipient,
    FeedProduct, FeedSale, FeedSaleItem, LedgerEntry, MilkRateChart, StockMovement,
    ScanBatch, ScanRow,
    V3MilkCollection, V3MilkQualityTest, V3MilkValuation,
)
from ..security import OwnerManagerDep, OwnerDep
from ..services.audit import record_audit
from ..services.platform_remittance import india_today
from ..services.bill_presentation import farmer_milk_line
from ..services.rate_charts import RateChartError, RateChartService
from .ecosystem import notify
from ..services.feed_notifications import notify_feed, feed_payment_description
from ..services.feed_inventory import payment_payload, payment_line_payload

router = APIRouter(prefix='/api/v3/owner/term-ledger', tags=['owner term corrections'])


def _validate_dates(start: date, end: date) -> None:
    if start > end or (end-start).days > 34:
        raise HTTPException(422, 'Choose a date range of 1-35 days')


def _editable(db: Session, dairy_id: int, day: date) -> bool:
    return db.query(BillingPeriod.id).filter(
        BillingPeriod.dairy_id == dairy_id,
        BillingPeriod.status == 'FINALIZED',
        BillingPeriod.start_date <= day,
        BillingPeriod.end_date >= day,
    ).first() is None


def _must_be_editable(db: Session, dairy_id: int, day: date) -> None:
    if not _editable(db, dairy_id, day):
        raise HTTPException(409, 'This billing term is finalized. Use a separate adjustment workflow.')


def _money(v: Decimal) -> Decimal:
    return v.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _litres(v: Decimal) -> Decimal:
    return v.quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)


def _milk_line(row, farmer, quality, valuation, editable=True):
    from ..services.offline_pricing import frozen_basis
    return {
        'id': row.id, 'version': row.version, 'farmer_id': farmer.id,
        'code': farmer.code, 'name': farmer.name, 'center_id': farmer.center_id,
        'date': row.collection_date.isoformat(),
        'shift': row.shift, 'milk_type': row.milk_type,
        'litres': str(row.quantity_litres), 'fat': str(quality.fat) if quality else (
            str(row.collector_fat) if row.collector_fat is not None else None),
        'snf': str(quality.snf) if quality else (
            str(row.collector_snf) if row.collector_snf is not None else None),
        'quality_approved': quality is not None, 'state': row.delivery_state,
        'pricing_basis': frozen_basis(valuation),
        'rate': str(valuation.rate_per_litre) if valuation else None,
        'amount': str(valuation.amount) if valuation else None, 'editable': editable,
        **({**{k:row.pending_review[k] for k in ('litres','fat','snf','rate','amount') if k in row.pending_review},
             'pending_action':row.pending_review['action']} if row.pending_review else {}),
    }


@router.get('/locked')
def locked_term_dates(ctx: OwnerManagerDep, start: date, end: date,
                      db: Session = Depends(get_db)):
    _validate_dates(start,end)
    periods=db.query(BillingPeriod.start_date,BillingPeriod.end_date).filter(
        BillingPeriod.dairy_id==ctx.dairy.id,BillingPeriod.status=='FINALIZED',
        BillingPeriod.end_date>=start,BillingPeriod.start_date<=end).all()
    return {'periods':[{'start':str(p.start_date),'end':str(p.end_date)} for p in periods]}


@router.get('/milk')
def milk_ledger(ctx: OwnerManagerDep, start: date, end: date,
                q: str = Query('', max_length=80),
                limit: int = Query(80, ge=1, le=100),
                offset: int = Query(0, ge=0),
                db: Session = Depends(get_db),
                farmer_id: Annotated[int | None, Query(ge=1)] = None):
    _validate_dates(start, end)
    query = db.query(V3MilkCollection, Customer, V3MilkQualityTest, V3MilkValuation).join(
        Customer, and_(Customer.id == V3MilkCollection.farmer_id,
                       Customer.dairy_id == ctx.dairy.id)
    ).outerjoin(V3MilkQualityTest, and_(V3MilkQualityTest.collection_id == V3MilkCollection.id,
                                        V3MilkQualityTest.dairy_id == ctx.dairy.id)
    ).outerjoin(V3MilkValuation, and_(V3MilkValuation.collection_id == V3MilkCollection.id,
                                     V3MilkValuation.dairy_id == ctx.dairy.id)
    ).filter(V3MilkCollection.dairy_id == ctx.dairy.id,
             V3MilkCollection.collection_date.between(start, end))
    if farmer_id is not None:
        query = query.filter(V3MilkCollection.farmer_id == farmer_id)
    if q.strip():
        needle = f"%{q.strip().lower()}%"
        query = query.filter(or_(func.lower(Customer.name).like(needle),
                                 func.lower(Customer.code).like(needle)))
    records = query.order_by(Customer.code, V3MilkCollection.collection_date,
                             V3MilkCollection.shift, V3MilkCollection.id).offset(offset).limit(limit+1).all()
    locked = [(a,b) for a,b in db.query(BillingPeriod.start_date, BillingPeriod.end_date).filter(
        BillingPeriod.dairy_id == ctx.dairy.id, BillingPeriod.status == 'FINALIZED',
        BillingPeriod.end_date >= start, BillingPeriod.start_date <= end).all()]
    def unlocked(day):
        return all(not (p[0] <= day <= p[1]) for p in locked)
    rows=[]
    service=RateChartService(db,ctx.dairy.id,ctx.user.id)
    # One bounded chart read, rather than one matrix query per date/row.
    charts=None
    rates={}
    for c,f,t,v in records[:limit]:
        row=_milk_line(c,f,t,v,unlocked(c.collection_date))
        if v is None and row['editable'] and row['fat'] is not None and row['snf'] is not None:
            key=(c.milk_type,c.collection_date)
            try:
                if charts is None:
                    charts=db.query(MilkRateChart).options(selectinload(MilkRateChart.entries)).filter(
                        MilkRateChart.dairy_id==ctx.dairy.id,MilkRateChart.status=='ACTIVE',
                        MilkRateChart.purpose=='PURCHASE',
                        MilkRateChart.effective_from<=end,
                        or_(MilkRateChart.effective_to.is_(None),MilkRateChart.effective_to>=start)
                    ).order_by(MilkRateChart.effective_from.desc(),MilkRateChart.id.desc()).all()
                chart=next((x for x in charts if x.milk_type==key[0] and x.effective_from<=key[1]
                    and (x.effective_to is None or x.effective_to>=key[1])),None)
                if chart is not None:
                    rate_key=(chart.id,Decimal(row['fat']),Decimal(row['snf']))
                    if rate_key not in rates:
                        try:rates[rate_key]=service.calculate(chart,Decimal('1'),rate_key[1],rate_key[2])[0]
                        except RateChartError:rates[rate_key]=None
                    rate=rates[rate_key]
                    if rate is not None:
                        from ..services.bakshis import quote
                        rate,amount,_=quote(db,c,rate,Decimal(row['litres']))
                        row.update(rate=str(rate),amount=str(amount),price_is_estimate=True)
            except RateChartError:
                pass
        rows.append(row)
    from ..services.quantity_alerts import three_day_baselines
    groups={}
    for row in rows: groups.setdefault((row['date'],row['shift']),[]).append(row)
    for (day,shift),group in groups.items():
        bases=three_day_baselines(db,ctx.dairy.id,date.fromisoformat(day),[r['farmer_id'] for r in group],shift=shift)
        for row in group:
            avg=bases.get((row['farmer_id'],row['milk_type'],shift))
            row['volume_baseline']=str(avg) if avg is not None else None
    return {'rows':rows,'next_offset': offset+limit if len(records)>limit else None}


class MilkTermCreate(BaseModel):
    farmer_id: int = Field(gt=0)
    collection_date: date
    shift: str = Field(pattern='^(morning|evening)$')
    milk_type: str = Field(pattern='^(cow|buffalo)$')
    litres: Decimal = Field(gt=0, max_digits=8, decimal_places=1)
    fat: Decimal | None = Field(default=None, gt=0, le=15, max_digits=6, decimal_places=1)
    snf: Decimal | None = Field(default=None, gt=0, le=20, max_digits=6, decimal_places=1)
    request_id: str = Field(min_length=16, max_length=64)


@router.post('/milk', status_code=201)
def add_missing_term_milk(body: MilkTermCreate, ctx: OwnerManagerDep,
                          db: Session = Depends(get_db)):
    """Explicitly add a blank/backdated worksheet cell; retain quality approval."""
    from ..services.sync_receipts import lock_dairy_for_collection
    from ..models import MilkSyncReceipt
    lock_dairy_for_collection(db,ctx.dairy.id)
    if db.get(MilkSyncReceipt,(ctx.dairy.id,body.request_id)):
        raise HTTPException(409,'This request was already cancelled')
    _must_be_editable(db, ctx.dairy.id, body.collection_date)
    farmer = db.query(Customer).filter_by(
        id=body.farmer_id, dairy_id=ctx.dairy.id, active=True).first()
    if farmer is None or farmer.center_id is None:
        raise HTTPException(404, 'Active farmer with assigned centre not found')
    prior=db.query(V3MilkCollection).filter_by(
        dairy_id=ctx.dairy.id,client_request_id=body.request_id).first()
    if prior:
        if (prior.farmer_id,prior.collection_date,prior.shift,prior.milk_type,
            prior.quantity_litres,prior.collector_fat,prior.collector_snf)!=(
            body.farmer_id,body.collection_date,body.shift,body.milk_type,
            body.litres,body.fat,body.snf):
            raise HTTPException(409, 'Request ID already used for different milk values')
        return {'created':False,'row':_milk_line(prior,farmer,db.query(V3MilkQualityTest).filter_by(collection_id=prior.id).first(),db.query(V3MilkValuation).filter_by(collection_id=prior.id).first())}
    legacy=db.query(ScanRow.id).join(ScanBatch,ScanRow.batch_id==ScanBatch.id).filter(
        ScanRow.dairy_id==ctx.dairy.id,ScanRow.customer_id==farmer.id,
        ScanRow.collection_date==body.collection_date,ScanRow.session==body.shift,
        ScanRow.milk_type==body.milk_type,ScanRow.approved.is_(True),
        ScanBatch.kind.in_(['milk','MILK_REGISTER'])).first()
    if legacy:raise HTTPException(409, 'Approved milk already exists for this shift in the legacy register')
    if body.fat is None or body.snf is None:
        raise HTTPException(422, 'Owner milk entry requires both FAT and SNF')
    row=V3MilkCollection(dairy_id=ctx.dairy.id,center_id=farmer.center_id,
        farmer_id=farmer.id,collector_id=ctx.user.id,collection_date=body.collection_date,
        shift=body.shift,milk_type=body.milk_type,quantity_litres=body.litres,
        collector_fat=body.fat,collector_snf=body.snf,client_request_id=body.request_id,
        state='RECEIVED',delivery_state='CHECK')
    db.add(row)
    try:
        db.flush()
        record_audit(db,ctx.dairy.id,ctx.user.id,'v3_term_blank_cell_filled',
            'v3_milk_collection',row.id,{'farmer_id':farmer.id,'center_id':farmer.center_id,
            'date':str(body.collection_date),'shift':body.shift,'milk_type':body.milk_type,
            'litres':str(body.litres),'quality_pending':True})
        from .owner_workflow import _prepare_impl, PrepareIn
        _prepare_impl(row.id,PrepareIn(expected_version=row.version,quantity_litres=body.litres,
            fat=body.fat,snf=body.snf),ctx,db,send=True,commit=False)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'This date, farmer, shift and milk type already has an entry') from exc
    quality=db.query(V3MilkQualityTest).filter_by(collection_id=row.id).one()
    valuation=db.query(V3MilkValuation).filter_by(collection_id=row.id).one()
    return {'created':True,'row':_milk_line(row,farmer,quality,valuation)}


def cancel_milk(db,ctx,row,farmer,quality,valuation,reason,commit=True):
    from ..models import MilkBonusV3Allocation, MilkSyncReceipt, V3Notification, V3OutboxEvent
    if db.query(MilkBonusV3Allocation.id).filter_by(dairy_id=ctx.dairy.id,collection_id=row.id).first():
        raise HTTPException(409,'This entry has a distributed bonus; use an adjustment')
    before=_milk_line(row,farmer,quality,valuation)
    record_audit(db,ctx.dairy.id,ctx.user.id,'term_milk_cancelled','v3_milk_collection',row.id,
                 {'before':before,'reason':reason,'version':row.version+1})
    # All historical notices retain their original text. Never let an old
    # offline CREATE resurrect this cancelled row after a lost response.
    receipt=db.get(MilkSyncReceipt,(ctx.dairy.id,row.client_request_id))
    if receipt is None:
        db.add(MilkSyncReceipt(dairy_id=ctx.dairy.id,request_id=row.client_request_id,
            user_id=row.collector_id,payload_sha256=row.client_payload_sha256 or 'cancelled',
            result={'id':row.id,'cancelled':True,'state':'CANCELLED','farmer_id':row.farmer_id,
                    'collection_date':str(row.collection_date),'shift':row.shift,'version':row.version+1}))
    db.query(V3Notification).filter_by(dairy_id=ctx.dairy.id,collection_id=row.id).update(
        {'collection_id':None},synchronize_session=False)
    if row.delivery_state=='SENT':
        shown=farmer_milk_line(dict(before,bakshis_withheld=valuation.bakshis_withheld if valuation else 0,bakshis_rate=valuation.bakshis_rate if valuation else None))
        note=V3Notification(dairy_id=ctx.dairy.id,farmer_id=row.farmer_id,kind='MILK_CANCELLED',
            title='दूध नोंद रद्द केली',message=f'{row.collection_date} · {row.shift} · {row.quantity_litres} L · ₹{shown['amount'] if valuation else 0} रद्द')
        db.add(note);db.flush()
        db.add(V3OutboxEvent(dairy_id=ctx.dairy.id,notification_id=note.id,event_type='MILK_CANCELLED'))
    if valuation:db.delete(valuation);db.flush()
    if quality:db.delete(quality);db.flush()
    sent=row.delivery_state=='SENT'
    db.delete(row)
    if commit: db.commit()
    return {'changed':True,'deleted':True,'farmer_notified':sent,'row':None}

class MilkCorrection(BaseModel):
    quality_policy: int | None = Field(None, exclude=True)
    expected_version: int = Field(ge=1)
    litres: Decimal = Field(ge=0, max_digits=8, decimal_places=1)
    fat: Decimal | None = Field(default=None, gt=0, le=15, max_digits=6, decimal_places=1)
    snf: Decimal | None = Field(default=None, gt=0, le=20, max_digits=6, decimal_places=1)
    reason: str = Field(min_length=3, max_length=200)
    review: bool = False
    stage_for_review: bool = False
    preserve_pending: bool = False


@router.put('/milk/{collection_id}')
def correct_milk(collection_id: int, body: MilkCorrection, ctx: OwnerManagerDep,
                 db: Session = Depends(get_db)):
    from ..services.sync_receipts import lock_dairy_for_collection
    lock_dairy_for_collection(db,ctx.dairy.id)
    row = db.query(V3MilkCollection).filter_by(
        id=collection_id, dairy_id=ctx.dairy.id).with_for_update().first()
    if row is None:
        raise HTTPException(404, 'Milk entry not found')
    _must_be_editable(db, ctx.dairy.id, row.collection_date)
    if row.version != body.expected_version:
        raise HTTPException(409, 'Entry was edited elsewhere. Refresh to see the latest value.')
    farmer = db.query(Customer).filter_by(id=row.farmer_id, dairy_id=ctx.dairy.id).first()
    if farmer is None:
        raise HTTPException(409, 'Farmer record not found')
    quality = db.query(V3MilkQualityTest).filter_by(
        collection_id=row.id, dairy_id=ctx.dairy.id).first()
    valuation = db.query(V3MilkValuation).filter_by(
        collection_id=row.id, dairy_id=ctx.dairy.id).first()
    if row.pending_review and not body.stage_for_review:
        raise HTTPException(409, 'A correction is already awaiting review')
    if body.quality_policy == 515 and body.litres > 0:
        from ..services.entry_quality import validate_entry_quality
        try:
            chart = (db.query(MilkRateChart).filter_by(id=valuation.rate_chart_id,
                dairy_id=ctx.dairy.id,purpose='PURCHASE').first() if valuation else
                RateChartService(db,ctx.dairy.id,ctx.user.id).get_active_chart(row.milk_type,row.collection_date))
            if chart is None: raise RateChartError('Original rate chart missing')
            validate_entry_quality(chart,body.fat,body.snf)
        except RateChartError as exc:
            raise HTTPException(422,str(exc)) from exc
    if body.stage_for_review and row.delivery_state == 'SENT':
        if not quality or not valuation:
            raise HTTPException(409,'Incomplete pricing record')
        if body.litres == 0:
            from ..models import MilkBonusV3Allocation
            if db.query(MilkBonusV3Allocation.id).filter_by(dairy_id=ctx.dairy.id,collection_id=row.id).first():
                raise HTTPException(409,'This entry has a distributed bonus; use an adjustment')
            proposal = {'action':'DELETE','reason':body.reason}
        else:
            if body.fat is None or body.snf is None:
                raise HTTPException(422,'FAT and SNF required')
            if (row.quantity_litres,quality.fat,quality.snf)==(body.litres,body.fat,body.snf):
                proposal=None
            else:
                chart=db.query(MilkRateChart).filter_by(id=valuation.rate_chart_id,dairy_id=ctx.dairy.id,purpose='PURCHASE').first()
                if not chart: raise HTTPException(409,'Original rate chart missing')
                try:
                    rate,_=RateChartService(db,ctx.dairy.id,ctx.user.id).calculate(chart,body.litres,body.fat,body.snf)
                    from ..services.bakshis import quote
                    rate,amount,_=quote(db,row,rate,body.litres,valuation)
                except RateChartError as exc:
                    raise HTTPException(422,str(exc)) from exc
                proposal={'action':'EDIT','litres':str(body.litres),'fat':str(body.fat),'snf':str(body.snf),
                          'rate':str(rate),'amount':str(amount),'reason':body.reason}
        row.pending_review=proposal
        row.version+=1
        record_audit(db,ctx.dairy.id,ctx.user.id,'term_milk_review_staged','v3_milk_collection',row.id,
                     {'proposal':proposal,'version':row.version})
        db.commit()
        return {'changed':True,'farmer_notified':False,'row':_milk_line(row,farmer,quality,valuation)}
    if body.litres == 0:
        return cancel_milk(db,ctx,row,farmer,quality,valuation,body.reason)
    if row.state == 'PRICED' and (quality is None or valuation is None):
        raise HTTPException(409, 'Incomplete pricing record; contact administrator')
    if row.state not in ('PRICED', 'RECEIVED'):
        raise HTTPException(409, 'This entry cannot be edited from the term ledger')
    if body.fat is None or body.snf is None:
        raise HTTPException(422, 'Owner milk correction requires both FAT and SNF')
    # Unapproved provisional quality remains unapproved after correction.
    old = {'litres': str(row.quantity_litres),
           'fat': str(quality.fat if quality else row.collector_fat) if
                  (quality or row.collector_fat is not None) else None,
           'snf': str(quality.snf if quality else row.collector_snf) if
                  (quality or row.collector_snf is not None) else None,
           'amount': str(valuation.amount) if valuation else None,
           'rate': str(valuation.rate_per_litre) if valuation else None,
           'bakshis_withheld':str(valuation.bakshis_withheld or 0) if valuation else '0',
           'bakshis_rate':str(valuation.bakshis_rate) if valuation and valuation.bakshis_rate is not None else None}
    quantity_changed = row.quantity_litres != body.litres
    changed = quantity_changed or (
        quality.fat if quality else row.collector_fat) != body.fat or (
        quality.snf if quality else row.collector_snf) != body.snf
    if not changed and row.delivery_state=='SENT':
        return {'changed': False, 'row': _milk_line(row, farmer, quality, valuation)}
    if quality is not None:
        chart = db.query(MilkRateChart).filter_by(
            id=valuation.rate_chart_id, dairy_id=ctx.dairy.id, purpose='PURCHASE').first()
        if not chart:
            raise HTTPException(409, 'Original rate chart missing; cannot recalculate')
        try:
            rate, amount = RateChartService(db, ctx.dairy.id, ctx.user.id).calculate(
                chart, body.litres, body.fat, body.snf)
            from ..services.bakshis import quote
            rate, amount, bonus = quote(db, row, rate, body.litres, valuation)
        except RateChartError as exc:
            raise HTTPException(422, str(exc)) from exc
        quality.fat = body.fat
        quality.snf = body.snf
        quality.tested_by = ctx.user.id
        quality.approved_at = datetime.now(timezone.utc)
        valuation.rate_per_litre = rate
        valuation.amount = amount
        for key, value in bonus.items(): setattr(valuation, key, value)
        valuation.calculated_at = datetime.now(timezone.utc)
    else:
        from .owner_workflow import _prepare_impl, PrepareIn
        _prepare_impl(row.id,PrepareIn(expected_version=row.version,quantity_litres=body.litres,
            fat=body.fat,snf=body.snf,correction_reason=body.reason),ctx,db,send=not body.preserve_pending,commit=False)
        db.commit()
        quality=db.query(V3MilkQualityTest).filter_by(collection_id=row.id).one()
        valuation=db.query(V3MilkValuation).filter_by(collection_id=row.id).one()
        return {'changed':True,'farmer_notified':not body.preserve_pending,'row':_milk_line(row,farmer,quality,valuation)}
    row.quantity_litres = body.litres
    row.version += 1
    before_delivery = row.delivery_state
    # The compact register explicitly asks for revalidation; the historical
    # correction API retains its immediate-notification behavior by default.
    should_notify = before_delivery == 'SENT' or not body.preserve_pending
    row.delivery_state = 'SENT' if should_notify else 'READY'
    after={'litres':str(row.quantity_litres),'fat':str(body.fat),'snf':str(body.snf),
           'amount':str(valuation.amount),'rate':str(valuation.rate_per_litre),
           'bakshis_withheld':str(valuation.bakshis_withheld or 0),
           'bakshis_rate':str(valuation.bakshis_rate) if valuation.bakshis_rate is not None else None}
    if should_notify:
        shown_before,shown_after=farmer_milk_line(old),farmer_milk_line(after)
        from ..services.milk_display import quality as quality_display
        price_text = f'₹{Decimal(shown_after["rate"]):.2f}/लि.' if valuation else '—'
        previous_amount = f'₹{shown_before["amount"]}' if shown_before['amount'] is not None else 'तपासणी प्रलंबित'
        revised_amount = f'₹{shown_after["amount"]}' if valuation else 'तपासणी प्रलंबित'
        notify(db, ctx, row, f'MILK_CORRECTED_V{row.version}', 'दूध नोंद दुरुस्त झाली',
               (f'दिनांक {row.collection_date} · {row.shift} · {row.milk_type}. '
                f'लिटर {old["litres"]} → {row.quantity_litres} L; '
                f'FAT {quality_display(old["fat"])} → {quality_display(body.fat)}; '
                f'SNF {quality_display(old["snf"])} → {quality_display(body.snf)}; '
                f'दर {price_text} · दूध रक्कम {previous_amount} → {revised_amount}. '
                f'कारण: {body.reason.strip()}')[:300])
    record_audit(db, ctx.dairy.id, ctx.user.id, 'term_milk_corrected',
                 'v3_milk_collection', row.id,
                 {'before': old, 'after': after,
                  'reason':body.reason.strip(), 'farmer_notified':should_notify,
                  'version':row.version, 'review':body.review, 'previous_delivery_state':before_delivery})
    db.commit()
    return {'changed': True, 'farmer_notified':should_notify,
            'row': _milk_line(row, farmer, quality, valuation)}



class MilkAmountPreview(BaseModel):
    """Read-only, original-chart preview; corrections remain audited PUT requests."""
    expected_version: int = Field(ge=1)
    litres: Decimal = Field(gt=0, max_digits=10, decimal_places=3)
    fat: Decimal | None = Field(default=None, gt=0, le=15, max_digits=6, decimal_places=3)
    snf: Decimal | None = Field(default=None, gt=0, le=20, max_digits=6, decimal_places=3)


@router.post('/milk/{collection_id}/preview')
def milk_amount_preview(collection_id: int, body: MilkAmountPreview, ctx: OwnerManagerDep,
                        db: Session = Depends(get_db)):
    """Preview against the original rate-chart snapshot, not an active newer chart.

    This endpoint cannot write valuations, approve quality or notify farmers.
    """
    row = db.query(V3MilkCollection).filter_by(id=collection_id, dairy_id=ctx.dairy.id).first()
    if row is None:
        raise HTTPException(404, 'Milk entry not found')
    _must_be_editable(db, ctx.dairy.id, row.collection_date)
    if row.version != body.expected_version:
        raise HTTPException(409, 'Entry changed on the server; reload before editing')
    quality = db.query(V3MilkQualityTest).filter_by(
        dairy_id=ctx.dairy.id, collection_id=row.id).first()
    valuation = db.query(V3MilkValuation).filter_by(
        dairy_id=ctx.dairy.id, collection_id=row.id).first()
    if not quality and not valuation:
        return {'calculation_status': 'AWAITING_QUALITY', 'amount': None,
                'rate_per_litre': None, 'message': 'Quality checking has not approved this entry'}
    if not quality or not valuation:
        raise HTTPException(409, 'Incomplete pricing record; contact administrator')
    if body.fat is None or body.snf is None:
        return {'calculation_status': 'MISSING_QUALITY', 'amount': None,
                'rate_per_litre': None, 'message': 'FAT and SNF are required for priced milk'}
    chart = db.query(MilkRateChart).filter_by(
        id=valuation.rate_chart_id, dairy_id=ctx.dairy.id, purpose='PURCHASE').first()
    if chart is None:
        raise HTTPException(409, 'Original rate chart missing; cannot preview')
    try:
        rate, amount = RateChartService(db, ctx.dairy.id, ctx.user.id).calculate(
            chart, body.litres, body.fat, body.snf)
        from ..services.bakshis import quote
        rate, amount, _ = quote(db, row, rate, body.litres, valuation)
    except RateChartError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {'calculation_status': 'CALCULATED', 'amount': str(amount),
            'rate_per_litre': str(rate), 'chart_id': chart.id}

def _feed_row(sale, item, farmer, product, editable):
    return {'sale_id':sale.id,'item_id':item.id,'farmer_id':farmer.id,'client_request_id':sale.idempotency_key,
            'code':farmer.code,'name':farmer.name,'date':sale.sale_date.isoformat(),
            'product':product.product_name,'unit':product.unit,
            'quantity':str(item.quantity),'price':str(item.selling_price),
            'line_total':str(item.line_total),'sale_total':str(sale.total_amount),
            'editable':editable, 'product_id':product.id, 'notice_state':sale.notice_state, 'payment_mode':sale.payment_mode, 'refunded_on':str(sale.refunded_on) if sale.refunded_on else None,
            'voided':sale.voided_at is not None, 'void_reason':sale.void_reason or '', 'sale_item_count':len(sale.items),
            **payment_payload(sale), **payment_line_payload(sale, item),
            'payment_editable': sale.received_amount is not None and sale.payment_mode != 'UPI' and len(sale.items)==1}


@router.get('/feed')
def feed_ledger(ctx: OwnerManagerDep, start: date, end: date,
                q: str = Query('', max_length=80),
                sort: str = Query('desc', pattern='^(asc|desc)$'),
                limit: int = Query(80, ge=1, le=100),
                offset: int = Query(0, ge=0, le=10000),
                farmer_id: int | None = None,
                include_voided: bool = False,
                db: Session = Depends(get_db), all_history: bool = False):
    if all_history:
        if farmer_id is None:raise HTTPException(422,"Select a farmer")
        start=date(1900,1,1)
        if end>india_today():raise HTTPException(422,"Choose a past or current date")
    else:_validate_dates(start, end)
    query = db.query(FeedSale, FeedSaleItem, Customer, FeedProduct).join(
        FeedSaleItem, and_(FeedSaleItem.sale_id == FeedSale.id,
                           FeedSaleItem.dairy_id == ctx.dairy.id)
    ).join(Customer, and_(Customer.id == FeedSale.customer_id,
                          Customer.dairy_id == ctx.dairy.id)
    ).join(FeedProduct, and_(FeedProduct.id == FeedSaleItem.product_id,
                             FeedProduct.dairy_id == ctx.dairy.id)
    ).filter(FeedSale.dairy_id == ctx.dairy.id,
             FeedSale.sale_date.between(start, end))
    if farmer_id is not None:
        query = query.filter(FeedSale.customer_id == farmer_id)
    if not include_voided:
        query = query.filter(FeedSale.voided_at.is_(None))
    if q.strip():
        needle = f"%{q.strip().lower()}%"
        query = query.filter(or_(func.lower(Customer.name).like(needle),
                                 func.lower(Customer.code).like(needle)))
    row_count, total = query.with_entities(func.count(FeedSaleItem.id),func.coalesce(func.sum(FeedSaleItem.line_total),0)).filter(FeedSale.voided_at.is_(None)).one()
    pending_count = query.filter(FeedSale.notice_state=='PENDING', FeedSale.voided_at.is_(None)).with_entities(FeedSale.id).distinct().count()
    order = FeedSale.sale_date.asc() if sort == 'asc' else FeedSale.sale_date.desc()
    rows = query.options(selectinload(FeedSale.items)).order_by(order, FeedSale.id.desc(), FeedSaleItem.id).offset(offset).limit(limit+1).all()
    locked = [(a,b) for a,b in db.query(BillingPeriod.start_date,BillingPeriod.end_date).filter(
        BillingPeriod.dairy_id == ctx.dairy.id, BillingPeriod.status == 'FINALIZED',
        BillingPeriod.end_date >= start, BillingPeriod.start_date <= end).all()]
    from ..models import AuditLog
    ids=[str(s.id) for s,_,_,_ in rows[:limit]]
    requests={x[0] for x in db.query(AuditLog.entity_id).filter_by(dairy_id=ctx.dairy.id,
        action='feed_cancel_requested',entity_type='feed_sale').filter(AuditLog.entity_id.in_(ids)).all()}
    return {'rows': [{**_feed_row(s,i,f,p,s.voided_at is None and not any(a<=s.sale_date<=b for a,b in locked)),
                     'cancellation_requested':str(s.id) in requests and s.voided_at is None}
                     for s,i,f,p in rows[:limit]],
            'next_offset':offset+limit if len(rows)>limit else None, 'pending_count':pending_count,'count':row_count,'total':str(total)}


class FeedCorrection(BaseModel):
    expected_quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    expected_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    expected_sale_total: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=3, max_length=200)


@router.put('/feed/{sale_id}/items/{item_id}')
def correct_feed(sale_id: int, item_id: int, body: FeedCorrection,
                 ctx: OwnerManagerDep, db: Session = Depends(get_db)):
    from ..services.feed_inventory import lock_feed_writes
    lock_feed_writes(db,ctx.dairy.id)
    sale = db.query(FeedSale).filter_by(
        id=sale_id, dairy_id=ctx.dairy.id).with_for_update().first()
    if not sale:
        raise HTTPException(404, 'Feed sale not found')
    _assert_no_pending_feed_correction(db,ctx.dairy.id,sale.id)
    _must_be_editable(db, ctx.dairy.id, sale.sale_date)
    if sale.voided_at is not None:
        raise HTTPException(409, 'This sale was voided; its accounting effects are reversed')
    if sale.payment_mode != 'BILL' and not (sale.received_amount is not None and sale.payment_mode in ('CASH','RECEIVED') and ctx.membership.role == 'OWNER'):
        raise HTTPException(409, 'Paid receipt: record a confirmed refund and enter the corrected sale')
    item = db.query(FeedSaleItem).filter_by(
        id=item_id, sale_id=sale.id, dairy_id=ctx.dairy.id).with_for_update().first()
    if not item:
        raise HTTPException(404, 'Feed item not found')
    if (item.quantity != body.expected_quantity or item.selling_price != body.expected_price
        or sale.total_amount != body.expected_sale_total):
        raise HTTPException(409, 'Feed sale was edited elsewhere. Refresh before saving.')
    if ctx.membership.role != 'OWNER' and item.selling_price != body.price:
        raise HTTPException(403, 'Only the dairy owner may change a feed selling price')
    product = db.query(FeedProduct).filter_by(
        id=item.product_id, dairy_id=ctx.dairy.id).with_for_update().first()
    farmer = db.query(Customer).filter_by(
        id=sale.customer_id, dairy_id=ctx.dairy.id).first()
    if product is None or farmer is None:
        raise HTTPException(409, 'Feed product or farmer no longer exists')
    if item.quantity == body.quantity and item.selling_price == body.price:
        return {'changed': False, 'row':_feed_row(sale,item,farmer,product,True)}
    # A higher sale quantity must have available stock. Reducing quantity restores stock.
    delta = _litres(body.quantity-item.quantity)
    if delta > 0 and product.stock_quantity < delta:
        raise HTTPException(409, f'Insufficient stock; only {product.stock_quantity} {product.unit} available')
    prior = {'quantity':str(item.quantity),'price':str(item.selling_price),
             'line_total':str(item.line_total),'sale_total':str(sale.total_amount)}
    new_total = _money(body.quantity*body.price)
    price_delta = new_total-item.line_total
    if sale.received_amount is not None and sale.total_amount+price_delta < sale.paid_amount:
        raise HTTPException(409, 'Correct the actual cash amount in the Edit sheet first')
    if delta != 0:
        product.stock_quantity = _litres(product.stock_quantity-delta)
        db.add(StockMovement(dairy_id=ctx.dairy.id, product_id=product.id,
                             movement_type='adjustment',quantity_delta=-delta,
                             unit_cost=item.purchase_cost, reference_type='feed_sale_item',
                             reference_id=item.id,reason='sale_correction',created_by=ctx.user.id))
    item.quantity=body.quantity
    item.selling_price=body.price
    item.line_total=new_total
    sale.total_amount=_money(sale.total_amount+price_delta)
    # Original debit journal remains unchanged. Delta reconciles farmer balance
    # without double-counting: SettlementService reads the corrected FeedSale total.
    if price_delta != 0:
        db.add(LedgerEntry(dairy_id=ctx.dairy.id,customer_id=sale.customer_id,
                           entry_type='feed_sale_adjustment',amount=-price_delta,
                           description=f'Feed sale #{sale.id} correction: {body.reason.strip()[:90]}',
                           reference=f'feed-adjust-{sale.id}-{uuid4().hex}',entry_date=sale.sale_date))
    # In-app farmer notification uses existing targeted broadcast inbox; no schema change.
    message = (f'पशुखाद्य दुरुस्ती | {sale.sale_date} | विक्री #{sale.id} | '
               f'{product.product_name}: {prior["quantity"]} {product.unit} (₹{prior["line_total"]}) '
               f'→ {item.quantity} {product.unit} (₹{item.line_total}). '
               f'{feed_payment_description(sale)}; कारण: {body.reason.strip()}')
    if sale.notice_state == 'SENT':
        notify_feed(db, ctx, farmer.id, sale.id, 'FEED_EDITED',
                    'पशुखाद्य नोंद सुधारली', message)
    record_audit(db,ctx.dairy.id,ctx.user.id,'term_feed_corrected','feed_sale_item',item.id,
                 {'sale_id':sale.id,'before':prior,
                  'after':{'quantity':str(item.quantity),'price':str(item.selling_price),
                           'line_total':str(item.line_total),'sale_total':str(sale.total_amount)},
                  'reason':body.reason.strip(),'farmer_id':farmer.id,
                  'stock_delta':str(-delta),'ledger_delta':str(-price_delta)})
    db.commit()
    return {'changed':True,'farmer_notified':sale.notice_state=='SENT',
            'row':_feed_row(sale,item,farmer,product,True)}

# V3.31 - one verified correction operation for farmer, product and quantity.
# No hard deletes: sales retain their original receipt and journal history.
class FeedReassignIn(BaseModel):
    expected_farmer_id: int = Field(gt=0)
    expected_product_id: int = Field(gt=0)
    expected_quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    expected_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    expected_sale_total: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    farmer_id: int = Field(gt=0)
    product_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    expected_catalog_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    expected_received_amount: Decimal | None = Field(None, ge=0, max_digits=12, decimal_places=2)
    cash_received_amount: Decimal | None = Field(None, ge=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=3, max_length=200)


class FeedVoidIn(BaseModel):
    refund_confirmed: bool = False
    refund_method: Literal['CASH', 'UPI'] | None = None
    refunded_on: date | None = None
    expected_farmer_id: int = Field(gt=0)
    expected_sale_total: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    expected_received_amount: Decimal | None = Field(None, ge=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=3, max_length=200)


def _sale_net_journal(db: Session, dairy_id: int, sale_id: int) -> dict[int, Decimal]:
    """Check that journal entries attributable to a sale agree with its receipt.

    An old farmer may have several credit/reassignment corrections; their net
    must be zero before posting another reassignment. Never rewrite postings.
    """
    entries = db.query(LedgerEntry).filter(
        LedgerEntry.dairy_id == dairy_id,
        or_(LedgerEntry.reference == f'feed-sale-{sale_id}',
            LedgerEntry.reference.like(f'feed-adjust-{sale_id}-%'),
            LedgerEntry.reference.like(f'feed-revise-{sale_id}-%'),
            LedgerEntry.reference.like(f'feed-void-{sale_id}-%')),
    ).all()
    totals: dict[int, Decimal] = {}
    for entry in entries:
        totals[entry.customer_id] = totals.get(entry.customer_id, Decimal('0')) + Decimal(entry.amount)
    return {fid: _money(amount) for fid, amount in totals.items()}


def _assert_journal_consistent(db, dairy_id, sale):
    balances = _sale_net_journal(db, dairy_id, sale.id)
    if any(amount != (-sale.bill_amount if fid == sale.customer_id else 0)
           for fid, amount in balances.items()) or (sale.bill_amount and sale.customer_id not in balances):
        raise HTTPException(409, 'Feed sale ledger is inconsistent; reconcile the journal before editing')


def _feed_post(db, ctx, sale, farmer_id, amount, detail):
    if amount == 0:
        return
    db.add(LedgerEntry(dairy_id=ctx.dairy.id, customer_id=farmer_id,
                       entry_type='feed_sale_reassignment', amount=_money(amount),
                       description=detail[:255],
                       reference=f'feed-revise-{sale.id}-{uuid4().hex}',
                       entry_date=sale.sale_date))


def _feed_notice(db, ctx, farmer_id: int, sale_id: int, message: str,
                 kind: str = 'FEED_EDITED'):
    notify_feed(db, ctx, farmer_id, sale_id, kind,
                'पशुखाद्य नोंद रद्द झाली' if kind == 'FEED_VOIDED' else 'पशुखाद्य नोंद बदलली', message)


def _feed_summary(sale, items, products):
    return ' + '.join(f'{products[item.product_id].product_name}: {item.quantity} '
                    f'{products[item.product_id].unit} × ₹{item.selling_price} = ₹{item.line_total}'
                    for item in items)


@router.put('/feed/{sale_id}/items/{item_id}/revise')
def revise_feed_sale(sale_id: int, item_id: int, body: FeedReassignIn,
                     ctx: OwnerDep, db: Session = Depends(get_db)):
    return _revise_feed_sale(sale_id,item_id,body,ctx,db)


def _revise_feed_sale(sale_id,item_id,body,ctx,db,*,commit=True,notify_changes=True,lock=True,preserve_price=False):
    """Correct the selected line and optionally transfer the entire receipt.

    Precondition fields prevent stale changes. Selling price is **never** taken
    from the request: it is read under lock from the registered feed product.
    """
    from ..services.feed_inventory import lock_feed_writes, duplicate_feed_sale
    if lock:
        lock_feed_writes(db, ctx.dairy.id)
    sale = db.query(FeedSale).filter_by(id=sale_id, dairy_id=ctx.dairy.id).with_for_update().first()
    if sale is None:
        raise HTTPException(404, 'Feed sale not found')
    _assert_no_pending_feed_correction(db,ctx.dairy.id,sale.id)
    _must_be_editable(db, ctx.dairy.id, sale.sale_date)
    if sale.voided_at is not None:
        raise HTTPException(409, 'This feed sale has already been voided')
    if sale.payment_mode != 'BILL' and not (sale.received_amount is not None and sale.payment_mode in ('CASH','RECEIVED') and ctx.membership.role == 'OWNER' and len(sale.items)==1):
        raise HTTPException(409, 'Paid receipt: record a confirmed refund and enter the corrected sale')
    item = db.query(FeedSaleItem).filter_by(
        id=item_id, sale_id=sale.id, dairy_id=ctx.dairy.id).with_for_update().first()
    if item is None:
        raise HTTPException(404, 'Feed sale line not found')
    if (sale.customer_id != body.expected_farmer_id or
        sale.total_amount != body.expected_sale_total or
        item.product_id != body.expected_product_id or
        item.quantity != body.expected_quantity or item.selling_price != body.expected_price):
        raise HTTPException(409, 'Sale changed on another screen. Refresh before making a correction')
    old_farmer = db.query(Customer).filter_by(id=sale.customer_id, dairy_id=ctx.dairy.id).first()
    new_farmer = db.query(Customer).filter_by(
        id=body.farmer_id, dairy_id=ctx.dairy.id, active=True).first()
    if old_farmer is None or new_farmer is None:
        raise HTTPException(422, 'Choose a registered, active farmer in this dairy')
    # Product locks acquired in stable order for concurrent stock corrections.
    products = {p.id: p for p in db.query(FeedProduct).filter(
        FeedProduct.dairy_id == ctx.dairy.id,
        FeedProduct.id.in_(sorted({item.product_id, body.product_id})),
    ).order_by(FeedProduct.id).with_for_update().all()}
    old_product = products.get(item.product_id)
    new_product = products.get(body.product_id)
    if old_product is None or new_product is None or (old_product.id != new_product.id and not new_product.active):
        raise HTTPException(422, 'Choose an available feed product in this dairy')
    if new_product.selling_price != body.expected_catalog_price:
        raise HTTPException(409, 'Catalog selling price changed. Reload before confirming')
    if item.product_id != body.product_id and db.query(FeedSaleItem.id).filter(
        FeedSaleItem.dairy_id == ctx.dairy.id, FeedSaleItem.sale_id == sale.id,
        FeedSaleItem.product_id == body.product_id, FeedSaleItem.id != item.id).first():
        raise HTTPException(409, 'This feed product is already on the receipt; edit its existing line')
    changed_keys = ([body.product_id if x.id == item.id else x.product_id for x in sale.items]
                    if sale.customer_id != body.farmer_id else
                    [body.product_id] if item.product_id != body.product_id else [])
    if changed_keys and duplicate_feed_sale(db, ctx.dairy.id, body.farmer_id,
                                            sale.sale_date, changed_keys, exclude_sale=sale.id):
        raise HTTPException(409, 'खाद्य आधीच नोंदले आहे')
    _assert_journal_consistent(db, ctx.dairy.id, sale)
    new_price = _money(item.selling_price if preserve_price and item.product_id==body.product_id else new_product.selling_price)
    new_total = _money(body.quantity * new_price)
    old_total = _money(sale.total_amount)
    next_total = _money(old_total - item.line_total + new_total)
    old_paid, old_bill = sale.paid_amount, sale.bill_amount
    new_paid = old_paid
    if body.cash_received_amount is not None:
        if (ctx.membership.role != 'OWNER' or sale.received_amount is None or
            sale.payment_mode == 'UPI' or len(sale.items) != 1):
            raise HTTPException(409, 'Use the original receipt workflow for this payment')
        if body.expected_received_amount != old_paid:
            raise HTTPException(409, 'Receipt payment changed on another screen')
        new_paid = _money(body.cash_received_amount)
    elif old_paid and body.expected_received_amount != old_paid:
        raise HTTPException(409, 'Confirm the current paid amount in the Edit sheet')
    if new_paid > next_total:
        raise HTTPException(422, 'Cash received cannot exceed corrected sale total')
    next_bill = next_total - new_paid
    if (sale.customer_id == body.farmer_id and item.product_id == body.product_id and
        item.quantity == body.quantity and item.selling_price == new_price and old_paid == new_paid):
        return {'changed': False, 'row': _feed_row(sale, item, old_farmer, old_product, True)}
    old_info = {'farmer_id': old_farmer.id, 'farmer': old_farmer.name,
                'product_id': old_product.id, 'product': old_product.product_name,
                'quantity': str(item.quantity), 'price': str(item.selling_price),
                'line_total': str(item.line_total), 'sale_total': str(old_total), 'received_amount':str(old_paid), 'bill_amount':str(old_bill)}
    # Both changes to stock happen within this transaction; insufficient stock
    # blocks the *whole* request, including reassignment and farmer notifications.
    if old_product.id == new_product.id:
        stock_after = _litres(old_product.stock_quantity + item.quantity - body.quantity)
        if stock_after < 0:
            raise HTTPException(409, f'Insufficient {new_product.product_name} stock ({old_product.stock_quantity} {old_product.unit})')
        delta = _litres(item.quantity - body.quantity)
        if delta:
            old_product.stock_quantity = stock_after
            db.add(StockMovement(dairy_id=ctx.dairy.id, product_id=old_product.id,
                                 movement_type='adjustment', quantity_delta=delta,
                                 unit_cost=item.purchase_cost, reference_type='feed_sale_item',
                                 reference_id=item.id, reason='sale_correction', created_by=ctx.user.id))
    else:
        if new_product.stock_quantity < body.quantity:
            raise HTTPException(409, f'Insufficient stock for {new_product.product_name} ({new_product.stock_quantity} {new_product.unit})')
        old_product.stock_quantity = _litres(old_product.stock_quantity + item.quantity)
        new_product.stock_quantity = _litres(new_product.stock_quantity - body.quantity)
        db.add(StockMovement(dairy_id=ctx.dairy.id, product_id=old_product.id,
                             movement_type='adjustment', quantity_delta=_litres(item.quantity),
                             unit_cost=item.purchase_cost, reference_type='feed_sale_item',
                             reference_id=item.id, reason='sale_correction', created_by=ctx.user.id))
        db.add(StockMovement(dairy_id=ctx.dairy.id, product_id=new_product.id,
                             movement_type='adjustment', quantity_delta=-_litres(body.quantity),
                             unit_cost=new_product.average_cost, reference_type='feed_sale_item',
                             reference_id=item.id, reason='sale_correction', created_by=ctx.user.id))
    item.product_id = new_product.id
    item.quantity = body.quantity
    item.selling_price = new_price
    item.purchase_cost = new_product.average_cost if old_product.id != new_product.id else item.purchase_cost
    item.line_total = new_total
    sale.customer_id = new_farmer.id
    sale.total_amount = next_total
    if sale.received_amount is not None:
        sale.received_amount = new_paid
        sale.payment_mode = ('CASH' if sale.payment_mode == 'CASH' else 'RECEIVED') if new_paid else 'BILL'
    if old_farmer.id != new_farmer.id:
        # Entire receipt transfers; every line belongs to its new beneficiary.
        _feed_post(db, ctx, sale, old_farmer.id, old_bill,
                   f'Sale #{sale.id} reassigned from {old_farmer.code} to {new_farmer.code}')
        _feed_post(db, ctx, sale, new_farmer.id, -next_bill,
                   f'Sale #{sale.id} assigned to {new_farmer.code}')
    else:
        _feed_post(db, ctx, sale, new_farmer.id, old_bill - next_bill,
                   f'Sale #{sale.id} product/quantity correction')
    db.flush()
    all_items = db.query(FeedSaleItem).filter_by(dairy_id=ctx.dairy.id, sale_id=sale.id).order_by(FeedSaleItem.id).all()
    all_products = {p.id: p for p in db.query(FeedProduct).filter(
        FeedProduct.dairy_id == ctx.dairy.id,
        FeedProduct.id.in_([x.product_id for x in all_items])).all()}
    details = _feed_summary(sale, all_items, all_products)
    reason = body.reason.strip()
    if sale.notice_state == 'SENT' and notify_changes:
        if old_farmer.id != new_farmer.id:
            _feed_notice(db, ctx, old_farmer.id, sale.id,
                f'पशुखाद्य विक्री #{sale.id} दुरुस्ती | दिनांक {sale.sale_date}. '
                f'चुकीने तुमच्या नावावर असलेली विक्री काढली. आधीची बिल कपात ₹{old_bill} '
                f'तुमच्या खात्यात परत जमा झाली; या विक्रीवरील आता देय ₹0. '
                f'पूर्वी: {old_info["product"]} {old_info["quantity"]} {old_product.unit}. कारण: {reason}')
            _feed_notice(db, ctx, new_farmer.id, sale.id,
                f'पशुखाद्य विक्री #{sale.id} तुमच्या नावावर नोंदली | दिनांक {sale.sale_date}. '
                f'पशुखाद्य: {details}. {feed_payment_description(sale)}. कारण: {reason}')
        else:
            _feed_notice(db, ctx, new_farmer.id, sale.id,
                f'पशुखाद्य विक्री #{sale.id} दुरुस्त | दिनांक {sale.sale_date}. '
                f'आधी: {old_info["product"]} {old_info["quantity"]} {old_product.unit} × ₹{old_info["price"]} '
                f'= ₹{old_info["line_total"]}; आधीचे एकूण देय ₹{old_total}. '
                f'आता: {details}. {feed_payment_description(sale)}. कारण: {reason}')
    record_audit(db, ctx.dairy.id, ctx.user.id, 'term_feed_reassigned_or_revised',
                 'feed_sale', sale.id, {'item_id': item.id, 'before': old_info,
                 'after': {'farmer_id': new_farmer.id, 'product_id': new_product.id,
                           'quantity': str(item.quantity), 'price': str(item.selling_price),
                           'line_total': str(item.line_total), 'sale_total': str(next_total), 'received_amount':str(new_paid), 'bill_amount':str(next_bill)},
                 'reason': reason, 'notified_farmers': sorted({old_farmer.id, new_farmer.id}) if sale.notice_state=='SENT' and notify_changes else []})
    if commit:
        db.commit()
    return {'changed': True, 'farmer_notified': sale.notice_state=='SENT' and notify_changes,
            'affected_farmer_ids': sorted({old_farmer.id, new_farmer.id}),
            'row': _feed_row(sale, item, new_farmer, new_product, True)}


# One transaction for the entire sheet; correction messages are durable, but
# remain unsent until the owner explicitly presses Send all.
V529_PENDING = 'term_feed_correction_pending_v529'
V529_SENT = 'term_feed_correction_sent_v529'
V529_BATCH = 'term_feed_bulk_v529'


class FeedBatchLine(FeedReassignIn):
    sale_id: int = Field(gt=0)
    item_id: int = Field(gt=0)
    reason: str = 'Bulk history correction'


class FeedBatchIn(BaseModel):
    request_id: str = Field(min_length=16,max_length=100)
    changes: list[FeedBatchLine] = Field(min_length=1,max_length=500)


class FeedCorrectionSendIn(BaseModel):
    event_ids: list[int] = Field(min_length=1,max_length=500)


def _pending_feed_corrections(db,did,sale_id=None):
    sent = db.query(AuditLog.entity_id).filter_by(dairy_id=did, action=V529_SENT)
    # entity_id is a string; pending event IDs are integer primary keys.
    from sqlalchemy import cast, String
    query = db.query(AuditLog).filter_by(dairy_id=did, action=V529_PENDING).filter(
        ~cast(AuditLog.id,String).in_(sent))
    if sale_id is not None:
        query=query.filter_by(entity_id=str(sale_id))
    return query.order_by(AuditLog.id).all()


def _assert_no_pending_feed_correction(db,did,sale_id):
    if _pending_feed_corrections(db,did,sale_id):
        raise HTTPException(409,'Send the saved correction messages before editing this receipt again')


def _correction_result(events):
    return {'event_ids':[e.id for e in events],'sale_ids':list(dict.fromkeys(int(e.entity_id) for e in events)),
        'farmer_count':len({n['farmer_id'] for e in events for n in e.details['notices']}),
        'message_count':sum(len(e.details['notices']) for e in events)}


@router.get('/feed/correction-messages')
def pending_feed_corrections(ctx: OwnerDep,db: Session=Depends(get_db)):
    return _correction_result(_pending_feed_corrections(db,ctx.dairy.id))


@router.post('/feed/revise-batch')
def revise_feed_batch(body: FeedBatchIn,ctx: OwnerDep,db: Session=Depends(get_db)):
    from ..services.feed_inventory import lock_feed_writes
    from hashlib import sha256
    import json
    did=ctx.dairy.id
    fingerprint=sha256(json.dumps([{k:v for k,v in x.model_dump(mode='json').items() if k not in ('expected_received_amount','cash_received_amount') or v is not None} for x in body.changes],
        sort_keys=True).encode()).hexdigest()
    try:
        lock_feed_writes(db,did)
        existing=db.query(AuditLog).filter_by(dairy_id=did,action=V529_BATCH,entity_id=body.request_id).first()
        if existing:
            if existing.details['fingerprint']!=fingerprint:
                raise HTTPException(409,'Request already used with different changes')
            result=existing.details['result']
            pending=[e for e in _pending_feed_corrections(db,did) if e.id in result['event_ids']]
            result={**result,**_correction_result(pending)}
            db.rollback()
            return result
        groups={}
        seen=set()
        # Validate all original preconditions before any line is changed.
        for line in body.changes:
            if line.item_id in seen:
                raise HTTPException(422,'Duplicate row in correction sheet')
            seen.add(line.item_id)
            sale=db.query(FeedSale).filter_by(id=line.sale_id,dairy_id=did).with_for_update().first()
            item=db.query(FeedSaleItem).filter_by(id=line.item_id,sale_id=line.sale_id,dairy_id=did).first()
            if not sale or not item:
                raise HTTPException(404,'Sale line not found')
            _assert_no_pending_feed_correction(db,did,sale.id)
            _must_be_editable(db,did,sale.sale_date)
            if sale.voided_at or (sale.payment_mode!='BILL' and not (sale.received_amount is not None and sale.payment_mode in ('CASH','RECEIVED') and len(sale.items)==1)):
                raise HTTPException(409,'Paid or voided receipts must use the original receipt workflow')
            if (sale.customer_id!=line.expected_farmer_id or sale.total_amount!=line.expected_sale_total
                or item.product_id!=line.expected_product_id or item.quantity!=line.expected_quantity
                or item.selling_price!=line.expected_price):
                raise HTTPException(409,'Sale changed elsewhere; reload before saving')
            group=groups.setdefault(sale.id,{'sale':sale,'old_farmer':sale.customer_id,
                'old_total':sale.total_amount,'old_bill':sale.bill_amount,'target':line.farmer_id,'lines':[]})
            if group['target']!=line.farmer_id:
                raise HTTPException(422,'All lines of one receipt must belong to the same farmer')
            group['lines'].append(line)
        changed=0
        events=[]
        for group in groups.values():
            sale=group['sale']
            group_changed=False
            for line in group['lines']:
                updated=line.model_copy(update={'expected_farmer_id':sale.customer_id,
                    'expected_sale_total':sale.total_amount})
                result=_revise_feed_sale(sale.id,line.item_id,updated,ctx,db,
                    commit=False,notify_changes=False,lock=False,preserve_price=True)
                if result['changed']:
                    changed+=1
                    group_changed=True
            if group_changed and sale.notice_state=='SENT':
                items=db.query(FeedSaleItem).filter_by(dairy_id=did,sale_id=sale.id).order_by(FeedSaleItem.id).all()
                products={p.id:p for p in db.query(FeedProduct).filter(FeedProduct.dairy_id==did,
                    FeedProduct.id.in_([i.product_id for i in items])).all()}
                notices=[]
                if group['old_farmer']!=sale.customer_id:
                    notices.append({'farmer_id':group['old_farmer'],
                        'message':f'पशुखाद्य विक्री #{sale.id} · {sale.sale_date} दुरुस्ती. चुकीची विक्री रद्द; ₹{group["old_bill"]} बिल कपात रद्द.'})
                notices.append({'farmer_id':sale.customer_id,'message':
                    f'पशुखाद्य विक्री #{sale.id} · {sale.sale_date} दुरुस्ती. {feed_payment_description(sale)}. {_feed_summary(sale,items,products)}'})
                event=record_audit(db,did,ctx.user.id,V529_PENDING,'feed_sale',sale.id,{'notices':notices})
                db.flush()
                events.append(event)
        result={'changed':changed,**_correction_result(events)}
        record_audit(db,did,ctx.user.id,V529_BATCH,'feed_bulk',body.request_id,
            {'fingerprint':fingerprint,'result':result})
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


@router.post('/feed/correction-messages/send')
def send_feed_corrections(body: FeedCorrectionSendIn,ctx: OwnerDep,db: Session=Depends(get_db)):
    from ..services.feed_inventory import lock_feed_writes
    did=ctx.dairy.id
    try:
        lock_feed_writes(db,did)
        wanted=set(body.event_ids)
        events=[e for e in _pending_feed_corrections(db,did) if e.id in wanted]
        for event in events:
            for notice in event.details['notices']:
                _feed_notice(db,ctx,notice['farmer_id'],int(event.entity_id),notice['message'])
            record_audit(db,did,ctx.user.id,V529_SENT,'feed_correction',event.id,{})
        result=_correction_result(events)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


@router.post('/feed/{sale_id}/void')
def void_feed_sale(sale_id: int, body: FeedVoidIn, ctx: OwnerDep,
                   db: Session = Depends(get_db)):
    """Void *the whole receipt*, preserving it for audit/reporting and restoring stock."""
    from ..services.feed_inventory import lock_feed_writes
    lock_feed_writes(db,ctx.dairy.id)
    sale = db.query(FeedSale).filter_by(id=sale_id, dairy_id=ctx.dairy.id).with_for_update().first()
    if sale is None:
        raise HTTPException(404, 'Feed sale not found')
    _assert_no_pending_feed_correction(db,ctx.dairy.id,sale.id)
    _must_be_editable(db, ctx.dairy.id, sale.sale_date)
    if sale.voided_at is not None:
        raise HTTPException(409, 'Sale has already been voided')
    if sale.customer_id != body.expected_farmer_id or sale.total_amount != body.expected_sale_total:
        raise HTTPException(409, 'Sale changed since it was opened; reload before voiding')
    if (body.expected_received_amount is not None or sale.received_amount is not None and sale.paid_amount) and body.expected_received_amount != sale.paid_amount:
        raise HTTPException(409, 'Payment changed since it was opened; reload before voiding')
    farmer = db.query(Customer).filter_by(id=sale.customer_id, dairy_id=ctx.dairy.id).first()
    if farmer is None:
        raise HTTPException(409, 'Original farmer record not found')
    _assert_journal_consistent(db, ctx.dairy.id, sale)
    if sale.paid_amount:
        if ctx.membership.role != 'OWNER' or not body.refund_confirmed or not body.refund_method or not body.refunded_on:
            raise HTTPException(409, 'Confirm actual refund date and method before cancelling a paid receipt')
        from ..services.feed_preferences import india_today
        if not sale.sale_date <= body.refunded_on <= india_today():
            raise HTTPException(422, 'Invalid refund date')
        sale.refunded_on = body.refunded_on
        sale.refund_method = body.refund_method
    items = db.query(FeedSaleItem).filter_by(dairy_id=ctx.dairy.id, sale_id=sale.id).order_by(
        FeedSaleItem.product_id, FeedSaleItem.id).with_for_update().all()
    if not items:
        raise HTTPException(409, 'Cannot void a receipt without its feed lines')
    products = {p.id: p for p in db.query(FeedProduct).filter(
        FeedProduct.dairy_id == ctx.dairy.id,
        FeedProduct.id.in_(sorted({x.product_id for x in items}))).order_by(FeedProduct.id).with_for_update().all()}
    if len(products) != len({x.product_id for x in items}):
        raise HTTPException(409, 'Receipt includes a missing feed product')
    details = _feed_summary(sale, items, products)
    for item in items:
        products[item.product_id].stock_quantity = _litres(
            products[item.product_id].stock_quantity + item.quantity)
        db.add(StockMovement(dairy_id=ctx.dairy.id, product_id=item.product_id,
                             movement_type='adjustment', quantity_delta=_litres(item.quantity),
                             unit_cost=item.purchase_cost, reference_type='feed_sale_item',
                             reference_id=item.id, reason='sale_void', created_by=ctx.user.id))
    _feed_post(db, ctx, sale, farmer.id, sale.bill_amount, f'Sale #{sale.id} voided: {body.reason.strip()}')
    sale.voided_at = datetime.now(timezone.utc)
    sale.voided_by = ctx.user.id
    sale.void_reason = body.reason.strip()
    if sale.notice_state == 'SENT':
        _feed_notice(db, ctx, farmer.id, sale.id,
            f'पशुखाद्य विक्री #{sale.id} पूर्णपणे रद्द झाली | दिनांक {sale.sale_date}. '
            f'रद्द झालेले पशुखाद्य: {details}. ' +
            (f'₹{sale.bill_amount} ची कपात रद्द.' +
             (f' ₹{sale.paid_amount} परत दिले ({sale.refund_method}, {sale.refunded_on}).' if sale.paid_amount else '')) +
            f' देय ₹0. कारण: {sale.void_reason}' , kind='FEED_VOIDED')
    record_audit(db, ctx.dairy.id, ctx.user.id, 'term_feed_sale_voided',
                 'feed_sale', sale.id, {'date': str(sale.sale_date),
                 'farmer_id': farmer.id, 'total': str(sale.total_amount), **payment_payload(sale),
                 'items': [{'product_id': i.product_id, 'quantity': str(i.quantity),
                            'line_total': str(i.line_total)} for i in items],
                 'reason': sale.void_reason, 'stock_restored': True, 'refund_method':sale.refund_method, 'refunded_on':str(sale.refunded_on) if sale.refunded_on else None})
    db.commit()
    return {'changed': True, 'voided': True, 'sale_id': sale.id,
            'farmer_notified': sale.notice_state=='SENT', 'amount_reversed': str(sale.total_amount)}


@router.get('/warnings')
def term_warnings(ctx: OwnerManagerDep, start: date, end: date, kind: str = Query(pattern='^(milk|sale|feed)$'),
                  db: Session = Depends(get_db)):
    _validate_dates(start, end)
    from ..services.term_warnings import milk_warnings, sale_warnings, feed_warnings
    warning_fn = {'milk': milk_warnings, 'sale': sale_warnings, 'feed': feed_warnings}[kind]
    rows = warning_fn(db, ctx.dairy.id, start, end)
    return {'rows': sorted(rows, key=lambda row: (row['date'], row['id']), reverse=True)}
