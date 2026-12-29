"""v486 advisory register tools. No message delivery or billing transitions."""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, func, cast, String
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..services.feed_inventory import payment_payload
from ..models import (AuditLog, BillingPeriod, CenterFarmer, Customer, DairyCenter,
    FeedSale, StockPurchase, Advance, AdvanceCashRepayment, MilkDispatch, MilkNoSupply, MilkSupplyRule, MilkSyncReceipt, RegisterMilkUndo,
    ScanBatch, ScanRow, V3MilkCollection, V3MilkQualityTest, V3MilkValuation)
from ..security import TenantContext, require_v3_roles
from ..services.audit import record_audit
from ..services.platform_remittance import india_today
from ..services.sync_receipts import lock_dairy_for_collection
from .centers import assigned_center
from .term_ledger import cancel_milk

router = APIRouter(prefix='/api/v3/register', tags=['register enhancements'])
Staff = Annotated[TenantContext, Depends(require_v3_roles('OWNER','MANAGER','COLLECTOR'))]
Manage = Annotated[TenantContext, Depends(require_v3_roles('OWNER','MANAGER'))]
Shift = Literal['morning','evening']


def _scope(db, ctx, center_id=None):
    if ctx.membership.role == 'COLLECTOR':
        center = assigned_center(db, ctx)
        if center_id is not None and center != center_id:
            raise HTTPException(403,'Collection center not assigned')
        return center
    if center_id is not None and not db.query(DairyCenter.id).filter_by(
            dairy_id=ctx.dairy.id,id=center_id).first():
        raise HTTPException(404,'Collection center not found')
    return center_id


def _farmer(db, ctx, farmer_id, center=None):
    f = db.query(Customer).filter_by(dairy_id=ctx.dairy.id,id=farmer_id).first()
    if not f:
        raise HTTPException(404,'Farmer not found')
    if center is not None and not db.query(CenterFarmer.id).filter_by(
            dairy_id=ctx.dairy.id,farmer_id=f.id,center_id=center).first():
        raise HTTPException(403,'Farmer outside assigned center')
    return f


def _day_bounds():
    zone = ZoneInfo('Asia/Kolkata')
    start = datetime.combine(india_today(),time.min,tzinfo=zone)
    return start.astimezone(timezone.utc),(start+timedelta(days=1)).astimezone(timezone.utc)


def _today_counts(db, ctx, center):
    did = ctx.dairy.id
    a,b = _day_bounds()
    milk = db.query(V3MilkCollection.id).filter(
        V3MilkCollection.dairy_id==did,V3MilkCollection.state.in_(['RECEIVED','PRICED']),
        V3MilkCollection.created_at>=a,V3MilkCollection.created_at<b)
    feed = db.query(FeedSale.id).filter(FeedSale.dairy_id==did,FeedSale.voided_at.is_(None),
        FeedSale.created_at>=a,FeedSale.created_at<b)
    # Existing sale creation audit timestamps are authoritative (including v485).
    dispatch = db.query(MilkDispatch.id).join(AuditLog,and_(
        AuditLog.dairy_id==did,AuditLog.action=='milk_sale_created',
        AuditLog.entity_type=='milk_dispatch',AuditLog.entity_id==cast(MilkDispatch.id,String)
    )).filter(MilkDispatch.dairy_id==did,MilkDispatch.voided_at.is_(None),
              AuditLog.created_at>=a,AuditLog.created_at<b)
    if center is not None:
        milk = milk.filter(V3MilkCollection.center_id==center)
        dispatch = dispatch.filter(MilkDispatch.center_id==center)
        feed = feed.join(CenterFarmer,and_(CenterFarmer.dairy_id==did,
            CenterFarmer.farmer_id==FeedSale.customer_id,CenterFarmer.center_id==center))
    if ctx.membership.role=='COLLECTOR':
        dispatch=dispatch.filter(MilkDispatch.submitted_by==ctx.user.id)
    # Optional purchases/feed/advance cannot have a meaningful roster-based
    # remaining count. Expose real review/message backlog, rather than guessing.
    pending_feed = db.query(FeedSale.id).filter(FeedSale.dairy_id==did,
        FeedSale.voided_at.is_(None),FeedSale.notice_state=='PENDING')
    pending_sales = db.query(MilkDispatch.id).filter(MilkDispatch.dairy_id==did,
        MilkDispatch.voided_at.is_(None),MilkDispatch.approval_status.in_(['PENDING','RETURNED']))
    if center is not None:
        pending_feed = pending_feed.join(CenterFarmer,and_(CenterFarmer.dairy_id==did,
            CenterFarmer.farmer_id==FeedSale.customer_id,CenterFarmer.center_id==center))
        pending_sales = pending_sales.filter(MilkDispatch.center_id==center)
    if ctx.membership.role=='COLLECTOR':
        pending_sales = pending_sales.filter(MilkDispatch.submitted_by==ctx.user.id)
    out = {'milk':milk.count(),'sales':dispatch.distinct().count(),'feed':feed.count(),
           'feed_pending':pending_feed.distinct().count(),'sales_pending':pending_sales.count()}
    if ctx.membership.role!='COLLECTOR':
        out['stock'] = db.query(StockPurchase.id).filter(StockPurchase.dairy_id==did,
            StockPurchase.voided_at.is_(None), StockPurchase.created_at>=a,StockPurchase.created_at<b).count()
        out['advance'] = db.query(Advance.id).filter(Advance.dairy_id==did,
            Advance.created_at>=a,Advance.created_at<b).count()
        out['repay'] = db.query(AdvanceCashRepayment.id).filter(AdvanceCashRepayment.dairy_id==did,
            AdvanceCashRepayment.created_at>=a,AdvanceCashRepayment.created_at<b).count()
    return out


@router.get('/pricing-cache')
def pricing_cache(ctx: Staff, db: Session=Depends(get_db)):
    from ..services.offline_pricing import make_bundle
    center = _scope(db,ctx)
    ids = db.query(Customer.id).filter_by(dairy_id=ctx.dairy.id,active=True)
    if center is not None:
        ids = ids.join(CenterFarmer, and_(CenterFarmer.dairy_id==ctx.dairy.id,
            CenterFarmer.farmer_id==Customer.id,CenterFarmer.center_id==center))
    return make_bundle(db,ctx.dairy.id,ctx.user.id,[v for (v,) in ids.distinct().limit(20001)])


@router.get('/today-counts')
def today_counts(ctx: Staff, db: Session=Depends(get_db)):
    return _today_counts(db,ctx,_scope(db,ctx))


def _expected(rule, shift):
    return rule is None or (rule.status=='ACTIVE' and getattr(rule,shift))


@router.get('/progress')
def progress(ctx: Staff, start: date, end: date, shift: Shift | None=None,
             center_id: int | None=Query(None,ge=1), farmer_id: int | None=Query(None,ge=1),
             offset: int=Query(0,ge=0), limit: int=Query(100,ge=1,le=250),
             db: Session=Depends(get_db), projection: bool=False, home_shifts: bool=False):
    if start>end or (end-start).days>34:
        raise HTTPException(422,'Choose a maximum of 35 days')
    center=_scope(db,ctx,center_id)
    if farmer_id is not None:
        _farmer(db,ctx,farmer_id,center)
    did=ctx.dairy.id
    query=db.query(Customer,CenterFarmer.center_id).join(CenterFarmer,and_(
        CenterFarmer.farmer_id==Customer.id,CenterFarmer.dairy_id==did
    )).filter(Customer.dairy_id==did,Customer.active.is_(True))
    if center is not None: query=query.filter(CenterFarmer.center_id==center)
    if farmer_id is not None: query=query.filter(Customer.id==farmer_id)
    farmers=query.order_by(Customer.code,Customer.id).all()
    ids=[f.id for f,_ in farmers]
    rules={}
    for r in db.query(MilkSupplyRule).filter(
        MilkSupplyRule.dairy_id==did,MilkSupplyRule.farmer_id.in_(ids),
        MilkSupplyRule.effective_from<=end).order_by(MilkSupplyRule.effective_from.desc()):
        rules.setdefault(r.farmer_id,[]).append(r)
    # Advisory eligibility only: never mutate customer status or financial rows.
    lookback=start-timedelta(days=5)
    v3_supply=db.query(V3MilkCollection).filter(
        V3MilkCollection.dairy_id==did,V3MilkCollection.farmer_id.in_(ids),
        V3MilkCollection.collection_date.between(lookback,end),
        V3MilkCollection.state.in_(['RECEIVED','PRICED'])).all()
    legacy_supply=db.query(ScanRow).join(ScanBatch,ScanBatch.id==ScanRow.batch_id).filter(
        ScanRow.dairy_id==did,ScanRow.customer_id.in_(ids),ScanRow.collection_date.between(lookback,end),
        ScanRow.approved.is_(True),ScanBatch.kind.in_(['milk','MILK_REGISTER'])).all()
    milk={(r.farmer_id,r.collection_date,r.shift) for r in v3_supply if r.quantity_litres>0}
    milk.update((r.customer_id,r.collection_date,r.session) for r in legacy_supply if r.quantity and r.quantity>0)
    supply_days={}
    for fid,d,sh in milk:
        supply_days.setdefault(fid,set()).add(d)
    def grace(f,day):
        created=f.created_at
        if created is None:return False
        if isinstance(created,datetime):
            created=(created if created.tzinfo else created.replace(tzinfo=timezone.utc)).astimezone(ZoneInfo('Asia/Kolkata')).date()
        return created>day-timedelta(days=5)
    def supplying(f,day):
        return grace(f,day) or any(day-timedelta(days=5)<=d<=day for d in supply_days.get(f.id,()))
    no_milk={(r.farmer_id,r.collection_date,r.shift) for r in db.query(MilkNoSupply).filter(
        MilkNoSupply.dairy_id==did,MilkNoSupply.farmer_id.in_(ids),
        MilkNoSupply.collection_date.between(start,end)).all()}
    locked=db.query(BillingPeriod.start_date,BillingPeriod.end_date).filter(
        BillingPeriod.dairy_id==did,BillingPeriod.status=='FINALIZED',
        BillingPeriod.start_date<=end,BillingPeriod.end_date>=start).all()
    missing=[]; skipped_slots=[]; completed=0; skipped=0; expected=0
    expected_slots=[]; scheduled_slots=[]; all_skipped_slots=[]; grace_farmer_ids=[]
    project=projection and start==end
    last=min(end,india_today())
    day=start
    while day<=last:
        if not any(a<=day<=b for a,b in locked):
            for sh in ([shift] if shift else ['morning','evening']):
                for f,cid in farmers:
                    rule=next((r for r in rules.get(f.id,[]) if r.effective_from<=day),None)
                    if not _expected(rule,sh):continue
                    key=(f.id,day,sh)
                    slot={'farmer_id':f.id,'name':f.name,'code':f.code,'center_id':cid,'date':day.isoformat(),'shift':sh}
                    if project:
                        scheduled_slots.append(slot)
                        if key in no_milk:all_skipped_slots.append(slot)
                        if grace(f,day):grace_farmer_ids.append(f.id)
                    if not supplying(f,day) and key not in no_milk:continue
                    expected+=1
                    if project: expected_slots.append(slot)
                    if key in milk: completed+=1
                    elif key in no_milk:
                        skipped+=1
                        skipped_slots.append({'farmer_id':f.id,'name':f.name,'code':f.code,'center_id':cid,'date':day.isoformat(),'shift':sh})
                    else: missing.append({'farmer_id':f.id,'name':f.name,'code':f.code,
                                          'center_id':cid,'date':day.isoformat(),'shift':sh})
        day+=timedelta(days=1)
    # Real persisted quantities, including received (not yet priced or messaged) milk.
    # Keep the legacy today_count contract for other consumers.
    v3=db.query(func.count(V3MilkCollection.id),func.coalesce(func.sum(V3MilkCollection.quantity_litres),0)).filter(
        V3MilkCollection.dairy_id==did,V3MilkCollection.collection_date.between(start,end),
        V3MilkCollection.state.in_(['RECEIVED','PRICED']))
    legacy=db.query(func.count(ScanRow.id),func.coalesce(func.sum(ScanRow.quantity),0)).join(ScanBatch,ScanBatch.id==ScanRow.batch_id).filter(
        ScanRow.dairy_id==did,ScanRow.collection_date.between(start,end),ScanRow.approved.is_(True),
        ScanBatch.kind.in_(['milk','MILK_REGISTER']))
    if center is not None:
        v3=v3.filter(V3MilkCollection.center_id==center)
        legacy=legacy.filter(ScanRow.customer_id.in_(db.query(CenterFarmer.farmer_id).filter_by(dairy_id=did,center_id=center)))
    if farmer_id is not None:
        v3=v3.filter(V3MilkCollection.farmer_id==farmer_id)
        legacy=legacy.filter(ScanRow.customer_id==farmer_id)
    shift_totals = None
    if home_shifts and ctx.membership.role == 'COLLECTOR' and start == end and farmer_id is None and not project:
        shift_totals = {sh: {'entries': 0, 'litres': 0.0} for sh in ('morning','evening')}
        for query, model, shift_col, quantity in ((v3,V3MilkCollection,V3MilkCollection.shift,V3MilkCollection.quantity_litres),
                                                 (legacy,ScanRow,ScanRow.session,ScanRow.quantity)):
            for sh, count, litres in query.with_entities(shift_col,func.count(model.id),func.coalesce(func.sum(quantity),0)).group_by(shift_col):
                if sh in shift_totals:
                    shift_totals[sh]['entries'] += count
                    shift_totals[sh]['litres'] += float(litres)
        for total in shift_totals.values():
            total['litres'] = round(total['litres'],3)
    if shift:
        v3=v3.filter(V3MilkCollection.shift==shift)
        legacy=legacy.filter(ScanRow.session==shift)
    v3_count,v3_litres=v3.one()
    old_count,old_litres=legacy.one()
    counts = _today_counts(db,ctx,center if ctx.membership.role=='COLLECTOR' else None)
    result={'today':india_today().isoformat(),'today_count':counts['milk'],'today_counts':counts,
            'entry_count':v3_count+old_count,'total_litres':round(float(v3_litres)+float(old_litres),3),
            'expected':expected,'completed':completed,'no_milk':skipped,
            'remaining':len(missing),'missing':missing[offset:offset+limit],
            'skipped_slots':skipped_slots[offset:offset+limit],
            'next_offset':offset+limit if offset+limit<max(len(missing),len(skipped_slots)) else None}
    if shift_totals is not None:
        result['shift_totals'] = shift_totals
    if project:
        records=[{'source':'v3','id':r.id,'farmer_id':r.farmer_id,'date':r.collection_date.isoformat(),
                  'shift':r.shift,'milk_type':r.milk_type,'center_id':r.center_id,
                  'litres':float(r.quantity_litres),'version':r.version,'request_id':r.client_request_id}
                 for r in v3.with_entities(V3MilkCollection).all()]
        records.extend({'source':'legacy','id':r.id,'farmer_id':r.customer_id,'date':r.collection_date.isoformat(),
                        'shift':r.session,'milk_type':r.milk_type,'litres':float(r.quantity or 0)}
                       for r in legacy.with_entities(ScanRow).all())
        result['projection']={'records':records,'expected_slots':expected_slots,
                              'filled_slots':[{'farmer_id':fid,'date':d.isoformat(),'shift':sh}
                                              for fid,d,sh in milk if start<=d<=end],
                              'skipped_slots':skipped_slots,
                              'scheduled_slots':scheduled_slots,
                              'grace_farmer_ids':list(set(grace_farmer_ids)),
                              'all_skipped_slots':all_skipped_slots,
                              'supply_records':[
                                  {'source':'v3','id':r.id,'farmer_id':r.farmer_id,'date':r.collection_date.isoformat(),
                                   'shift':r.shift,'milk_type':r.milk_type,'center_id':r.center_id,
                                   'litres':float(r.quantity_litres),'version':r.version,'request_id':r.client_request_id}
                                  for r in v3_supply]+[
                                  {'source':'legacy','id':r.id,'farmer_id':r.customer_id,'date':r.collection_date.isoformat(),
                                   'shift':r.session,'milk_type':r.milk_type,'litres':float(r.quantity or 0)}
                                  for r in legacy_supply]}
    return result


class SupplyIn(BaseModel):
    effective_from: date
    status: Literal['ACTIVE','PAUSED','LEFT']
    morning: bool=True
    evening: bool=True

    @model_validator(mode='after')
    def valid_schedule(self):
        if self.status=='ACTIVE' and not (self.morning or self.evening):
            raise ValueError('Select at least one expected shift')
        return self


@router.get('/supply/{farmer_id}')
def supply(farmer_id: int, ctx: Manage, db: Session=Depends(get_db)):
    _farmer(db,ctx,farmer_id)
    rules=db.query(MilkSupplyRule).filter_by(dairy_id=ctx.dairy.id,farmer_id=farmer_id).order_by(
        MilkSupplyRule.effective_from.desc()).all()
    return {'rules':[{'effective_from':str(r.effective_from),'status':r.status,
                      'morning':r.morning,'evening':r.evening} for r in rules]}


@router.put('/supply/{farmer_id}')
def set_supply(farmer_id: int, body: SupplyIn, ctx: Manage, db: Session=Depends(get_db)):
    _farmer(db,ctx,farmer_id)
    lock_dairy_for_collection(db,ctx.dairy.id)
    row=db.get(MilkSupplyRule,(ctx.dairy.id,farmer_id,body.effective_from))
    if row is None:
        row=MilkSupplyRule(dairy_id=ctx.dairy.id,farmer_id=farmer_id,effective_from=body.effective_from)
        db.add(row)
    row.status,row.morning,row.evening=body.status,body.morning,body.evening
    record_audit(db,ctx.dairy.id,ctx.user.id,'milk_supply_status','customer',farmer_id,
                 body.model_dump(mode='json'))
    db.commit()
    return {'saved':True}


class NoMilkIn(BaseModel):
    farmer_id:int=Field(gt=0)
    date:date
    shift:Shift
    marked:bool=True


@router.post('/no-milk')
def set_no_milk(body: NoMilkIn, ctx: Staff, db: Session=Depends(get_db)):
    center=_scope(db,ctx)
    _farmer(db,ctx,body.farmer_id,center)
    lock_dairy_for_collection(db,ctx.dairy.id)
    from .owner_workflow import _open_term
    _open_term(db,ctx.dairy.id,body.date)
    if body.date>india_today():raise HTTPException(422,'Future date')
    k=(ctx.dairy.id,body.farmer_id,body.date,body.shift)
    row=db.get(MilkNoSupply,k)
    if body.marked:
        if db.query(V3MilkCollection.id).filter_by(dairy_id=ctx.dairy.id,farmer_id=body.farmer_id,
                collection_date=body.date,shift=body.shift).first() or db.query(ScanRow.id).join(ScanBatch,ScanBatch.id==ScanRow.batch_id).filter(ScanRow.dairy_id==ctx.dairy.id,ScanRow.customer_id==body.farmer_id,ScanRow.collection_date==body.date,ScanRow.session==body.shift,ScanRow.approved.is_(True),ScanBatch.kind.in_(['milk','MILK_REGISTER'])).first():
            raise HTTPException(409,'Milk is already entered')
        if row is None:db.add(MilkNoSupply(dairy_id=k[0],farmer_id=k[1],collection_date=k[2],shift=k[3]))
    elif row is not None:db.delete(row)
    record_audit(db,ctx.dairy.id,ctx.user.id,'milk_no_supply','customer',body.farmer_id,
                 body.model_dump(mode='json'))
    db.commit()
    return {'saved':True}


def _snapshot(row):
    if row is None:return None
    return {column.key:(str(v) if isinstance(v,(date,datetime,Decimal)) else v)
            for column in row.__table__.columns for v in [getattr(row,column.key)]}


def _restore(model, data):
    values={}
    for col in model.__table__.columns:
        val=data.get(col.key)
        if val is not None:
            t=col.type.python_type
            if t is date:val=date.fromisoformat(val)
            elif t is datetime:val=datetime.fromisoformat(val)
            elif t is Decimal:val=Decimal(val)
        values[col.key]=val
    return model(**values)


def _delete_permission(ctx,row,center):
    if row.delivery_state=='SENT' or row.settled_bill_id is not None or row.pending_review:
        raise HTTPException(409,'Use the existing correction workflow for communicated or settled entries')
    if row.state not in ('RECEIVED','PRICED'):
        raise HTTPException(409,'Entry cannot be deleted')
    if ctx.membership.role=='COLLECTOR' and (
            row.center_id!=center or row.collector_id!=ctx.user.id or row.state!='RECEIVED'):
        raise HTTPException(403,'Only your own pending entries can be deleted')


@router.delete('/milk/{collection_id}')
def delete_pending_milk(collection_id: int, ctx: Staff, expected_version:int=Query(...,ge=1),
                        db:Session=Depends(get_db)):
    center=_scope(db,ctx)
    did=ctx.dairy.id
    lock_dairy_for_collection(db,did)
    row=db.query(V3MilkCollection).filter_by(dairy_id=did,id=collection_id).with_for_update().first()
    if row is None:raise HTTPException(404,'Entry not found')
    _delete_permission(ctx,row,center)
    if row.version!=expected_version:raise HTTPException(409,'Entry changed; refresh')
    from .owner_workflow import _open_term
    _open_term(db,did,row.collection_date)
    farmer=_farmer(db,ctx,row.farmer_id)
    q=db.query(V3MilkQualityTest).filter_by(dairy_id=did,collection_id=row.id).first()
    v=db.query(V3MilkValuation).filter_by(dairy_id=did,collection_id=row.id).first()
    old_receipt=db.get(MilkSyncReceipt,(did,row.client_request_id))
    token=str(uuid4())
    now=datetime.now(timezone.utc)
    db.query(RegisterMilkUndo).filter(RegisterMilkUndo.dairy_id==did,
        RegisterMilkUndo.expires_at<now).delete(synchronize_session=False)
    db.add(RegisterMilkUndo(token=token,dairy_id=did,actor_id=ctx.user.id,
        expires_at=now+timedelta(seconds=15),snapshot={'milk':_snapshot(row),'quality':_snapshot(q),
            'valuation':_snapshot(v),'original_receipt':_snapshot(old_receipt)}))
    # Reuse the existing financial/receipt safeguards; SENT was rejected above.
    cancel_milk(db,ctx,row,farmer,q,v,'Pending register entry deleted',commit=False)
    # Some collector CREATEs already have a receipt; mark it cancelled so a
    # lost response cannot report the deleted entry as still saved.
    db.flush()
    receipt=db.get(MilkSyncReceipt,(did,row.client_request_id))
    if receipt:receipt.result={**receipt.result,'cancelled':True,'state':'CANCELLED'}
    db.commit()
    return {'deleted':True,'undo_token':token,'undo_seconds':15}


@router.post('/milk/undo/{token}')
def undo_pending_milk(token: str,ctx:Staff,db:Session=Depends(get_db)):
    center=_scope(db,ctx);did=ctx.dairy.id
    lock_dairy_for_collection(db,did)
    ticket=db.query(RegisterMilkUndo).filter_by(token=token,dairy_id=did,
                 actor_id=ctx.user.id).with_for_update().first()
    if not ticket:raise HTTPException(404,'Undo unavailable')
    expires=ticket.expires_at
    if expires.tzinfo is None:expires=expires.replace(tzinfo=timezone.utc)
    if expires<=datetime.now(timezone.utc):raise HTTPException(409,'Undo expired; enter the record again')
    data=ticket.snapshot
    row=_restore(V3MilkCollection,data['milk'])
    _delete_permission(ctx,row,center)
    from .owner_workflow import _open_term
    _open_term(db,did,row.collection_date)
    if db.get(V3MilkCollection,row.id) or db.query(V3MilkCollection.id).filter_by(
        dairy_id=did,farmer_id=row.farmer_id,collection_date=row.collection_date,
        shift=row.shift,milk_type=row.milk_type).first():
        raise HTTPException(409,'Another entry now exists; refresh')
    try:
        # The original request identity is restored; the version advances to
        # invalidate stale review screens, while previously sent messages are untouched.
        row.version+=1
        db.add(row);db.flush()
        for model,key in ((V3MilkQualityTest,'quality'),(V3MilkValuation,'valuation')):
            if data[key]:
                db.add(_restore(model,data[key]));db.flush()
        receipt=db.get(MilkSyncReceipt,(did,row.client_request_id))
        if data['original_receipt']:
            if receipt:receipt.result={**data['original_receipt']['result'],'version':row.version}
            else:db.add(_restore(MilkSyncReceipt,data['original_receipt']))
        elif receipt and receipt.result.get('cancelled'):db.delete(receipt)
        record_audit(db,did,ctx.user.id,'register_milk_undo','v3_milk_collection',row.id,{'version':row.version})
        db.delete(ticket);db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Entry changed; refresh') from exc
    return {'restored':True,'id':row.id,'version':row.version}


@router.get('/quantity-warning')
def quantity_warning(ctx: Staff, kind: Literal['sale','feed','stock'], day: date,
                     quantity: Decimal=Query(gt=0), buyer: str=Query('',max_length=160),
                     farmer_id: int|None=Query(None,ge=1), product_id:int|None=Query(None,ge=1),
                     milk_type: Literal['cow','buffalo']='cow', db:Session=Depends(get_db)):
    """Advisory only. A high but valid quantity is never rejected here."""
    from ..models import FeedProduct, FeedSaleItem, StockPurchase
    center=_scope(db,ctx)
    did=ctx.dairy.id
    unit=None
    if kind=='sale':
        q=db.query(MilkDispatch.litres).filter(MilkDispatch.dairy_id==did,
            MilkDispatch.buyer==buyer.strip(),MilkDispatch.milk_type==milk_type,
            MilkDispatch.dispatch_date<day,MilkDispatch.voided_at.is_(None))
        if center is not None:q=q.filter(MilkDispatch.center_id==center)
        data=q.order_by(MilkDispatch.dispatch_date.desc(),MilkDispatch.id.desc()).limit(5).all()
    else:
        product=db.query(FeedProduct).filter_by(dairy_id=did,id=product_id).first()
        if not product:raise HTTPException(404,'Feed product not found')
        unit=product.unit
        if kind=='feed':
            if not farmer_id:raise HTTPException(422,'Select a farmer')
            _farmer(db,ctx,farmer_id,center)
            data=db.query(FeedSaleItem.quantity).join(FeedSale,FeedSale.id==FeedSaleItem.sale_id).filter(
                FeedSale.dairy_id==did,FeedSaleItem.dairy_id==did,FeedSale.customer_id==farmer_id,
                FeedSaleItem.product_id==product_id,FeedSale.sale_date<day,FeedSale.voided_at.is_(None)
                ).order_by(FeedSale.sale_date.desc(),FeedSale.id.desc()).limit(5).all()
        else:
            if center is not None:raise HTTPException(403,'Stock access restricted')
            data=db.query(StockPurchase.quantity).filter(StockPurchase.dairy_id==did,
                StockPurchase.product_id==product_id,StockPurchase.purchase_date<day
                ).order_by(StockPurchase.purchase_date.desc(),StockPurchase.id.desc()).limit(5).all()
    nums=sorted(v for (v,) in data if v and v>0)
    baseline=nums[len(nums)//2] if nums else None
    warning=bool(baseline is not None and (quantity>=baseline*3 and quantity-baseline>=5))
    if kind=='feed' and unit=='BAG' and quantity>=100:warning=True
    return {'warning':warning,'baseline':str(baseline) if baseline is not None else None}


class CollectorQuote(BaseModel):
    farmer_id:int=Field(gt=0)
    collection_date:date
    milk_type:Literal['cow','buffalo']
    quantity:Decimal=Field(gt=0)
    fat:Decimal=Field(gt=0,le=15)
    snf:Decimal=Field(gt=0,le=20)


@router.post('/collector-preview')
def collector_preview(body:CollectorQuote,ctx:Staff,db:Session=Depends(get_db)):
    from types import SimpleNamespace
    from ..services.rate_charts import RateChartService, RateChartError
    from ..services.bakshis import quote
    _farmer(db,ctx,body.farmer_id,_scope(db,ctx))
    service=RateChartService(db,ctx.dairy.id,ctx.user.id)
    try:
        chart=service.get_active_chart(body.milk_type,body.collection_date)
        rate,_=service.calculate(chart,body.quantity,body.fat,body.snf)
        rate,amount,_=quote(db,SimpleNamespace(dairy_id=ctx.dairy.id,farmer_id=body.farmer_id,
            milk_type=body.milk_type,collection_date=body.collection_date),rate,body.quantity)
    except RateChartError as exc:raise HTTPException(422,str(exc)) from exc
    return {'rate_per_litre':str(rate),'amount':str(amount)}


class FeedCancelRequest(BaseModel):
    reason:str=Field(default='Wrong entry',min_length=3,max_length=200)


@router.post('/feed/{sale_id}/cancel-request')
def ask_feed_cancel(sale_id:int,body:FeedCancelRequest,ctx:Staff,db:Session=Depends(get_db)):
    center=_scope(db,ctx)
    sale=db.query(FeedSale).filter_by(dairy_id=ctx.dairy.id,id=sale_id).with_for_update().first()
    if not sale or sale.voided_at is not None:raise HTTPException(404,'Sale not found')
    _farmer(db,ctx,sale.customer_id,center)
    if ctx.membership.role=='COLLECTOR' and sale.created_by!=ctx.user.id:
        raise HTTPException(403,'Only your own sale can be requested for cancellation')
    from .owner_workflow import _open_term
    _open_term(db,ctx.dairy.id,sale.sale_date)
    prior=db.query(AuditLog.id).filter_by(dairy_id=ctx.dairy.id,
        action='feed_cancel_requested',entity_type='feed_sale',entity_id=str(sale_id)).first()
    if not prior:
        record_audit(db,ctx.dairy.id,ctx.user.id,'feed_cancel_requested','feed_sale',sale_id,
            {'reason':body.reason,'sale_date':str(sale.sale_date)})
        db.commit()
    return {'requested':True}


@router.get('/feed/cancel-requests')
def feed_cancel_requests(ctx:Manage,db:Session=Depends(get_db)):
    rows=db.query(FeedSale.id).join(AuditLog,and_(AuditLog.dairy_id==ctx.dairy.id,
        AuditLog.action=='feed_cancel_requested',AuditLog.entity_type=='feed_sale',
        AuditLog.entity_id==cast(FeedSale.id,String))).filter(FeedSale.dairy_id==ctx.dairy.id,
        FeedSale.voided_at.is_(None)).distinct().all()
    return {'sale_ids':[r[0] for r in rows]}

@router.get('/locked')
def register_locked(ctx:Staff,start:date,end:date,db:Session=Depends(get_db)):
    _scope(db,ctx)
    if start>end or (end-start).days>34:raise HTTPException(422,'Choose up to 35 days')
    periods=db.query(BillingPeriod.start_date,BillingPeriod.end_date).filter(
        BillingPeriod.dairy_id==ctx.dairy.id,BillingPeriod.status=='FINALIZED',
        BillingPeriod.end_date>=start,BillingPeriod.start_date<=end).all()
    return {'periods':[{'start':str(a),'end':str(b)} for a,b in periods]}


# v487: feed receipts are saved independently of farmer messages.
class FeedNoticeSelection(BaseModel):
    start: date
    end: date
    farmer_id: int | None = Field(default=None, gt=0)
    sale_id: int | None = Field(default=None, gt=0)


def _feed_period(db, ctx, start, end, farmer_id=None, all_history=False):
    if all_history:
        if farmer_id is None:raise HTTPException(422,"Select a farmer")
        start=date(1900,1,1)
    if start > end or (not all_history and (end-start).days > 34) or end > india_today():
        raise HTTPException(422, 'Choose a past or current range of 1–35 days')
    center = _scope(db, ctx)
    query = db.query(FeedSale).filter(FeedSale.dairy_id==ctx.dairy.id,
                                      FeedSale.sale_date.between(start,end))
    if center is not None:
        query = query.filter(FeedSale.customer_id.in_(
            db.query(CenterFarmer.farmer_id).filter_by(
                dairy_id=ctx.dairy.id,center_id=center)))
    if farmer_id is not None:
        _farmer(db,ctx,farmer_id,center)
        query = query.filter(FeedSale.customer_id==farmer_id)
    return query


@router.get('/feed/day-entries')
def feed_day_entries(ctx: Staff, day: date, db: Session = Depends(get_db)):
    sales = _feed_period(db, ctx, day, day).filter(FeedSale.voided_at.is_(None)).with_entities(FeedSale.id).subquery()
    rows = db.query(FeedSale, FeedSaleItem).join(
        FeedSaleItem, FeedSaleItem.sale_id == FeedSale.id).filter(
        FeedSale.dairy_id == ctx.dairy.id, FeedSaleItem.dairy_id == ctx.dairy.id,
        FeedSale.id.in_(db.query(sales.c.id))).order_by(FeedSale.id).all()
    return {"rows": [{"farmer_id": sale.customer_id, "product_id": item.product_id,
                      "quantity": str(item.quantity), "rate": str(item.selling_price),
                      "amount": str(item.line_total), "request_id": sale.idempotency_key,
                      "sale_id": sale.id, "payment_mode": sale.payment_mode, **payment_payload(sale)}
                     for sale, item in rows]}


@router.post('/feed/send')
def send_feed_receipts(body:FeedNoticeSelection,
                       ctx:Annotated[TenantContext,Depends(require_v3_roles('OWNER'))],
                       db:Session=Depends(get_db)):
    if ctx.membership.role!='OWNER':raise HTTPException(403,'Owner role required')
    query=_feed_period(db,ctx,body.start,body.end,body.farmer_id)
    if body.sale_id is not None:
        query=query.filter(FeedSale.id==body.sale_id)
    return _send_pending_feed(db,ctx,query)


def _send_pending_feed(db,ctx,query):
    from ..services.feed_notifications import notify_feed, feed_payment_description
    # Lock receipt rows in a stable order. Same transaction changes the state
    # and creates the durable outbox; subsequent retries cannot send again.
    rows=query.filter(FeedSale.notice_state=='PENDING',FeedSale.voided_at.is_(None)).order_by(
        FeedSale.id).with_for_update().all()
    sent=0
    for sale in rows:
        claimed=db.query(FeedSale).filter_by(id=sale.id,dairy_id=ctx.dairy.id,notice_state='PENDING',voided_at=None).update(
            {FeedSale.notice_state:'SENT'},synchronize_session=False)
        if not claimed:continue
        sent+=1
        summary=', '.join(f'{item.product.product_name} {item.quantity} {item.product.unit}'
                           for item in sale.items)
        notify_feed(db,ctx,sale.customer_id,sale.id,'FEED_SALE','पशुखाद्य विक्री नोंदली',
                    f'{sale.sale_date} | {feed_payment_description(sale)} | पशुखाद्य: {summary}')
        record_audit(db,ctx.dairy.id,ctx.user.id,'feed_receipt_sent','feed_sale',sale.id,
                     {'sale_date':str(sale.sale_date)})
    db.commit()
    return {'sent':sent}



# Pending receipts span terms (including old unsent receipts). Review is
# owner-only, independent of the filtered sales ledger and read-only collector history.
FeedOwner = Annotated[TenantContext,Depends(require_v3_roles('OWNER'))]


@router.get('/feed/pending')
def pending_feed_receipts(ctx:FeedOwner, limit:int=Query(80,ge=1,le=100),
                          offset:int=Query(0,ge=0,le=10000),db:Session=Depends(get_db)):
    if ctx.membership.role!='OWNER':
        raise HTTPException(403,'Owner role required')
    from sqlalchemy.orm import selectinload
    from ..models import FeedSaleItem
    query=db.query(FeedSale).filter_by(dairy_id=ctx.dairy.id,notice_state='PENDING',voided_at=None)
    count,total=query.with_entities(func.count(FeedSale.id),func.coalesce(func.sum(FeedSale.total_amount),0)).one()
    sales=query.options(selectinload(FeedSale.customer),selectinload(FeedSale.items).selectinload(FeedSaleItem.product)).order_by(
        FeedSale.sale_date,FeedSale.id).offset(offset).limit(limit+1).all()
    locked=db.query(BillingPeriod.start_date,BillingPeriod.end_date).filter_by(dairy_id=ctx.dairy.id,status='FINALIZED').all()
    return {'count':count,'total':str(total),'next_offset':offset+limit if len(sales)>limit else None,
            'rows':[{'sale_id':r.id,'item_id':r.items[0].id if r.items else None,
                     'farmer_id':r.customer_id,'code':r.customer.code,'name':r.customer.name,
                     'date':str(r.sale_date),'sale_total':str(r.total_amount),'payment_mode':r.payment_mode, **payment_payload(r),
                     'editable':not any(a<=r.sale_date<=b for a,b in locked),'notice_state':r.notice_state,
                     'items':[{'product':i.product.product_name,'quantity':str(i.quantity),'unit':i.product.unit,
                               'price':str(i.selling_price),'amount':str(i.line_total)} for i in r.items]}
                    for r in sales[:limit]]}


class FeedPendingSelection(BaseModel):
    sale_ids: list[int] = Field(min_length=1,max_length=100)


@router.post('/feed/pending/send')
def send_pending_feed_receipts(body:FeedPendingSelection,ctx:FeedOwner,db:Session=Depends(get_db)):
    if ctx.membership.role!='OWNER':
        raise HTTPException(403,'Owner role required')
    # Explicit IDs restrict bulk approval to the receipts actually displayed.
    query=db.query(FeedSale).filter(FeedSale.dairy_id==ctx.dairy.id,FeedSale.id.in_(body.sale_ids))
    return _send_pending_feed(db,ctx,query)


@router.get('/feed/{sale_id}/status')
def feed_receipt_status(sale_id:int,ctx:Staff,db:Session=Depends(get_db)):
    center=_scope(db,ctx)
    sale=db.query(FeedSale).filter_by(dairy_id=ctx.dairy.id,id=sale_id).first()
    if sale is None:raise HTTPException(404,'Sale not found')
    _farmer(db,ctx,sale.customer_id,center)
    if ctx.membership.role=='COLLECTOR' and sale.created_by!=ctx.user.id:
        raise HTTPException(403,'Only your own sales can be accessed')
    return {'sale_id':sale.id,'voided':sale.voided_at is not None,
            'farmer_id':sale.customer_id,'total':str(sale.total_amount)}


@router.get('/feed/summary')
def feed_register_summary(ctx: Staff, start: date, end: date,
                          group: Literal['date', 'farmer'] = 'date',
                          q: str = Query('', max_length=80),
                          offset: int = Query(0, ge=0, le=10000),
                          limit: int = Query(100, ge=1, le=100),
                          farmer_id: int | None = None,
                          db: Session = Depends(get_db)):
    """One bounded aggregate query; collector scope is enforced by _feed_period."""
    query = _feed_period(db, ctx, start, end, farmer_id).filter(FeedSale.voided_at.is_(None))
    total, count = query.with_entities(func.coalesce(func.sum(FeedSale.total_amount), 0),
                                       func.count(FeedSale.id)).one()
    if group == 'date':
        rows = query.with_entities(FeedSale.sale_date, func.count(FeedSale.id),
                                   func.sum(FeedSale.total_amount)).group_by(FeedSale.sale_date).order_by(
                                       FeedSale.sale_date.desc()).all()
        output = [{'date': str(day), 'count': n, 'amount': str(amount)} for day, n, amount in rows]
        return {'rows': output, 'total': str(total), 'count': count, 'next_offset': None}
    query = query.join(Customer, and_(Customer.id == FeedSale.customer_id, Customer.dairy_id == ctx.dairy.id))
    if q.strip():
        from sqlalchemy import or_
        needle = '%' + q.strip().lower() + '%'
        query = query.filter(or_(func.lower(Customer.code).like(needle), func.lower(Customer.name).like(needle)))
    rows = query.with_entities(Customer.id, Customer.code, Customer.name, func.count(FeedSale.id),
                               func.sum(FeedSale.total_amount)).group_by(Customer.id, Customer.code, Customer.name).order_by(
                                   Customer.code, Customer.id).offset(offset).limit(limit + 1).all()
    output = [{'farmer_id': fid, 'code': code, 'name': name, 'count': n, 'amount': str(amount)}
              for fid, code, name, n, amount in rows[:limit]]
    return {'rows': output, 'total': str(total), 'count': count,
            'next_offset': offset + limit if len(rows) > limit else None}


@router.get('/feed/collector-history')
def collector_feed_history(ctx:Staff,start:date,end:date,farmer_id:int|None=None,
                           limit:int=Query(80,ge=1,le=100),
                           offset:int=Query(0,ge=0,le=10000),include_voided:bool=False,
                           db:Session=Depends(get_db),all_history:bool=False):
    from sqlalchemy.orm import selectinload
    from ..models import FeedSaleItem
    if ctx.membership.role!='COLLECTOR':
        raise HTTPException(403,'Collector role required')
    query=_feed_period(db,ctx,start,end,farmer_id,all_history).filter(FeedSale.created_by==ctx.user.id)
    if all_history:start=date(1900,1,1)
    if not include_voided:query=query.filter(FeedSale.voided_at.is_(None))
    count,total=query.filter(FeedSale.voided_at.is_(None)).with_entities(func.count(FeedSale.id),func.coalesce(func.sum(FeedSale.total_amount),0)).one()
    rows=query.options(selectinload(FeedSale.customer),selectinload(FeedSale.items).selectinload(
        FeedSaleItem.product)).order_by(FeedSale.sale_date.desc(),FeedSale.id.desc()).offset(offset).limit(limit+1).all()
    locked=db.query(BillingPeriod.start_date,BillingPeriod.end_date).filter(
        BillingPeriod.dairy_id==ctx.dairy.id,BillingPeriod.status=='FINALIZED',
        BillingPeriod.end_date>=start,BillingPeriod.start_date<=end).all()
    def payload(sale):
        own=sale.created_by==ctx.user.id and sale.voided_at is None and not any(
            a<=sale.sale_date<=b for a,b in locked)
        return {'id':sale.id,'farmer_id':sale.customer_id,'code':sale.customer.code,
                'name':sale.customer.name,'date':str(sale.sale_date),
                'request_id':sale.idempotency_key,'created_at':sale.created_at.isoformat(),
                'total_amount':str(sale.total_amount),'notice_state':sale.notice_state,'payment_mode':sale.payment_mode, **payment_payload(sale),
                'voided':sale.voided_at is not None,
                'can_delete':own and sale.notice_state=='PENDING' and sale.payment_mode=='BILL',
                'can_request_cancel':own and (sale.notice_state=='SENT' or sale.payment_mode!='BILL'),
                'items':[{'product_id':i.product_id,'product_name':i.product.product_name,'quantity':str(i.quantity),
                          'unit':i.product.unit,'price':str(i.selling_price)} for i in sale.items]}
    return {'rows':[payload(s) for s in rows[:limit]],
            'next_offset':offset+limit if len(rows)>limit else None,'count':count,'total':str(total)}


class DeleteFeedReceipt(BaseModel):
    expected_farmer_id:int=Field(gt=0)
    expected_sale_total:Decimal=Field(ge=0,max_digits=12,decimal_places=2)


@router.post('/feed/{sale_id}/delete-pending')
def delete_pending_feed(sale_id:int,body:DeleteFeedReceipt,ctx:Staff,db:Session=Depends(get_db)):
    from .term_ledger import FeedVoidIn, void_feed_sale
    if ctx.membership.role not in ('OWNER','COLLECTOR'):
        raise HTTPException(403,'Owner or assigned collector required')
    center=_scope(db,ctx)
    sale=db.query(FeedSale).filter_by(id=sale_id,dairy_id=ctx.dairy.id).with_for_update().first()
    if sale is None:raise HTTPException(404,'Sale not found')
    _farmer(db,ctx,sale.customer_id,center)
    if ctx.membership.role=='COLLECTOR' and sale.created_by!=ctx.user.id:
        raise HTTPException(403,'Only your own sales can be deleted')
    if sale.notice_state!='PENDING':
        raise HTTPException(409,'Receipt already sent; use the correction workflow')
    # Reuse the audited void with expected total, term locking, stock return,
    # journal reconciliation and no notification for an unsent receipt.
    return void_feed_sale(sale_id,FeedVoidIn(**body.model_dump(),reason='Wrong register entry'),ctx,db)
