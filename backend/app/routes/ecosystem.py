"""V3 ecosystem vertical slice. V3 values do NOT enter legacy settlement until phase 5.

All reads/writes are scoped by authenticated dairy membership. Farmer membership
is linked to exactly one Customer via an owner-provisioned relationship.
"""
from datetime import date, timedelta, datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, and_, or_, Integer, case
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..services.fcm_push import register_push_token, push_config
from ..services.amount_words import marathi_rupees
from .centers import assigned_center, farmer_center, require_farmer_access
from ..services.feed_inventory import payment_payload
from ..models import (
    AuditLog, Customer, CustomerBill, DairyMembership, MilkRateChart, User, BillingPeriod, CenterFarmer, DairyCenter, FarmerMasterProfile,
    V3FarmerLogin, V3MilkCollection, V3MilkQualityTest, V3MilkValuation,
    V3Notification, V3OutboxEvent,
)
from ..security import EcosystemDep, TenantContext, hash_password, require_v3_roles, validate_regular_password
from ..services.rate_charts import RateChartError, RateChartService

router = APIRouter(prefix='/api/v3', tags=['ecosystem pilot'])
OwnerOnly = Annotated[TenantContext, Depends(require_v3_roles('OWNER'))]
CollectRole = Annotated[TenantContext, Depends(require_v3_roles('OWNER', 'MANAGER', 'COLLECTOR'))]
QualityRole = Annotated[TenantContext, Depends(require_v3_roles('OWNER', 'MANAGER', 'TESTER'))]


class AccountIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: Literal['COLLECTOR', 'TESTER', 'FARMER']
    farmer_id: int | None = None
    @model_validator(mode='after')
    def validate_account(self):
        if (self.role == 'FARMER') != (self.farmer_id is not None):
            raise ValueError('farmer_id must be provided only for FARMER')
        return self


@router.post('/admin/accounts', status_code=201)
def create_account(body: AccountIn, context: OwnerOnly, db: Session = Depends(get_db)):
    """Pilot-only provisioning. Replace owner-chosen passwords with invitations/OTP before production."""
    if body.farmer_id is not None and not db.query(Customer).filter_by(
        dairy_id=context.dairy.id, id=body.farmer_id, active=True
    ).first():
        raise HTTPException(404, 'Farmer not found in this dairy')
    try:validate_regular_password(body.password)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    user = User(name=body.name.strip(), account_kind=body.role, email=body.email.strip().lower(), password_hash=hash_password(body.password))
    try:
        db.add(user)
        db.flush()
        db.add(DairyMembership(dairy_id=context.dairy.id, user_id=user.id, role=body.role))
        if body.farmer_id is not None:
            db.add(V3FarmerLogin(dairy_id=context.dairy.id, user_id=user.id, farmer_id=body.farmer_id))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'User or farmer login already exists') from exc
    return {'user_id': user.id, 'role': body.role, 'farmer_id': body.farmer_id}


def farmer_scope(context: TenantContext, db: Session, requested_farmer: int | None = None) -> int | None:
    if context.membership.role == 'FARMER':
        link = db.query(V3FarmerLogin).filter_by(
            dairy_id=context.dairy.id, user_id=context.user.id
        ).first()
        if not link:
            raise HTTPException(403, 'Farmer account has no verified link')
        if requested_farmer is not None and requested_farmer != link.farmer_id:
            raise HTTPException(403, 'Another farmer is not accessible')
        return link.farmer_id
    if requested_farmer is not None:
        require_farmer_access(db, context, requested_farmer)
    return requested_farmer


@router.get('/farmers')
def search_farmers(
    context: EcosystemDep,
    q: str = Query('', max_length=40),
    limit: int = Query(50, ge=1, le=100),
    center_id: int | None = Query(None, ge=1),
    cursor: str | None = Query(None, max_length=30),
    db: Session = Depends(get_db),
):
    if context.membership.role not in ('OWNER','MANAGER','OPERATOR','COLLECTOR','TESTER'):
        raise HTTPException(403, 'Staff role required')
    from sqlalchemy import and_
    from ..models import CenterFarmer, FarmerMasterProfile
    query = db.query(Customer, FarmerMasterProfile, CenterFarmer).outerjoin(
        FarmerMasterProfile, and_(FarmerMasterProfile.dairy_id==Customer.dairy_id,
                                  FarmerMasterProfile.farmer_id==Customer.id)).outerjoin(
        CenterFarmer, and_(CenterFarmer.dairy_id==Customer.dairy_id,
                           CenterFarmer.farmer_id==Customer.id)).filter(
        Customer.dairy_id==context.dairy.id, Customer.active.is_(True))
    # Center farmer join is already part of the base query.
    # from ..models import CenterFarmer
    if context.membership.role == 'COLLECTOR':
        own_center = assigned_center(db, context)
        if center_id is not None and center_id != own_center:
            raise HTTPException(403, 'Center not permitted')
        center_id = own_center
    if center_id is not None:
        query = query.filter(CenterFarmer.center_id == center_id)
    if cursor:
        query=query.filter(Customer.code > cursor)
    term = q.strip()
    if term:
        from sqlalchemy import or_
        if term.isascii() and term.isdigit():
            query = query.filter(Customer.code.like(f'{term}%'))
        else:
            query = query.filter(or_(Customer.code.ilike(f'{term}%'), Customer.name.ilike(f'{term}%')))
    rows = query.order_by(Customer.code).limit(limit+1).all()
    more=len(rows)>limit
    rows=rows[:limit]
    staff=context.membership.role in ('OWNER','MANAGER','TESTER','OPERATOR')
    return {'farmers': [{'id': f.id, 'code': f.code, 'name': f.name,
                         'center_id':loc.center_id if loc else None,
                         'milk_category':profile.milk_category if profile else 'COW1',
                         **({'government_farmer_id':profile.govt_farmer_id if profile else '',
                             'bachat_per_litre':str(profile.bachat_per_litre) if profile else '0'} if staff else {})
                        } for f,profile,loc in rows],
            'next_cursor':rows[-1][0].code if more else None}


@router.get('/me')
def me(context: EcosystemDep, db: Session = Depends(get_db)):
    return {
        'dairy': context.dairy.name,
        'dairy_phone': context.dairy.phone if context.membership.role == 'FARMER' else None,
        'role': context.membership.role,
        'user_id': context.user.id, 'dairy_id': context.dairy.id,
        'name': context.user.name,
        'farmer_id': farmer_scope(context, db) if context.membership.role == 'FARMER' else None,
    }


class CollectionIn(BaseModel):
    farmer_id: int = Field(gt=0)
    collection_date: date
    shift: Literal['morning', 'evening']
    milk_type: Literal['cow', 'buffalo'] = 'cow'
    quantity_litres: Decimal = Field(gt=0, max_digits=8, decimal_places=1)
    collector_fat: Decimal | None = Field(None, gt=0, le=15, max_digits=6, decimal_places=1)
    collector_snf: Decimal | None = Field(None, gt=0, le=20, max_digits=6, decimal_places=1)
    client_request_id: UUID


def collection_json(c: V3MilkCollection, quality=None, valuation=None):
    return {
        'id': c.id, 'center_id':c.center_id, 'farmer_id': c.farmer_id, 'collection_date': str(c.collection_date),
        'shift': c.shift, 'milk_type': c.milk_type, 'litres': str(c.quantity_litres),
        'status': c.state, 'delivery_state': c.delivery_state, 'version': c.version,
        'fat': str(quality.fat) if quality else None,
        'collector_fat': str(c.collector_fat) if c.collector_fat is not None else None,
        'collector_snf': str(c.collector_snf) if c.collector_snf is not None else None,
        'snf': str(quality.snf) if quality else None,
        'rate': str(valuation.rate_per_litre) if valuation else None,
        'amount': str(valuation.amount) if valuation else None,
        **({'bakshis_withheld':str(valuation.bakshis_withheld)} if valuation and valuation.bakshis_withheld else {}),
    }


def notify(db: Session, context: TenantContext, c: V3MilkCollection, kind: str, title: str, message: str):
    note = V3Notification(
        dairy_id=context.dairy.id, farmer_id=c.farmer_id, collection_id=c.id,
        kind=kind, title=title, message=message,
    )
    db.add(note)
    db.flush()
    db.add(V3OutboxEvent(dairy_id=context.dairy.id, notification_id=note.id, event_type=kind))


@router.post('/collections', status_code=201)
def record_collection(body: CollectionIn, context: CollectRole, db: Session = Depends(get_db)):
    from ..services.sync_receipts import lock_dairy_for_collection
    lock_dairy_for_collection(db,context.dairy.id)
    require_farmer_access(db, context, body.farmer_id)
    if db.query(BillingPeriod.id).filter(
        BillingPeriod.dairy_id==context.dairy.id, BillingPeriod.status=='FINALIZED',
        BillingPeriod.start_date<=body.collection_date,
        BillingPeriod.end_date>=body.collection_date).first():
        raise HTTPException(409,'This collection date is inside a finalized billing term')
    request_id = str(body.client_request_id)
    prior = db.query(V3MilkCollection).filter_by(
        dairy_id=context.dairy.id, client_request_id=request_id
    ).first()
    if prior:
        if prior.collector_id != context.user.id:
            raise HTTPException(409, 'Request ID already used by another user')
        if (prior.farmer_id, prior.collection_date, prior.shift, prior.milk_type,
            prior.quantity_litres, prior.collector_fat, prior.collector_snf) != (
            body.farmer_id, body.collection_date, body.shift, body.milk_type,
            body.quantity_litres, body.collector_fat, body.collector_snf
        ):
            raise HTTPException(409, 'Idempotency key belongs to a different payload')
        return collection_json(prior)
    from ..models import MilkSyncReceipt
    if db.get(MilkSyncReceipt,(context.dairy.id,request_id)):
        raise HTTPException(409,'Request ID already used for a correction')
    if context.membership.role in ('OWNER','MANAGER') and (body.collector_fat is None or body.collector_snf is None):
        raise HTTPException(422,'Owner milk entry requires both FAT and SNF')
    record = V3MilkCollection(
        dairy_id=context.dairy.id, center_id=farmer_center(db,context.dairy.id,body.farmer_id),
        farmer_id=body.farmer_id, collector_id=context.user.id,
        collection_date=body.collection_date, shift=body.shift, milk_type=body.milk_type,
        quantity_litres=body.quantity_litres, collector_fat=body.collector_fat,
        collector_snf=body.collector_snf, client_request_id=request_id, state='RECEIVED',
    )
    try:
        db.add(record)
        db.flush()
        if context.membership.role in ('OWNER','MANAGER'):
            from .owner_workflow import _prepare_impl, PrepareIn
            _prepare_impl(record.id,PrepareIn(expected_version=record.version,quantity_litres=record.quantity_litres,
                fat=body.collector_fat,snf=body.collector_snf),context,db,send=True,commit=False)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # A concurrent retry is safe if the winning transaction has identical content.
        existing = db.query(V3MilkCollection).filter_by(dairy_id=context.dairy.id, client_request_id=request_id).first()
        if existing and existing.collector_id==context.user.id and (existing.farmer_id, existing.collection_date, existing.shift, existing.milk_type,
                         existing.quantity_litres, existing.collector_fat, existing.collector_snf) == (
            body.farmer_id, body.collection_date, body.shift, body.milk_type,
            body.quantity_litres, body.collector_fat, body.collector_snf
        ):
            return collection_json(existing)
        raise HTTPException(409, 'A collection already exists for this farmer, shift, date and milk type') from exc
    return collection_json(record,db.query(V3MilkQualityTest).filter_by(collection_id=record.id).first(),db.query(V3MilkValuation).filter_by(collection_id=record.id).first())


class CollectionCorrectionIn(BaseModel):
    quantity_litres: Decimal = Field(gt=0, max_digits=8, decimal_places=1)
    expected_version: int = Field(ge=1)
    collector_fat: Decimal | None = Field(None, gt=0, le=15, max_digits=6, decimal_places=1)
    collector_snf: Decimal | None = Field(None, gt=0, le=20, max_digits=6, decimal_places=1)


@router.patch('/collections/{collection_id}')
def correct_unpriced_collection(collection_id:int, body:CollectionCorrectionIn,
                                context:CollectRole,db:Session=Depends(get_db)):
    """Inline correction with version checking; never change approved amounts."""
    from ..services.sync_receipts import lock_dairy_for_collection
    lock_dairy_for_collection(db,context.dairy.id)
    record=db.query(V3MilkCollection).filter_by(
        dairy_id=context.dairy.id,id=collection_id).with_for_update().first()
    if record is None: raise HTTPException(404,'Collection not found')
    require_farmer_access(db,context,record.farmer_id)
    if context.membership.role=='COLLECTOR' and record.collector_id!=context.user.id:
        raise HTTPException(409,'Entry is not owned by this collector')
    if db.query(BillingPeriod.id).filter(
        BillingPeriod.dairy_id==context.dairy.id, BillingPeriod.status=='FINALIZED',
        BillingPeriod.start_date<=record.collection_date,
        BillingPeriod.end_date>=record.collection_date).first():
        raise HTTPException(409,'This collection belongs to a finalized billing term')
    if record.state!='RECEIVED':
        raise HTTPException(409,'Quality approved; use audited financial correction workflow')
    if record.version!=body.expected_version:
        raise HTTPException(409,'Entry changed elsewhere. Refresh before editing')
    change_fat = 'collector_fat' in body.model_fields_set
    change_snf = 'collector_snf' in body.model_fields_set
    if context.membership.role in ('OWNER','MANAGER') and ((body.collector_fat if change_fat else record.collector_fat) is None or (body.collector_snf if change_snf else record.collector_snf) is None):
        raise HTTPException(422,'Owner milk correction requires both FAT and SNF')
    if (record.quantity_litres == body.quantity_litres
        and (not change_fat or record.collector_fat == body.collector_fat)
        and (not change_snf or record.collector_snf == body.collector_snf)):
        return collection_json(record,db.query(V3MilkQualityTest).filter_by(collection_id=record.id).first(),db.query(V3MilkValuation).filter_by(collection_id=record.id).first())
    from ..services.audit import record_audit
    old=str(record.quantity_litres)
    before = correction_values(record)
    record.quantity_litres=body.quantity_litres
    if change_fat: record.collector_fat=body.collector_fat
    if change_snf: record.collector_snf=body.collector_snf
    record.version+=1
    record_audit(db,context.dairy.id,context.user.id,'v3_collection_quantity_corrected',
                 'v3_milk_collection',record.id,{'from':old,'to':str(record.quantity_litres),
                                                 'version':record.version, 'before':before, 'after':correction_values(record)})
    if context.membership.role in ('OWNER','MANAGER'):
        from .owner_workflow import _prepare_impl, PrepareIn
        _prepare_impl(record.id,PrepareIn(expected_version=record.version,quantity_litres=record.quantity_litres,
            fat=record.collector_fat,snf=record.collector_snf),context,db,send=True,commit=False)
    db.commit()
    return collection_json(record,db.query(V3MilkQualityTest).filter_by(collection_id=record.id).first(),db.query(V3MilkValuation).filter_by(collection_id=record.id).first())


class QualityIn(BaseModel):
    fat: Decimal = Field(gt=0, le=15, max_digits=6, decimal_places=1)
    snf: Decimal = Field(gt=0, le=20, max_digits=6, decimal_places=1)


@router.post('/collections/{collection_id}/quality', status_code=201)
def approve_quality(collection_id: int, body: QualityIn, context: QualityRole, db: Session = Depends(get_db)):
    from ..services.sync_receipts import lock_dairy_for_collection
    lock_dairy_for_collection(db,context.dairy.id)
    collection = db.query(V3MilkCollection).filter_by(
        dairy_id=context.dairy.id, id=collection_id
    ).with_for_update().first()
    if not collection:
        raise HTTPException(404, 'Collection not found')
    if db.query(BillingPeriod.id).filter(
        BillingPeriod.dairy_id==context.dairy.id, BillingPeriod.status=='FINALIZED',
        BillingPeriod.start_date<=collection.collection_date,
        BillingPeriod.end_date>=collection.collection_date).first():
        raise HTTPException(409,'Collection belongs to a finalized billing term')
    if collection.state != 'RECEIVED':
        raise HTTPException(409, 'Quality is already confirmed; use the audited correction workflow')
    try:
        chart = RateChartService(db, context.dairy.id, context.user.id).get_active_chart(
            collection.milk_type, collection.collection_date
        )
        rate, amount = RateChartService(db, context.dairy.id, context.user.id).calculate(
            chart, collection.quantity_litres, body.fat, body.snf
        )
        from ..services.bakshis import quote
        rate, amount, bonus = quote(db, collection, rate, collection.quantity_litres)
    except RateChartError as exc:
        raise HTTPException(422, str(exc)) from exc
    test = V3MilkQualityTest(
        dairy_id=context.dairy.id, collection_id=collection.id,
        fat=body.fat, snf=body.snf, tested_by=context.user.id,
    )
    try:
        db.add(test)
        db.flush()
        valuation = V3MilkValuation(
            dairy_id=context.dairy.id, collection_id=collection.id, quality_test_id=test.id,
            rate_chart_id=chart.id, rate_per_litre=rate, amount=amount, **bonus,
        )
        db.add(valuation)
        collection.state = 'PRICED'
        collection.delivery_state = 'READY' if context.membership.role=='TESTER' else 'SENT'
        collection.version += 1
        if collection.delivery_state=='SENT':
            notify(db, context, collection, 'QUALITY_CONFIRMED', 'दुधाची गुणवत्ता तपासली',
               __import__('app.services.milk_display',fromlist=['farmer_milk_message']).farmer_milk_message(db,context.dairy.id,collection.farmer_id,collection.collection_date,collection.shift,collection.milk_type,collection.quantity_litres,body.fat,body.snf,rate,amount,valuation.bakshis_withheld,valuation.bakshis_rate))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Quality already approved') from exc
    return collection_json(collection, test, valuation)


@router.get('/day-summary')
def day_summary(
    context: EcosystemDep,
    collection_date: date = Query(default_factory=date.today),
    db: Session = Depends(get_db),
):
    if context.membership.role not in ('OWNER','MANAGER','OPERATOR','TESTER'):
        raise HTTPException(403, 'Management role required')
    from sqlalchemy import case
    totals = db.query(
        func.count(V3MilkCollection.id),
        func.coalesce(func.sum(V3MilkCollection.quantity_litres), 0),
        func.coalesce(func.sum(case((V3MilkCollection.delivery_state == 'SENT',V3MilkValuation.amount),else_=0)), 0),
        func.coalesce(func.sum(case((V3MilkCollection.state == 'RECEIVED', 1), else_=0)), 0),
    ).select_from(V3MilkCollection).outerjoin(
        V3MilkValuation, V3MilkValuation.collection_id == V3MilkCollection.id
    ).filter(
        V3MilkCollection.dairy_id == context.dairy.id,
        V3MilkCollection.collection_date == collection_date,
    ).one()
    return {'date': str(collection_date), 'collections': totals[0], 'litres': str(totals[1]),
            'confirmed_amount': str(totals[2]), 'pending_quality': totals[3]}


@router.get('/quality/pending')
def pending_quality(
    context: EcosystemDep,
    collection_date: date = Query(default_factory=date.today),
    limit: int = Query(40, ge=1, le=100),
    cursor: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
):
    if context.membership.role not in ('OWNER','MANAGER','TESTER'):
        raise HTTPException(403, 'Testing role required')
    q = db.query(V3MilkCollection).filter_by(
        dairy_id=context.dairy.id, collection_date=collection_date, state='RECEIVED'
    )
    if cursor:
        q = q.filter(V3MilkCollection.id < cursor)
    rows = q.order_by(V3MilkCollection.id.desc()).limit(limit+1).all()
    more = len(rows)>limit
    rows = rows[:limit]
    return {'rows': [collection_json(row) for row in rows],
            'next_cursor': rows[-1].id if more else None}


@router.get('/collections')
def list_collections(
    context: EcosystemDep,
    start: date = Query(default_factory=lambda: date.today() - timedelta(days=3)),
    end: date = Query(default_factory=date.today),
    farmer_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
    cursor: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
):
    if end < start or (end - start).days > 35:
        raise HTTPException(422, 'Choose at most 36 days')
    f_id = farmer_scope(context, db, farmer_id)
    if context.membership.role == 'COLLECTOR' and f_id is None:
        raise HTTPException(422, 'Collector must select a farmer')
    q = db.query(V3MilkCollection, V3MilkQualityTest, V3MilkValuation).outerjoin(
        V3MilkQualityTest, V3MilkQualityTest.collection_id == V3MilkCollection.id
    ).outerjoin(V3MilkValuation, V3MilkValuation.collection_id == V3MilkCollection.id).filter(
        V3MilkCollection.dairy_id == context.dairy.id,
        V3MilkCollection.collection_date.between(start, end),
    )
    if context.membership.role=='FARMER':
        q=q.filter(V3MilkCollection.delivery_state=='SENT')
    if f_id is not None:
        q = q.filter(V3MilkCollection.farmer_id == f_id)
    if cursor:
        q = q.filter(V3MilkCollection.id < cursor)
    rows = q.order_by(V3MilkCollection.id.desc()).limit(limit+1).all()
    more = len(rows) > limit
    rows = rows[:limit]
    result = [collection_json(c, test, valuation) for c, test, valuation in rows]
    if context.membership.role == 'COLLECTOR':
        locked_periods = db.query(BillingPeriod.start_date, BillingPeriod.end_date).filter(
            BillingPeriod.dairy_id == context.dairy.id, BillingPeriod.status == 'FINALIZED',
            BillingPeriod.start_date <= end, BillingPeriod.end_date >= start).all()
        for item, (record, _, _) in zip(result, rows):
            item['created_at'] = record.created_at.isoformat() if record.created_at else None
            item['editable'] = (record.state == 'RECEIVED' and record.collector_id == context.user.id
                                and record.delivery_state!='SENT' and not record.pending_review and record.settled_bill_id is None
                                and not any(a <= record.collection_date <= b for a, b in locked_periods))
    if context.membership.role == 'FARMER' and result:
        corrected = {r[0] for r in db.query(V3Notification.collection_id).filter(
            V3Notification.dairy_id == context.dairy.id, V3Notification.farmer_id == f_id,
            V3Notification.collection_id.in_([r['id'] for r in result]),
            V3Notification.kind.like('MILK_CORRECTED%')).distinct().all()}
        from ..services.settlements import SettlementService, cash, dec
        from ..models import FarmerMasterProfile
        service=SettlementService(db,context.dairy.id)
        profile=db.query(FarmerMasterProfile).filter_by(dairy_id=context.dairy.id,farmer_id=f_id).first()
        links={c.settled_bill_id for c,_,_ in rows if c.settled_bill_id}
        frozen={b.id:b.snapshot for b in db.query(CustomerBill).filter(
            CustomerBill.dairy_id==context.dairy.id,CustomerBill.customer_id==f_id,CustomerBill.id.in_(links)).all()} if links else {}
        # Keep historical receipts unchanged; an older bill without line-level
        # allocation data must not be reinterpreted with a current Anamat rule.
        closed=db.query(BillingPeriod.start_date,BillingPeriod.end_date).filter(
            BillingPeriod.dairy_id==context.dairy.id,BillingPeriod.status=='FINALIZED',
            BillingPeriod.end_date>=start,BillingPeriod.start_date<=end).all()
        for row,(record,_,valuation) in zip(result,rows):
            row['corrected'] = row['id'] in corrected
            if not valuation:continue
            if record.settled_bill_id:
                line=next((x for x in frozen.get(record.settled_bill_id,{}).get('milk_lines',[])
                           if x.get('v3_collection_id')==record.id),{})
                anamat=line.get('anamat_due')
            elif any(a<=record.collection_date<=b for a,b in closed):
                anamat=None
            else:
                anamat=service._anamat_for_lines(profile,[{'date':str(record.collection_date),
                    'litres':row['litres'],'milk_type':record.milk_type}],f_id)[0]
            if anamat is not None:
                row['anamat_due']=str(cash(anamat))
                row['milk_net_estimate']=str(cash(valuation.amount-dec(valuation.bakshis_withheld)-dec(anamat)))
            from ..services.bill_presentation import farmer_milk_line
            projected=farmer_milk_line(dict(row,bakshis_rate=valuation.bakshis_rate))
            row.clear();row.update(projected)
    return {'rows': result,
            'count': len(rows), 'next_cursor': rows[-1][0].id if more else None}


@router.get('/recent/{farmer_id}')
def recent(farmer_id: int, context: EcosystemDep, days: int = Query(3, ge=1, le=10), db: Session = Depends(get_db)):
    farmer_scope(context, db, farmer_id)
    to_day = date.today()
    start = to_day - timedelta(days=days - 1)
    return list_collections(context=context, start=start, end=to_day, farmer_id=farmer_id, limit=50, db=db)


class PushTokenIn(BaseModel):
    token: str = Field(min_length=40, max_length=512)


@router.get('/push/public-config')
def public_push_config():
    # Firebase web configuration and VAPID public key are public identifiers.
    return push_config()


@router.get('/push/config')
def farmer_push_config(context: EcosystemDep):
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    return push_config()


@router.get('/push/sw-config.js')
def push_worker_config_script():
    """Same-origin, uncached public Firebase configuration for service-worker startup."""
    import json
    from fastapi.responses import Response
    config = push_config()
    javascript = 'self.DAIRYAI_FIREBASE_CONFIG = ' + json.dumps(
        config['firebase'] if config['enabled'] else {}, ensure_ascii=True) + ';'
    return Response(javascript, media_type='application/javascript',
                    headers={'Cache-Control': 'no-store, max-age=0',
                             'X-Content-Type-Options': 'nosniff'})


@router.get('/push/status')
def farmer_push_status(request: Request, context: EcosystemDep, db: Session = Depends(get_db)):
    """Diagnose missing permissions, token registration and worker delivery."""
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    from ..models import DairyPushToken
    import os
    farmer_id = farmer_scope(context, db)
    config = push_config()
    tokens = db.query(func.count(DairyPushToken.id)).filter_by(
        dairy_id=context.dairy.id, farmer_id=farmer_id).scalar() or 0
    latest = (db.query(V3OutboxEvent).join(V3Notification,
              V3Notification.id == V3OutboxEvent.notification_id)
              .filter(V3Notification.dairy_id == context.dairy.id,
                      V3Notification.farmer_id == farmer_id)
              .order_by(V3OutboxEvent.id.desc()).first())
    from ..services.fcm_push import service_credentials_available
    inline_enabled = os.getenv('DAIRYAI_FCM_INLINE_DISPATCH', '0') == '1'
    task = getattr(request.app.state, 'inline_fcm_task', None)
    return {'web_configured': config['enabled'],
            'service_credentials_available': service_credentials_available(),
            'registered_devices': int(tokens),
            'last_notification_attempts': int(latest.attempts or 0) if latest else None,
            'last_notification_delivered': bool(latest.delivered_at) if latest else None,
            'delivery_mode': 'inline' if inline_enabled else 'external-worker',
            'inline_running': bool(task and not task.done()),
            'note': ('Inline delivery enabled for a single FastAPI worker. Free Render service may sleep.'
                     if inline_enabled else 'Start one separate FCM delivery worker to send queued notifications.')}


@router.get('/owner/push/status')
def owner_push_status(request:Request,context:OwnerOnly,db:Session=Depends(get_db)):
    """Dairy-scoped, secret-free operational diagnostics for the dairy owner."""
    from ..models import DairyPushToken
    from ..services.fcm_push import service_credentials_available
    import os
    task=getattr(request.app.state,'inline_fcm_task',None)
    registered=db.query(func.count(DairyPushToken.id)).filter_by(dairy_id=context.dairy.id).scalar() or 0
    queue=(db.query(func.count(V3OutboxEvent.id))
           .join(V3Notification,V3OutboxEvent.notification_id==V3Notification.id)
           .filter(V3OutboxEvent.dairy_id==context.dairy.id,
                   V3OutboxEvent.delivered_at.is_(None)).scalar() or 0)
    last_sent=(db.query(func.max(V3OutboxEvent.delivered_at))
               .filter(V3OutboxEvent.dairy_id==context.dairy.id).scalar())
    return {'web_configured':push_config()['enabled'],
            'service_credentials_available':service_credentials_available(),
            'delivery_mode':'inline' if os.getenv('DAIRYAI_FCM_INLINE_DISPATCH','0')=='1' else 'external-worker',
            'inline_running':bool(task and not task.done()),
            'registered_devices':int(registered),'pending_outbox':int(queue),
            'last_delivered_at':last_sent.isoformat() if last_sent else None}


@router.post('/push/test')
def farmer_test_push(context:EcosystemDep,db:Session=Depends(get_db)):
    """Queue at most one diagnostic notification every 3 minutes per farmer."""
    from ..models import DairyPushToken
    from ..services.fcm_push import service_credentials_available
    if context.membership.role!='FARMER':raise HTTPException(403,'Farmer role required')
    farmer_id=farmer_scope(context,db)
    if not push_config()['enabled'] or not service_credentials_available():
        raise HTTPException(503,'Firebase server setup incomplete; check Render Environment')
    has_token=db.query(DairyPushToken.id).filter_by(
        dairy_id=context.dairy.id,farmer_id=farmer_id).first()
    if not has_token:raise HTTPException(409,'Enable phone notifications first')
    recent=(db.query(V3Notification.id).filter(
        V3Notification.dairy_id==context.dairy.id,
        V3Notification.farmer_id==farmer_id,
        V3Notification.kind=='FCM_TEST',
        V3Notification.created_at>=datetime.now(timezone.utc)-timedelta(minutes=3)).first())
    if recent:raise HTTPException(429,'Test notification already requested; wait 3 minutes')
    note=V3Notification(dairy_id=context.dairy.id,farmer_id=farmer_id,
                        kind='FCM_TEST',title='DairyAI सूचना चाचणी',
                        message='Firebase चाचणी संदेश. फोनवरील सूचना यशस्वी असल्यास येथे दिसेल.')
    db.add(note);db.flush()
    db.add(V3OutboxEvent(dairy_id=context.dairy.id,notification_id=note.id,event_type='FCM_TEST'))
    db.commit()
    return {'queued':True,'notification_id':note.id,
            'message':'Test is queued. Background the app and wait for Firebase delivery.'}


@router.post('/push/token')
def farmer_push_token(body: PushTokenIn, context: EcosystemDep,
                      db: Session = Depends(get_db)):
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    farmer_id = farmer_scope(context, db)
    register_push_token(db, context.dairy.id, farmer_id, context.user.id, body.token)
    return {'registered': True}


@router.get('/notifications')
def notifications(context: EcosystemDep, limit: int = Query(40, ge=1, le=100),
                  db: Session = Depends(get_db)):
    """Only the last ten days appear in the farmer inbox; records are retained."""
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    farmer_id = farmer_scope(context, db)
    cutoff = datetime.now(timezone.utc) - timedelta(days=10)
    notes = (db.query(V3Notification)
             .filter(V3Notification.dairy_id == context.dairy.id,
                     V3Notification.farmer_id == farmer_id,
                     V3Notification.created_at >= cutoff)
             .order_by(V3Notification.created_at.desc(), V3Notification.id.desc())
             .limit(limit).all())
    # One bounded audit query for the visible inbox. No per-message database reads.
    relevant = [n for n in notes if n.collection_id is not None and
                _notice_revision(n.kind) is not None]
    audits = _correction_audits(db, context.dairy.id, farmer_id,
                                {n.collection_id for n in relevant})
    return {'notifications': [
        {'id': n.id, 'kind': n.kind, 'title': n.title, 'message': n.message,
         'collection_id': n.collection_id, 'feed_sale_id': n.feed_sale_id,
         'billing_period_id': n.billing_period_id,
         'created_at': n.created_at.isoformat() if n.created_at else None,
         'correction': _notice_correction(audits.get(n.collection_id, []), n.kind)}
        for n in notes]}


def correction_values(row, quality=None, valuation=None):
    values = collection_json(row, quality, valuation)
    return {field: values.get(field) if values.get(field) is not None else
            values.get('collector_'+field) if field in ('fat','snf') else None
            for field in ('litres','fat','snf','rate','amount')}


def _notice_revision(kind):
    for prefix in ('MILK_CORRECTED_V', 'EARNINGS_SENT_V'):
        if kind.startswith(prefix) and kind[len(prefix):].isdigit():
            return int(kind[len(prefix):])
    return None


def _correction_audits(db, dairy_id, farmer_id, ids):
    if not ids:
        return {}
    rows = db.query(AuditLog).filter(
        AuditLog.dairy_id == dairy_id,
        AuditLog.entity_type == 'v3_milk_collection',
        AuditLog.entity_id.in_([str(i) for i in ids]),
        AuditLog.action.in_(['term_milk_corrected','v3_collection_quantity_corrected','milk_rate_corrected_for_bakshis',
                             'v3_quality_prepared','v3_confirmed_and_sent','v3_earnings_queued'])
    ).order_by(AuditLog.id).all()
    # A note belongs to the farmer; additionally require current ownership before
    # exposing audit data on a possibly reassigned collection.
    allowed = {r.id for r in db.query(V3MilkCollection.id).filter(
        V3MilkCollection.dairy_id == dairy_id, V3MilkCollection.farmer_id == farmer_id,
        V3MilkCollection.id.in_(ids)).all()}
    grouped = {}
    for audit in rows:
        if int(audit.entity_id) in allowed:
            grouped.setdefault(int(audit.entity_id), []).append(audit)
    return grouped


def _notice_correction(audits, kind):
    """Read the revision that was actually sent, never the latest live row.

    A checked correction can be edited several times before approval. Compare
    the first change from SENT with the final version, not unsent intermediate
    values. Missing legacy details remain null rather than estimated.
    """
    revision = _notice_revision(kind)
    if revision is None:
        return None
    first, last, reason = None, None, None
    for audit in audits:
        d = audit.details or {}
        v = d.get('version', d.get('revision'))
        if not str(v).isdigit():
            continue
        v = int(v)
        if v > revision:
            continue
        if audit.action in ('v3_confirmed_and_sent', 'v3_earnings_queued'):
            if v < revision:
                first, last, reason = None, None, None
            continue
        before = d.get('before') or d.get('previous') or {'litres': d.get('from')}
        after = d.get('after') or d.get('new') or {'litres': d.get('to')}
        if kind.startswith('MILK_CORRECTED_V'):
            if v == revision and audit.action in ('term_milk_corrected','v3_collection_quantity_corrected','milk_rate_corrected_for_bakshis'):
                first, last, reason = before, after, d.get('reason')
                break
            continue
        # An already delivered direct correction is another boundary.
        if v < revision and d.get('farmer_notified'):
            first, last, reason = None, None, None
            continue
        if first is None and (d.get('previous_delivery_state') == 'SENT' or d.get('sent_correction')):
            first, reason = before, d.get('reason')
        if first is not None and v == revision:
            last = after
            reason = d.get('reason') or reason
    if first is None or last is None:
        return None
    from ..services.bill_presentation import farmer_milk_line
    first,last=farmer_milk_line(first),farmer_milk_line(last)
    keys = ('litres','fat','snf','rate','amount')
    return {'version': revision, 'before': {k:first.get(k) for k in keys},
            'after': {k:last.get(k) for k in keys}, 'reason':reason}


@router.get('/notifications/{notification_id}/entry')
def notification_entry(notification_id: int, context: EcosystemDep,
                       db: Session = Depends(get_db)):
    """Farmer-scoped drill-down: never trust a farmer ID supplied by the browser."""
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    farmer_id = farmer_scope(context, db)
    note = db.query(V3Notification).filter_by(
        id=notification_id, dairy_id=context.dairy.id, farmer_id=farmer_id).first()
    if not note:
        raise HTTPException(404, 'Message not found')
    if note.billing_period_id is not None:
        period = db.query(BillingPeriod).filter_by(
            id=note.billing_period_id, dairy_id=context.dairy.id, status='FINALIZED').first()
        bill = db.query(CustomerBill).filter_by(
            dairy_id=context.dairy.id, customer_id=farmer_id,
            period_id=note.billing_period_id, status='FINALIZED').first()
        if period is None or bill is None:
            raise HTTPException(404, 'Finalized bill not found')
        return {'notification_id': note.id, 'kind': note.kind,
                'bill': {'start': period.start_date.isoformat(), 'end': period.end_date.isoformat(),
                         'snapshot': _bill_snapshot_with_words(bill.snapshot)}}
    if note.feed_sale_id is not None:
        from ..models import FeedSale, FeedSaleItem
        sale = db.query(FeedSale).filter_by(id=note.feed_sale_id,
            dairy_id=context.dairy.id, customer_id=farmer_id).first()
        if sale is None:
            # A reassignment intentionally moves the sale away from this farmer.
            moved = db.query(FeedSale).filter_by(id=note.feed_sale_id,
                                                  dairy_id=context.dairy.id).first()
            if moved is not None:
                return {'notification_id': note.id, 'kind': note.kind,
                        'feed_sale': {'id': moved.id, 'reassigned': True}}
            raise HTTPException(404, 'Feed sale not found')
        items = db.query(FeedSaleItem).filter_by(dairy_id=context.dairy.id,
                                                 sale_id=sale.id).order_by(FeedSaleItem.id).all()
        return {'notification_id': note.id, 'kind': note.kind,
                'feed_sale': {'id': sale.id, 'sale_date': sale.sale_date.isoformat(),
                              'total_amount': str(sale.total_amount), 'payment_mode': sale.payment_mode, **payment_payload(sale), 'refunded_on':str(sale.refunded_on) if sale.refunded_on else None,
                              'voided': sale.voided_at is not None,
                              'items': [{'product': item.product.product_name,
                                         'quantity': str(item.quantity),
                                         'unit': item.product.unit,
                                         'line_amount': str(item.line_total)} for item in items]}}
    if note.collection_id is None:
        return {'notification_id':note.id,'kind':note.kind,'message':note.message,'cancelled':note.kind.startswith('MILK_CANCELLED')}
    row = db.query(V3MilkCollection).filter_by(
        id=note.collection_id, dairy_id=context.dairy.id, farmer_id=farmer_id).first()
    if not row:
        raise HTTPException(404, 'Collection not found')
    quality = db.query(V3MilkQualityTest).filter_by(
        dairy_id=context.dairy.id, collection_id=row.id).first()
    valuation = db.query(V3MilkValuation).filter_by(
        dairy_id=context.dairy.id, collection_id=row.id).first()
    from ..services.quantity_alerts import three_day_baselines, warning_for
    baseline = three_day_baselines(db, context.dairy.id, row.collection_date,
                                   [farmer_id], shift=row.shift).get(
        (farmer_id, row.milk_type, row.shift))
    correction = _notice_correction(
        _correction_audits(db, context.dairy.id, farmer_id, [row.id]).get(row.id, []),
        note.kind) if _notice_revision(note.kind) is not None else None
    from ..services.bill_presentation import farmer_milk_line
    shown=collection_json(row, quality, valuation)
    if valuation: shown=farmer_milk_line(dict(shown,bakshis_rate=valuation.bakshis_rate))
    return {'notification_id': note.id, 'collection': shown,
            'correction': correction,
            'quantity_warning': warning_for(baseline, row.quantity_litres),
            'edited': row.version > 1}


@router.get('/farmer/bills')
def farmer_bills(context: EcosystemDep, start: date = Query(...),
                 end: date = Query(...), db: Session = Depends(get_db)):
    """Finalized term bills only, for the authenticated farmer."""
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    if end < start or (end - start).days > 366:
        raise HTTPException(422, 'Select a valid range of at most 367 days')
    farmer_id = farmer_scope(context, db)
    return {'dairy_name': context.dairy.name, 'farmer_id': farmer_id,
            'bills': _farmer_bills_for_range(context.dairy.id, farmer_id, start, end, db)}


def _farmer_bills_for_range(dairy_id, farmer_id, start, end, db):
    from ..services.settlements import dec
    """Return only finalized snapshots wholly contained in an authorized range."""
    records = (db.query(CustomerBill, BillingPeriod)
               .join(BillingPeriod, BillingPeriod.id == CustomerBill.period_id)
               .filter(CustomerBill.dairy_id == dairy_id,
                       BillingPeriod.dairy_id == dairy_id,
                       CustomerBill.customer_id == farmer_id,
                       BillingPeriod.status == 'FINALIZED',
                       BillingPeriod.start_date >= start,
                       BillingPeriod.end_date <= end)
               .order_by(BillingPeriod.start_date.desc(), CustomerBill.id.desc()).all())
    return [{'id': b.id, 'period_id': p.id,
                       'start': p.start_date.isoformat(), 'end': p.end_date.isoformat(),
                       'milk_amount': str(b.milk_amount-dec(b.snapshot.get('bakshis_withheld'))),
                       'feed_amount': str(b.feed_amount),
                       'advance_principal': str(b.advance_principal),
                       'advance_interest': str(b.advance_interest),
                       'anamat_amount': str(b.anamat_amount),
                       'payable': str(b.payable), 'snapshot': _bill_snapshot_with_words(b.snapshot)}
                      for b, p in records]


def _bill_snapshot_with_words(snapshot):
    data = dict(snapshot or {})
    amount = data.get('final_payable', data.get('payable', 0))
    data.setdefault('payable_in_words', marathi_rupees(amount))
    from ..services.bill_presentation import farmer_bill
    return farmer_bill(data)


def _latest_farmer_bill_before(dairy_id, farmer_id, before, db):
    from ..services.settlements import dec
    record = (db.query(CustomerBill, BillingPeriod)
              .join(BillingPeriod, BillingPeriod.id == CustomerBill.period_id)
              .filter(CustomerBill.dairy_id == dairy_id,
                      BillingPeriod.dairy_id == dairy_id,
                      CustomerBill.customer_id == farmer_id,
                      BillingPeriod.status == 'FINALIZED',
                      BillingPeriod.end_date < before)
              .order_by(BillingPeriod.end_date.desc(), CustomerBill.id.desc()).first())
    if not record:
        return None
    bill, period = record
    return {'id': bill.id, 'period_id': period.id,
            'start': period.start_date.isoformat(), 'end': period.end_date.isoformat(),
            'milk_amount': str(bill.milk_amount-dec(bill.snapshot.get('bakshis_withheld'))), 'payable': str(bill.payable),
            'snapshot': _bill_snapshot_with_words(bill.snapshot)}


@router.get('/farmer/bills.pdf')
def download_farmer_bills_pdf(context:EcosystemDep,start:date=Query(...),
                              end:date=Query(...),db:Session=Depends(get_db)):
    """The logged-in farmer may download only their own finalized bills."""
    from fastapi.responses import Response
    from ..services.pdf_statements import build_farmer_bills_pdf
    result=farmer_bills(context,start,end,db)
    entries=[{'start':b['start'],'end':b['end'],'snapshot':b['snapshot']}
             for b in result['bills'] if b.get('snapshot') and b['snapshot'].get('has_activity',True)]
    if not entries:raise HTTPException(404,'No finalized farmer bills in this date range')
    dairy_name=context.dairy.name
    db.rollback()  # Release read transaction before rendering.
    try:payload=build_farmer_bills_pdf(dairy_name,entries,compact=False)
    except (ValueError,ArithmeticError) as exc:
        import logging
        logging.getLogger(__name__).exception('Farmer statement PDF generation failed')
        raise HTTPException(422,'Finalized bill data could not be exported') from exc
    return Response(payload,media_type='application/pdf',headers={
        'Content-Disposition':f'attachment; filename="DairyAI_My_Bills_{start}_{end}.pdf"',
        'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})


@router.get('/farmer/advance-request.pdf')
def farmer_advance_request_pdf(context:EcosystemDep,
                               amount:Decimal=Query(...,gt=0,le=100000000),
                               db:Session=Depends(get_db)):
    """Printable request only; does not create, approve or modify an advance."""
    from fastapi.responses import Response
    from zoneinfo import ZoneInfo
    from ..services.pdf_statements import build_advance_request_pdf
    if context.membership.role != 'FARMER':raise HTTPException(403,'Farmer role required')
    farmer_id=farmer_scope(context,db)
    customer=db.query(Customer).filter_by(id=farmer_id,dairy_id=context.dairy.id,active=True).first()
    if not customer:raise HTTPException(404,'Farmer not available')
    today=datetime.now(ZoneInfo('Asia/Kolkata')).date()
    dairy_name,customer_name,code=context.dairy.name,customer.name,customer.code
    db.rollback()
    payload=build_advance_request_pdf(dairy_name,customer_name,code,amount,today)
    return Response(payload,media_type='application/pdf',headers={
        'Content-Disposition':f'attachment; filename="DairyAI_Advance_Request_{today}.pdf"',
        'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})


@router.get('/farmer/bill-history')
def farmer_bill_history(context: EcosystemDep, db: Session = Depends(get_db)):
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    farmer_id = farmer_scope(context, db)
    return {'bills': _farmer_bills_for_range(context.dairy.id, farmer_id,
                                            date.min, date.max, db)}


@router.get('/farmer/summary')
def farmer_summary(context: EcosystemDep, start: date, end: date, db: Session = Depends(get_db)):
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    if end < start or (end-start).days > 35:
        raise HTTPException(422, 'Choose a period of at most 36 days')
    farmer_id = farmer_scope(context, db)
    aggregates = db.query(
        func.coalesce(func.sum(V3MilkCollection.quantity_litres), 0),
        func.coalesce(func.sum(V3MilkValuation.amount-func.coalesce(V3MilkValuation.bakshis_withheld,0)), 0),
        func.count(V3MilkCollection.id),
    ).select_from(V3MilkCollection).outerjoin(
        V3MilkValuation, V3MilkValuation.collection_id == V3MilkCollection.id
    ).filter(
        V3MilkCollection.dairy_id == context.dairy.id,
        V3MilkCollection.farmer_id == farmer_id,
        V3MilkCollection.delivery_state == 'SENT',
        V3MilkCollection.collection_date.between(start, end),
    ).one()
    return {'start': str(start), 'end': str(end), 'litres': str(aggregates[0]),
            'milk_earnings': str(aggregates[1]), 'collections': aggregates[2],
            'status': 'UNFINALIZED_PILOT', 'note': 'Collection earnings only; not a finalized payable bill'}


@router.get('/farmer/year-summary')
def farmer_year_summary(context: EcosystemDep, year: int = Query(..., ge=2000, le=2100),
                        db: Session = Depends(get_db)):
    from ..services.farmer_overview import annual_summary, india_today
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    today = india_today()
    if year > today.year:
        raise HTTPException(422, 'Choose a current or past year')
    return annual_summary(db, context.dairy.id, farmer_scope(context, db), year, today=today)


@router.get('/farmer/advance-history')
def farmer_advance_history(context: EcosystemDep, db: Session = Depends(get_db)):
    from ..services.farmer_overview import advance_history
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    return advance_history(db, context.dairy.id, farmer_scope(context, db))


@router.get('/farmer/rate-chart')
def farmer_rate_chart(context: EcosystemDep, db: Session = Depends(get_db)):
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    from ..services.offline_pricing import make_bundle
    return make_bundle(db,context.dairy.id,context.user.id,[farmer_scope(context,db)],farmer=True)


@router.get('/farmer/dashboard')
def farmer_dashboard(context: EcosystemDep, start: date, end: date, db: Session = Depends(get_db)):
    """One authenticated read for the farmer dashboard; reuse scoped queries."""
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer role required')
    if end < start or (end-start).days > 34:
        raise HTTPException(422, 'Choose at most 35 days')
    from .centers import farmer_self_profile
    from .finance_v39 import farmer_term_statement
    farmer_id = farmer_scope(context, db)
    finance = farmer_term_statement(context, start, end, db)
    if finance.get('status') == 'FINALIZED' and finance.get('bill'):
        finalized_bills = [{'start': start.isoformat(), 'end': end.isoformat(),
                            'snapshot': _bill_snapshot_with_words(finance['bill'])}]
    else:
        finalized_bills = _farmer_bills_for_range(context.dairy.id, farmer_id, start, end, db)
    from ..services.farmer_overview import annual_summary, advance_summary, india_today
    from ..services.rate_notices import current_benchmark
    today = india_today()
    profile = farmer_self_profile(context, db)
    from calendar import monthrange
    term_start = today.replace(day=1 if today.day <= 10 else 11 if today.day <= 20 else 21)
    term_end = today.replace(day=10 if today.day <= 10 else 20 if today.day <= 20 else monthrange(today.year, today.month)[1])
    collections = list_collections(context=context, start=start, end=end, limit=500, cursor=None, db=db)
    summary = farmer_summary(context, start, end, db)
    today_rows = ([r for r in collections['rows'] if str(r['collection_date']) == str(today)]
                  if start <= today <= end and not collections.get('next_cursor') else
                  list_collections(context=context, start=today, end=today, limit=500, cursor=None, db=db)['rows'])
    return {
        'current_term_summary': summary if (start, end) == (term_start, term_end) else farmer_summary(context, term_start, term_end, db),
        'today_rows': today_rows,
        'annual': annual_summary(db, context.dairy.id, farmer_id, today.year, today=today),
        'advance_summary': advance_summary(db, context.dairy.id, farmer_id),
        'benchmark': current_benchmark(db, context.dairy.id, farmer_id, profile['milk_category'], today),
        'collections': collections,
        'summary': summary,
        'profile': profile,
        'finance': finance,
        'finalized_bills': finalized_bills,
        'previous_finalized_bill': _latest_farmer_bill_before(
            context.dairy.id, farmer_id, start, db),
    }
