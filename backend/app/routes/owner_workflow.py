"""Keyboard-first owner milk workflow: receive -> check -> ready -> send.

Finalized terms use only priced, sent V3 milk and immutable valuation snapshots.
The outbox persists events; a separate push worker is still required.
"""
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, case, func, or_, cast, String
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    BillingPeriod, CenterFarmer, Customer, DairyCenter, FarmerMasterProfile,
    MilkRateChart, ScanBatch, ScanRow, V3MilkCollection, V3MilkQualityTest,
    V3MilkValuation, V3Notification, V3OutboxEvent,
)
from ..security import TenantContext, require_v3_roles
from ..services.audit import record_audit
from ..services.sync_receipts import QueueMetrics, lock_dairy_for_collection
from ..services.rate_charts import RateChartError, RateChartService
from .centers import farmer_center
from .ecosystem import notify
from ..services.milk_display import farmer_milk_message

router = APIRouter(prefix='/api/v3/owner/workflow', tags=['owner milk review and delivery'])
Staff = Annotated[TenantContext, Depends(require_v3_roles('OWNER', 'MANAGER', 'TESTER'))]
Manager = Annotated[TenantContext, Depends(require_v3_roles('OWNER', 'MANAGER'))]


def _center(db: Session, dairy_id: int, center_id: int | None):
    if center_id is not None and not db.query(DairyCenter.id).filter_by(
        dairy_id=dairy_id, id=center_id, active=True
    ).first():
        raise HTTPException(404, 'Collection center not found')


def _open_term(db: Session, dairy_id: int, day: date):
    frozen = db.query(BillingPeriod.id).filter(
        BillingPeriod.dairy_id == dairy_id,
        BillingPeriod.start_date <= day,
        BillingPeriod.end_date >= day,
        BillingPeriod.status == 'FINALIZED',
    ).first()
    if frozen:
        raise HTTPException(409, 'This collection belongs to a finalized term; use an adjustment workflow')


def _row(record, farmer, quality=None, valuation=None):
    from ..services.offline_pricing import frozen_basis
    return {
        'id': record.id, 'farmer_id': record.farmer_id, 'code': farmer.code,
        'name': farmer.name, 'center_id': record.center_id,
        'date': record.collection_date.isoformat(), 'shift': record.shift,
        'milk_type': record.milk_type, 'litres': str(record.quantity_litres),
        'fat': str(quality.fat) if quality else str(record.collector_fat) if record.collector_fat is not None else None,
        'snf': str(quality.snf) if quality else str(record.collector_snf) if record.collector_snf is not None else None,
        'quality_source': 'APPROVED' if quality else 'COLLECTOR_DRAFT' if record.collector_fat is not None or record.collector_snf is not None else 'MISSING',
        'pricing_basis': frozen_basis(valuation),
        'rate': str(valuation.rate_per_litre) if valuation else None,
        'amount': str(valuation.amount) if valuation else None,
        'version': record.version, 'stage': record.delivery_state,
        'state': record.state,
        **({**{k:record.pending_review[k] for k in ('litres','fat','snf','rate','amount') if k in record.pending_review},
             'pending_action':record.pending_review['action'], 'stage':'READY'} if record.pending_review else {}),
    }


@router.get('/daily-summary')
def daily_summary(ctx: Staff, collection_date: date, db: Session = Depends(get_db)):
    rows = db.query(V3MilkCollection.shift, func.sum(V3MilkCollection.quantity_litres),
                    func.sum(case((V3MilkCollection.state == 'RECEIVED', 1), else_=0))).filter(
        V3MilkCollection.dairy_id == ctx.dairy.id,
        V3MilkCollection.collection_date == collection_date,
        V3MilkCollection.state.in_(['RECEIVED', 'PRICED']),
    ).group_by(V3MilkCollection.shift).all()
    quantities = {shift: amount or Decimal('0') for shift, amount, _ in rows}
    morning = quantities.get('morning', Decimal('0'))
    evening = quantities.get('evening', Decimal('0'))
    return {'morning': str(morning), 'evening': str(evening), 'total': str(morning + evening),
            'check': sum(int(count or 0) for _, _, count in rows)}


@router.get('/centers-summary')
def center_summary(ctx: Staff, collection_date: date, shift: Literal['morning','evening'],
                   db: Session = Depends(get_db)):
    counts = db.query(
        V3MilkCollection.center_id,
        func.sum(case((V3MilkCollection.state == 'RECEIVED', 1), else_=0)).label('checking'),
        func.sum(case((and_(V3MilkCollection.state == 'PRICED',
                            V3MilkCollection.delivery_state.in_(['READY','CHECK'])), 1), else_=0)).label('ready'),
        func.sum(case((and_(V3MilkCollection.state == 'PRICED',
                            V3MilkCollection.delivery_state == 'SENT'), 1), else_=0)).label('sent'),
    ).filter(
        V3MilkCollection.dairy_id == ctx.dairy.id,
        V3MilkCollection.collection_date == collection_date,
        V3MilkCollection.shift == shift,
    ).group_by(V3MilkCollection.center_id).all()
    lookup = {cid: {'check': int(ch or 0), 'ready': int(rd or 0), 'sent': int(st or 0)}
              for cid, ch, rd, st in counts}
    centers = db.query(DairyCenter).filter_by(dairy_id=ctx.dairy.id, active=True).order_by(DairyCenter.name).all()
    return {'centers': [dict(id=c.id, name=c.name, code=c.code,
                             **lookup.get(c.id, {'check':0,'ready':0,'sent':0})) for c in centers],
            'unassigned': lookup.get(None, {'check':0,'ready':0,'sent':0})}


@router.get('/pending-days')
def pending_days(ctx: Staff, start: date | None = None, end: date | None = None,
                 db: Session = Depends(get_db)):
    c = V3MilkCollection
    query = db.query(c.collection_date, c.shift,
        func.sum(case((c.state == 'RECEIVED', 1), else_=0)),
        func.count(c.id),
        func.sum(case((or_(and_(c.state == 'PRICED', c.delivery_state.in_(['READY','CHECK'])),and_(c.pending_review.isnot(None),cast(c.pending_review,String)!='null')), 1), else_=0)))
    query = query.filter(c.dairy_id == ctx.dairy.id, or_(c.state == 'RECEIVED',
        and_(c.state == 'PRICED', c.delivery_state.in_(['READY','CHECK'])), and_(c.pending_review.isnot(None),cast(c.pending_review,String)!='null')))
    if start is not None: query = query.filter(c.collection_date >= start)
    if end is not None: query = query.filter(c.collection_date <= end)
    rows = query.group_by(c.collection_date, c.shift).order_by(c.collection_date, c.shift).all()
    return {'total_pending': sum(int(total or 0) for _, _, _, total, _ in rows),
            'days': [{'date': str(day), 'shift': shift, 'check': int(check or 0), 'ready': int(ready or 0)}
                     for day, shift, check, total, ready in rows]}


@router.get('/pending-entries')
def pending_entries(ctx: Staff, start: date | None = None, end: date | None = None,
                    cursor: int | None = Query(None, ge=1), limit: int = Query(80, ge=1, le=100),
                    db: Session = Depends(get_db), shift: Literal['morning','evening'] | None = None):
    c = V3MilkCollection
    base = db.query(c).filter(c.dairy_id == ctx.dairy.id, or_(c.state == 'RECEIVED',
        and_(c.state == 'PRICED', c.delivery_state.in_(['READY','CHECK'])), and_(c.pending_review.isnot(None),cast(c.pending_review,String)!='null')))
    if start: base = base.filter(c.collection_date >= start)
    if end: base = base.filter(c.collection_date <= end)
    if shift: base = base.filter(c.shift == shift)
    total = base.count()
    qry = base.join(Customer, and_(Customer.id == c.farmer_id, Customer.dairy_id == ctx.dairy.id)).outerjoin(
        V3MilkQualityTest, and_(V3MilkQualityTest.collection_id == c.id, V3MilkQualityTest.dairy_id == ctx.dairy.id)).outerjoin(
        V3MilkValuation, and_(V3MilkValuation.collection_id == c.id, V3MilkValuation.dairy_id == ctx.dairy.id)).outerjoin(
        DairyCenter, and_(DairyCenter.id == c.center_id, DairyCenter.dairy_id == ctx.dairy.id)).with_entities(c, Customer, V3MilkQualityTest, V3MilkValuation, DairyCenter.name)
    if cursor: qry = qry.filter(c.id < cursor)
    matched = qry.order_by(c.id.desc()).limit(limit + 1).all()
    rows = []
    service = RateChartService(db, ctx.dairy.id, ctx.user.id)
    charts = {}
    for record, farmer, quality, valuation, center_name in matched[:limit]:
        row = _row(record, farmer, quality, valuation)
        row['center_name'] = center_name or ''
        if record.state == 'RECEIVED' and row['fat'] is not None and row['snf'] is not None:
            key = (record.milk_type, record.collection_date)
            try:
                if key not in charts:
                    try: charts[key] = service.get_active_chart(*key)
                    except RateChartError as exc: charts[key] = exc
                if isinstance(charts[key], RateChartError): raise charts[key]
                rate, amount = service.calculate(charts[key], Decimal(row['litres']), Decimal(row['fat']), Decimal(row['snf']))
                from ..services.bakshis import quote
                rate, amount, _ = quote(db, record, rate, Decimal(row['litres']))
                row.update(rate=str(rate), amount=str(amount))
            except RateChartError as exc: row['price_error'] = str(exc)
        rows.append(row)
    from ..services.quantity_alerts import three_day_baselines
    for day, shift in {(record.collection_date, record.shift) for record, *_ in matched[:limit]}:
        subset = [r for r in rows if r['date'] == str(day) and r['shift'] == shift]
        bases = three_day_baselines(db, ctx.dairy.id, day, [r['farmer_id'] for r in subset], shift=shift)
        for r in subset:
            avg = bases.get((r['farmer_id'], r['milk_type'], shift))
            r['volume_baseline'] = str(avg) if avg is not None else None
    return {'rows': rows, 'total_pending': total, 'next_cursor': rows[-1]['id'] if len(matched)>limit else None}


@router.get('/register-recent')
def recent_register(ctx: Manager, collection_date: date,
                    shift: Literal['morning', 'evening'],
                    center_id: int = Query(..., ge=1),
                    db: Session = Depends(get_db)):
    """Bounded live-register rows and authoritative V3 totals for one centre/shift."""
    _center(db, ctx.dairy.id, center_id)
    query = db.query(V3MilkCollection, Customer, V3MilkQualityTest, V3MilkValuation).join(
        Customer, and_(Customer.id == V3MilkCollection.farmer_id,
                       Customer.dairy_id == ctx.dairy.id)
    ).outerjoin(V3MilkQualityTest, and_(
        V3MilkQualityTest.collection_id == V3MilkCollection.id,
        V3MilkQualityTest.dairy_id == ctx.dairy.id)
    ).outerjoin(V3MilkValuation, and_(
        V3MilkValuation.collection_id == V3MilkCollection.id,
        V3MilkValuation.dairy_id == ctx.dairy.id)
    ).filter(V3MilkCollection.dairy_id == ctx.dairy.id,
             V3MilkCollection.center_id == center_id,
             V3MilkCollection.collection_date == collection_date,
             V3MilkCollection.shift == shift,
             V3MilkCollection.state.in_(['RECEIVED', 'PRICED']))
    count, litres, priced_count, amount = query.with_entities(
        func.count(V3MilkCollection.id), func.sum(V3MilkCollection.quantity_litres),
        func.count(V3MilkValuation.id), func.sum(V3MilkValuation.amount)).one()
    rows = []
    for collection, farmer, quality, valuation in query.order_by(V3MilkCollection.id.desc()).limit(8):
        rows.append({**_row(collection, farmer, quality, valuation),
                     'request_id': collection.client_request_id})
    from ..services.quantity_alerts import three_day_baselines
    bases=three_day_baselines(db,ctx.dairy.id,collection_date,[r['farmer_id'] for r in rows],shift=shift)
    for r in rows:
        avg=bases.get((r['farmer_id'],r['milk_type'],shift))
        r['volume_baseline']=str(avg) if avg is not None else None
    return {'rows': rows, 'count': count, 'litres': str(litres or 0),
            'priced_count': priced_count, 'priced_amount': str(amount or 0)}


@router.get('/register')
def workflow_register(ctx: Staff, stage: Literal['CHECK','READY','SENT'] = 'CHECK',
                      collection_date: date | None = None,
                      shift: Literal['morning','evening'] | None = None,
                      center_id: int | None = Query(None, ge=1),
                      q: str = Query('', max_length=40),
                      cursor: int | None = Query(None, ge=1),
                      limit: int = Query(80, ge=1, le=100),
                      db: Session = Depends(get_db)):
    day = collection_date or date.today()
    _center(db, ctx.dairy.id, center_id)
    qry = db.query(V3MilkCollection, Customer, V3MilkQualityTest, V3MilkValuation).join(
        Customer, and_(Customer.id == V3MilkCollection.farmer_id,
                       Customer.dairy_id == ctx.dairy.id)
    ).outerjoin(V3MilkQualityTest, and_(
        V3MilkQualityTest.collection_id == V3MilkCollection.id,
        V3MilkQualityTest.dairy_id == ctx.dairy.id
    )).outerjoin(V3MilkValuation, and_(
        V3MilkValuation.collection_id == V3MilkCollection.id,
        V3MilkValuation.dairy_id == ctx.dairy.id
    )).filter(V3MilkCollection.dairy_id == ctx.dairy.id,
              V3MilkCollection.collection_date == day)
    if stage == 'CHECK':
        qry = qry.filter(V3MilkCollection.state == 'RECEIVED')
    else:
        qry = qry.filter(V3MilkCollection.state == 'PRICED',
                         V3MilkCollection.delivery_state.in_(['READY','CHECK']) if stage == 'READY'
                         else V3MilkCollection.delivery_state == stage)
    if center_id is not None: qry = qry.filter(V3MilkCollection.center_id == center_id)
    if shift: qry = qry.filter(V3MilkCollection.shift == shift)
    term = q.strip()
    if term:
        if term.isascii() and term.isdigit():
            # Roll codes usually start with digits; avoid case-insensitive casts.
            qry = qry.filter(Customer.code.like(term + '%'))
        else:
            qry = qry.filter(or_(Customer.code.ilike(term + '%'),
                                 Customer.name.ilike(term + '%')))
    if cursor is not None: qry = qry.filter(V3MilkCollection.id < cursor)
    matched = qry.order_by(V3MilkCollection.id.desc()).limit(limit + 1).all()
    has_more = len(matched) > limit
    matched = matched[:limit]
    rows = [_row(*pair) for pair in matched]
    if stage == 'CHECK':
        # Preview amounts are calculated by the SAME rate service as approval.
        # These are estimates only: no quality approval, ledger or notification.
        rate_service = RateChartService(db, ctx.dairy.id, ctx.user.id)
        charts={}
        for row in rows:
            if row['fat'] is None or row['snf'] is None:
                row['price_error'] = 'FAT and SNF are required'
                continue
            try:
                key=(row['milk_type'],day)
                if key not in charts:
                    charts[key]=rate_service.get_active_chart(*key)
                rate,amount=rate_service.calculate(charts[key],Decimal(row['litres']),
                                                    Decimal(row['fat']),Decimal(row['snf']))
                row['rate']=str(rate);row['amount']=str(amount);row['price_error']=None
            except RateChartError as exc:
                row['price_error']=str(exc)
    from ..services.quantity_alerts import three_day_baselines, warning_for
    baselines = three_day_baselines(db, ctx.dairy.id, day, [r['farmer_id'] for r in rows], shift=shift)
    for row in rows:
        average = baselines.get((row['farmer_id'], row['milk_type'], row['shift']))
        row['volume_baseline'] = str(average) if average is not None else None
        row['quantity_warning'] = warning_for(average, row['litres'])

    # Prefetch the last three calendar days for ALL visible farmers in one query.
    # Date bounded BEFORE ROW_NUMBER avoids scanning entire farmer histories.
    # Never one DB request per highlighted input cell.
    history = {}
    ids = list({r['farmer_id'] for r in rows})
    if ids:
        rank = func.row_number().over(
            partition_by=V3MilkCollection.farmer_id,
            order_by=(V3MilkCollection.collection_date.desc(),
                      V3MilkCollection.id.desc()),
        ).label('rank')
        recent = db.query(
            V3MilkCollection.id.label('id'), V3MilkCollection.farmer_id.label('fid'),
            V3MilkCollection.collection_date.label('day'), V3MilkCollection.shift.label('shift'),
            V3MilkCollection.quantity_litres.label('litres'),
            V3MilkQualityTest.fat.label('fat'), V3MilkQualityTest.snf.label('snf'), rank,
        ).outerjoin(V3MilkQualityTest, and_(
            V3MilkQualityTest.collection_id == V3MilkCollection.id,
            V3MilkQualityTest.dairy_id == ctx.dairy.id,
        )).filter(
            V3MilkCollection.dairy_id == ctx.dairy.id,
            V3MilkCollection.farmer_id.in_(ids),
            V3MilkCollection.collection_date.between(day - timedelta(days=2), day),
        ).subquery()
        past = db.query(recent).filter(recent.c.rank <= 7).order_by(
            recent.c.fid, recent.c.day.desc(), recent.c.id.desc()).all()
        active_ids = {r['id'] for r in rows}
        for p in past:
            if p.id in active_ids: continue
            slot = history.setdefault(str(p.fid), [])
            if len(slot) < 6:
                slot.append(dict(date=p.day.isoformat(), shift=p.shift,
                                 litres=str(p.litres), fat=str(p.fat) if p.fat else None,
                                 snf=str(p.snf) if p.snf else None))
    return {'rows': rows, 'history': history, 'stage': stage,
            'next_cursor': rows[-1]['id'] if has_more else None,
            'collection_date': day.isoformat()}


@router.get('/farmers/{farmer_id}/recent')
def farmer_recent_window(farmer_id: int, ctx: Staff,
                         on: date | None = None, db: Session = Depends(get_db)):
    """One indexed read powers both owner 3-day and 10-day panels.

    This is an informational response; it is NEVER an authoritative source for
    settlement calculation or expected_version on a write. Clients may briefly
    memoize it and replace a row only AFTER an acknowledged DB commit.
    """
    day = on or date.today()
    start = day - timedelta(days=9)
    records = (db.query(V3MilkCollection, Customer, V3MilkQualityTest, V3MilkValuation)
        .join(Customer, and_(Customer.id == V3MilkCollection.farmer_id,
                             Customer.dairy_id == ctx.dairy.id))
        .outerjoin(V3MilkQualityTest, and_(V3MilkQualityTest.collection_id == V3MilkCollection.id,
                                          V3MilkQualityTest.dairy_id == ctx.dairy.id))
        .outerjoin(V3MilkValuation, and_(V3MilkValuation.collection_id == V3MilkCollection.id,
                                        V3MilkValuation.dairy_id == ctx.dairy.id))
        .filter(V3MilkCollection.dairy_id == ctx.dairy.id,
                V3MilkCollection.farmer_id == farmer_id,
                Customer.active.is_(True),
                V3MilkCollection.collection_date.between(start, day))
        .order_by(V3MilkCollection.collection_date.desc(), V3MilkCollection.id.desc())
        .limit(80).all())
    rows = [_row(*record) for record in records]
    return {'farmer_id': farmer_id, 'as_of': day.isoformat(),
            'last_three_days': [r for r in rows if r['date'] >= (day-timedelta(days=2)).isoformat()],
            'last_ten_days': rows}


@router.get('/quantity-history')
def quantity_history(ctx: Manager, collection_date: date,
                     shift: Literal['morning', 'evening'], center_id: int,
                     db: Session = Depends(get_db)):
    """Recent same-centre quantities for immediate advisory checks, not pricing."""
    _center(db, ctx.dairy.id, center_id)
    c = V3MilkCollection
    rows = db.query(c.farmer_id, c.collection_date, c.shift, c.milk_type,
                    c.quantity_litres, c.state).filter(
        c.dairy_id == ctx.dairy.id, c.center_id == center_id,
        c.shift == shift, c.collection_date >= collection_date - timedelta(days=3),
        c.collection_date < collection_date, c.state.in_(['RECEIVED', 'PRICED'])
    ).all()
    return {'rows': [{'farmer_id': fid, 'date': str(day), 'shift': sh,
                      'milk_type': kind, 'litres': str(qty), 'state': state}
                     for fid, day, sh, kind, qty, state in rows]}


@router.get('/farmers/{farmer_id}/previous')
def farmer_previous_entry(farmer_id: int, ctx: Staff, before: date,
                          shift: Literal['morning','evening'],
                          milk_type: Literal['cow','buffalo'],
                          db: Session = Depends(get_db)):
    """Last earlier valid reading for this farmer, shift and milk type.
    No arbitrary 10-day cutoff; one indexed, tenant-scoped read.
    """
    record = (db.query(V3MilkCollection, Customer, V3MilkQualityTest, V3MilkValuation)
        .join(Customer, and_(Customer.id == V3MilkCollection.farmer_id,
                             Customer.dairy_id == ctx.dairy.id))
        .outerjoin(V3MilkQualityTest, and_(V3MilkQualityTest.collection_id == V3MilkCollection.id,
                                          V3MilkQualityTest.dairy_id == ctx.dairy.id))
        .outerjoin(V3MilkValuation, and_(V3MilkValuation.collection_id == V3MilkCollection.id,
                                        V3MilkValuation.dairy_id == ctx.dairy.id))
        .filter(V3MilkCollection.dairy_id == ctx.dairy.id,
                V3MilkCollection.farmer_id == farmer_id,
                Customer.active.is_(True),
                V3MilkCollection.collection_date < before,
                V3MilkCollection.shift == shift,
                V3MilkCollection.milk_type == milk_type,
                V3MilkCollection.state.in_(['RECEIVED','PRICED']))
        .order_by(V3MilkCollection.collection_date.desc(), V3MilkCollection.id.desc())
        .first())
    from ..services.quantity_alerts import three_day_baselines
    avg=three_day_baselines(db,ctx.dairy.id,before,[farmer_id],shift=shift).get((farmer_id,milk_type,shift))
    return {'entry': _row(*record) if record else None, 'volume_baseline':str(avg) if avg is not None else None}


@router.get('/farmers/{farmer_id}/entry')
def farmer_existing_entry(farmer_id: int, ctx: Manager, collection_date: date,
                          shift: Literal['morning','evening'], milk_type: Literal['cow','buffalo'],
                          db: Session = Depends(get_db)):
    record = (db.query(V3MilkCollection, Customer, V3MilkQualityTest, V3MilkValuation)
        .join(Customer, and_(Customer.id == V3MilkCollection.farmer_id, Customer.dairy_id == ctx.dairy.id))
        .outerjoin(V3MilkQualityTest, and_(V3MilkQualityTest.collection_id == V3MilkCollection.id,
                                          V3MilkQualityTest.dairy_id == ctx.dairy.id))
        .outerjoin(V3MilkValuation, and_(V3MilkValuation.collection_id == V3MilkCollection.id,
                                        V3MilkValuation.dairy_id == ctx.dairy.id))
        .filter(V3MilkCollection.dairy_id == ctx.dairy.id, V3MilkCollection.farmer_id == farmer_id,
                V3MilkCollection.collection_date == collection_date, V3MilkCollection.shift == shift,
                V3MilkCollection.milk_type == milk_type).first())
    if record:
        return {'entry': _row(*record)}
    legacy = db.query(ScanRow).join(ScanBatch, ScanBatch.id == ScanRow.batch_id).filter(
        ScanRow.dairy_id == ctx.dairy.id, ScanRow.customer_id == farmer_id,
        ScanRow.collection_date == collection_date, ScanRow.session == shift,
        ScanRow.milk_type == milk_type, ScanRow.approved.is_(True),
        ScanBatch.kind.in_(['milk', 'MILK_REGISTER'])).first()
    return {'entry': {'farmer_id':farmer_id,'date':collection_date.isoformat(),'shift':shift,
        'milk_type':milk_type,'litres':legacy.quantity,'fat':legacy.fat,'snf':legacy.snf,
        'stage':'CONFIRMED'} if legacy else None}


class PrepareIn(BaseModel):
    quality_policy: Literal[515] | None = Field(None, exclude=True)
    expected_version: int = Field(ge=1)
    quantity_litres: Decimal = Field(gt=0, max_digits=8, decimal_places=1)
    fat: Decimal = Field(gt=0, le=15, max_digits=6, decimal_places=1)
    snf: Decimal = Field(gt=0, le=20, max_digits=6, decimal_places=1)
    correction_reason: str = Field('', max_length=200)


class StoredPrepareIn(PrepareIn):
    # Old offline payloads and persisted measurements may have 3 decimals.
    # Only the internal approval path accepts them; new interactive edits
    # still validate with the public one-decimal PrepareIn contract.
    quantity_litres: Decimal = Field(gt=0, max_digits=10, decimal_places=3)
    fat: Decimal = Field(gt=0, le=15, max_digits=6, decimal_places=3)
    snf: Decimal = Field(gt=0, le=20, max_digits=6, decimal_places=3)


@router.post('/collections/{collection_id}/prepare')
@router.post('/collections/{collection_id}/prepare')
def prepare_collection(collection_id: int, body: PrepareIn, ctx: Staff,
                       db: Session = Depends(get_db)):
    return _prepare_impl(collection_id,body,ctx,db)


@router.post('/collections/{collection_id}/confirm-send')
def confirm_and_send_collection(collection_id:int,body:PrepareIn,ctx:Manager,
                                db:Session=Depends(get_db)):
    """Owner/manager approves, values and notifies in one atomic transaction."""
    return _prepare_impl(collection_id,body,ctx,db,send=True)


def _prepare_impl(collection_id: int, body: PrepareIn, ctx: Staff, db: Session,
                  send: bool=False, commit: bool=True, prepared=None):
    if not prepared:
        lock_dairy_for_collection(db,ctx.dairy.id)
    row = prepared[0] if prepared else db.query(V3MilkCollection).filter_by(
        dairy_id=ctx.dairy.id, id=collection_id).with_for_update().first()
    if row is None: raise HTTPException(404, 'Collection not found')
    if row.version != body.expected_version:
        raise HTTPException(409, 'Record was changed elsewhere: refresh the table')
    if not prepared: _open_term(db, ctx.dairy.id, row.collection_date)
    if row.state not in ('RECEIVED', 'PRICED'):
        raise HTTPException(409, 'Unsupported collection status')
    was_sent = row.delivery_state == 'SENT'
    test = prepared[1] if prepared else db.query(V3MilkQualityTest).filter_by(
        dairy_id=ctx.dairy.id, collection_id=row.id).first()
    valuation = prepared[2] if prepared else db.query(V3MilkValuation).filter_by(
        dairy_id=ctx.dairy.id, collection_id=row.id).first()
    if row.state == 'PRICED' and (test is None or valuation is None):
        raise HTTPException(409, 'Incomplete valuation: ask administrator to repair the record')
    proposal = row.pending_review
    if proposal:
        if not send:
            raise HTTPException(409, 'Review this proposed correction before editing')
        if proposal['action']=='DELETE':
            from .term_ledger import cancel_milk
            farmer=prepared[3] if prepared else db.query(Customer).filter_by(id=row.farmer_id,dairy_id=ctx.dairy.id).one()
            result=cancel_milk(db,ctx,row,farmer,test,valuation,proposal['reason'],commit=commit)
            return {'id':collection_id,'deleted':True}
        # Review may refine proposed measurements. Inherit the staged reason.
        body=body.model_copy(update={'correction_reason':proposal['reason']})
        row.pending_review=None
    changed = (test is None or test.fat != body.fat or test.snf != body.snf
               or row.quantity_litres != body.quantity_litres)
    if was_sent and changed and not body.correction_reason.strip():
        raise HTTPException(422, 'A reason is required for changing a previously sent entry')
    if not changed and row.delivery_state == 'READY' and not send:
        farmer = db.query(Customer).filter_by(id=row.farmer_id,dairy_id=ctx.dairy.id).first()
        return _row(row, farmer, test, valuation)
    if not changed and was_sent:
        if proposal:
            row.version+=1
            if commit: db.commit()
        farmer = prepared[3] if prepared else db.query(Customer).filter_by(id=row.farmer_id,dairy_id=ctx.dairy.id).first()
        return _row(row,farmer,test,valuation)
    if body.quality_policy == 515:
        from ..services.entry_quality import validate_entry_quality
        try:
            check_chart = (db.query(MilkRateChart).filter_by(id=valuation.rate_chart_id,
                dairy_id=ctx.dairy.id,purpose='PURCHASE').first() if valuation else
                RateChartService(db,ctx.dairy.id,ctx.user.id).get_active_chart(row.milk_type,row.collection_date))
            if check_chart is None:
                raise RateChartError('Original rate chart missing')
            validate_entry_quality(check_chart,body.fat,body.snf)
        except RateChartError as exc:
            raise HTTPException(422,str(exc)) from exc
    if not changed and row.delivery_state == 'READY' and send:
        notify(db,ctx,row,f'EARNINGS_SENT_V{row.version}','दुधाची नोंद पुष्टी झाली',
               farmer_milk_message(db,ctx.dairy.id,row.farmer_id,row.collection_date,row.shift,row.milk_type,row.quantity_litres,test.fat,test.snf,valuation.rate_per_litre,valuation.amount,valuation.bakshis_withheld,valuation.bakshis_rate))
        row.delivery_state='SENT'
        record_audit(db,ctx.dairy.id,ctx.user.id,'v3_confirmed_and_sent','v3_milk_collection',row.id,
                     {'amount':str(valuation.amount),'revision':row.version})
        if commit:db.commit()
        farmer=prepared[3] if prepared else db.query(Customer).filter_by(id=row.farmer_id,dairy_id=ctx.dairy.id).first()
        return _row(row,farmer,test,valuation)
    try:
        if valuation is not None:
            # An additional edit during checking still uses the recorded chart.
            chart = db.query(MilkRateChart).filter_by(
                id=valuation.rate_chart_id, dairy_id=ctx.dairy.id, purpose='PURCHASE').first()
            if chart is None: raise HTTPException(409, 'Original rate chart missing')
        else:
            chart = prepared[4] if prepared else RateChartService(db, ctx.dairy.id, ctx.user.id).get_active_chart(
                row.milk_type, row.collection_date)
        rate, amount = RateChartService(db, ctx.dairy.id, ctx.user.id).calculate(
            chart, body.quantity_litres, body.fat, body.snf)
        from ..services.bakshis import quote
        rate, amount, bonus = quote(db, row, rate, body.quantity_litres, valuation)
    except RateChartError as exc:
        raise HTTPException(422, str(exc)) from exc
    before = {'litres': str(row.quantity_litres), 'fat': str(test.fat) if test else None,
              'snf': str(test.snf) if test else None,
              'amount': str(valuation.amount) if valuation else None,
              'rate': str(valuation.rate_per_litre) if valuation else None,
              'bakshis_withheld': str(valuation.bakshis_withheld or 0) if valuation else '0',
              'bakshis_rate': str(valuation.bakshis_rate) if valuation and valuation.bakshis_rate is not None else None}
    if test is None:
        test = V3MilkQualityTest(dairy_id=ctx.dairy.id, collection_id=row.id,
                                 tested_by=ctx.user.id, fat=body.fat, snf=body.snf)
        db.add(test); db.flush()
    else:
        test.fat = body.fat; test.snf = body.snf; test.tested_by = ctx.user.id
        test.approved_at = datetime.now(timezone.utc)
    if valuation is None:
        valuation = V3MilkValuation(dairy_id=ctx.dairy.id, collection_id=row.id,
                                   quality_test_id=test.id, rate_chart_id=chart.id,
                                   rate_per_litre=rate, amount=amount, **bonus)
        db.add(valuation)
    else:
        valuation.rate_chart_id = chart.id
        valuation.rate_per_litre = rate
        valuation.amount = amount
        for key, value in bonus.items(): setattr(valuation, key, value)
        valuation.calculated_at = datetime.now(timezone.utc)
    row.quantity_litres = body.quantity_litres
    row.state = 'PRICED'
    row.delivery_state = 'SENT' if send else 'READY'
    row.version += 1
    record_audit(db, ctx.dairy.id, ctx.user.id, 'v3_quality_prepared',
                 'v3_milk_collection', row.id,
                 {'previous': before, 'new': {'litres': str(body.quantity_litres),
                  'fat': str(body.fat), 'snf': str(body.snf), 'amount': str(amount), 'rate': str(rate),
                  'bakshis_withheld': str(valuation.bakshis_withheld or 0),
                  'bakshis_rate': str(valuation.bakshis_rate) if valuation.bakshis_rate is not None else None},
                  'version':row.version, 'sent_correction': was_sent,
                  'reason': body.correction_reason.strip()})
    if send:
        notify(db,ctx,row,f'{"MILK_CORRECTED" if was_sent else "EARNINGS_SENT"}_V{row.version}',
               'दूध नोंद दुरुस्त झाली' if was_sent else 'दुधाची नोंद पुष्टी झाली',
               farmer_milk_message(db,ctx.dairy.id,row.farmer_id,row.collection_date,row.shift,row.milk_type,row.quantity_litres,body.fat,body.snf,rate,amount,valuation.bakshis_withheld,valuation.bakshis_rate))
        record_audit(db,ctx.dairy.id,ctx.user.id,'v3_confirmed_and_sent','v3_milk_collection',row.id,
                     {'amount':str(amount),'revision':row.version})
    farmer = prepared[3] if prepared else db.query(Customer).filter_by(id=row.farmer_id,dairy_id=ctx.dairy.id).first()
    result = _row(row, farmer, test, valuation)
    if commit:db.commit()
    return result


class SendIn(BaseModel):
    collection_date: date
    shift: Literal['morning','evening'] | None = None
    center_id: int | None = Field(None, ge=1)


@router.post('/send')
def send_ready(body: SendIn, ctx: Manager, db: Session = Depends(get_db)):
    _center(db, ctx.dairy.id, body.center_id)
    _open_term(db, ctx.dairy.id, body.collection_date)
    qry = db.query(V3MilkCollection, V3MilkQualityTest, V3MilkValuation).join(
        V3MilkQualityTest, and_(V3MilkQualityTest.collection_id == V3MilkCollection.id,
                                V3MilkQualityTest.dairy_id == ctx.dairy.id)
    ).join(V3MilkValuation, and_(V3MilkValuation.collection_id == V3MilkCollection.id,
                                 V3MilkValuation.dairy_id == ctx.dairy.id)
    ).filter(V3MilkCollection.dairy_id == ctx.dairy.id,
             V3MilkCollection.collection_date == body.collection_date,
             V3MilkCollection.state == 'PRICED',
             V3MilkCollection.delivery_state.in_(['READY','CHECK']))
    if body.shift: qry = qry.filter(V3MilkCollection.shift == body.shift)
    if body.center_id is not None: qry = qry.filter(V3MilkCollection.center_id == body.center_id)
    records = qry.order_by(V3MilkCollection.id).limit(501).with_for_update(of=V3MilkCollection).all()
    if len(records) > 500:
        raise HTTPException(409, 'More than 500 ready entries; send one center or shift at a time')
    for col, test, value in records:
        kind = f'EARNINGS_SENT_V{col.version}'
        notify(db, ctx, col, kind, 'दुधाची कमाई निश्चित झाली',
               farmer_milk_message(db,ctx.dairy.id,col.farmer_id,col.collection_date,col.shift,col.milk_type,col.quantity_litres,test.fat,test.snf,value.rate_per_litre,value.amount,value.bakshis_withheld,value.bakshis_rate))
        col.delivery_state = 'SENT'
        record_audit(db, ctx.dairy.id, ctx.user.id, 'v3_earnings_queued',
                     'v3_milk_collection', col.id, {'revision': col.version, 'amount':str(value.amount)})
    db.commit()
    return {'sent': len(records), 'queued_outbox': len(records),
            'push_delivered': False,
            'message': 'Farmer inbox updated. Device push requires the FCM worker.'}


class BulkCheckIn(SendIn):
    q: str = Field(default='',max_length=40)


@router.post('/confirm-send-eligible')
def confirm_send_eligible(body: BulkCheckIn,ctx:Manager,db:Session=Depends(get_db)):
    """Approve priced, complete stored readings in one transaction for one shift.

    No partial acknowledgement: invalid rate rows are skipped; any unexpected
    write error rolls the transaction back, leaving previously sent data intact.
    """
    _center(db,ctx.dairy.id,body.center_id)
    _open_term(db,ctx.dairy.id,body.collection_date)
    qry=db.query(V3MilkCollection).join(Customer,Customer.id==V3MilkCollection.farmer_id).filter(
        V3MilkCollection.dairy_id==ctx.dairy.id,Customer.dairy_id==ctx.dairy.id,
        V3MilkCollection.collection_date==body.collection_date,
        V3MilkCollection.state=='RECEIVED',
        V3MilkCollection.collector_fat.isnot(None),V3MilkCollection.collector_snf.isnot(None))
    if body.shift:qry=qry.filter(V3MilkCollection.shift==body.shift)
    if body.center_id:qry=qry.filter(V3MilkCollection.center_id==body.center_id)
    if body.q.strip():
        token=body.q.strip()+'%'
        qry=qry.filter(or_(Customer.code.ilike(token),Customer.name.ilike(token)))
    records=qry.order_by(V3MilkCollection.id).limit(501).with_for_update(of=V3MilkCollection).all()
    if len(records)>500:raise HTTPException(409,'More than 500 eligible records; select a centre or shift')
    service=RateChartService(db,ctx.dairy.id,ctx.user.id);charts={};ready=[];skipped=[]
    for row in records:
        try:
            key=(row.milk_type,row.collection_date)
            if key not in charts:charts[key]=service.get_active_chart(*key)
            service.calculate(charts[key],row.quantity_litres,row.collector_fat,row.collector_snf)
            ready.append(row)
        except RateChartError as exc:
            skipped.append({'id':row.id,'reason':str(exc)})
    ids = [r.id for r in ready]
    tests = {r.collection_id:r for r in db.query(V3MilkQualityTest).filter(V3MilkQualityTest.dairy_id==ctx.dairy.id,V3MilkQualityTest.collection_id.in_(ids)).all()} if ids else {}
    values = {r.collection_id:r for r in db.query(V3MilkValuation).filter(V3MilkValuation.dairy_id==ctx.dairy.id,V3MilkValuation.collection_id.in_(ids)).all()} if ids else {}
    farmers = {r.id:r for r in db.query(Customer).filter(Customer.dairy_id==ctx.dairy.id,Customer.id.in_({r.farmer_id for r in ready})).all()} if ids else {}
    for row in ready:
        _prepare_impl(row.id,StoredPrepareIn(expected_version=row.version,
            quantity_litres=row.quantity_litres,fat=row.collector_fat,snf=row.collector_snf),
            ctx,db,send=True,commit=False,prepared=(row,tests.get(row.id),values.get(row.id),farmers[row.farmer_id],charts[(row.milk_type,row.collection_date)]))
    db.commit()
    return {'sent':len(ready),'skipped':skipped[:30],
            'skipped_count':len(skipped),'incomplete_excluded':True}


class DiscardReviewIn(BaseModel):
    expected_version:int=Field(ge=1)


@router.post('/collections/{collection_id}/discard-review')
def discard_review(collection_id:int,body:DiscardReviewIn,ctx:Manager,db:Session=Depends(get_db)):
    lock_dairy_for_collection(db,ctx.dairy.id)
    row=db.query(V3MilkCollection).filter_by(dairy_id=ctx.dairy.id,id=collection_id).with_for_update().first()
    if not row: raise HTTPException(404,'Entry not found')
    _open_term(db,ctx.dairy.id,row.collection_date)
    if row.version!=body.expected_version or not row.pending_review:
        raise HTTPException(409,'Review already changed; refresh')
    record_audit(db,ctx.dairy.id,ctx.user.id,'term_milk_review_discarded','v3_milk_collection',row.id,
                 {'proposal':row.pending_review,'version':row.version})
    row.pending_review=None
    row.version+=1
    db.commit()
    return {'discarded':True}


class PendingBatchIn(BaseModel):
    quality_policy: Literal[515] | None = Field(None, exclude=True)
    entries: dict[int, int] = Field(min_length=1, max_length=100)


@router.post('/pending-confirm')
def pending_confirm(body: PendingBatchIn, ctx: Manager, db: Session = Depends(get_db)):
    lock_dairy_for_collection(db,ctx.dairy.id)
    c = V3MilkCollection
    records = db.query(c, Customer, V3MilkQualityTest, V3MilkValuation).join(
        Customer, and_(Customer.id == c.farmer_id, Customer.dairy_id == ctx.dairy.id)).outerjoin(
        V3MilkQualityTest, and_(V3MilkQualityTest.collection_id == c.id, V3MilkQualityTest.dairy_id == ctx.dairy.id)).outerjoin(
        V3MilkValuation, and_(V3MilkValuation.collection_id == c.id, V3MilkValuation.dairy_id == ctx.dairy.id)).filter(
        c.dairy_id == ctx.dairy.id, c.id.in_(body.entries), or_(c.state == 'RECEIVED',
        and_(c.state == 'PRICED', c.delivery_state.in_(['READY','CHECK'])), and_(c.pending_review.isnot(None),cast(c.pending_review,String)!='null'))).order_by(c.id).with_for_update(of=c).all()
    days = {r.collection_date for r, *_ in records}
    frozen = db.query(BillingPeriod.start_date, BillingPeriod.end_date).filter(
        BillingPeriod.dairy_id == ctx.dairy.id, BillingPeriod.status == 'FINALIZED',
        BillingPeriod.start_date <= max(days), BillingPeriod.end_date >= min(days)).all() if days else []
    service = RateChartService(db, ctx.dairy.id, ctx.user.id)
    charts = {}; sent = []; skipped = []
    for row, farmer, quality, valuation in records:
        if row.version != body.entries[row.id] or any(start <= row.collection_date <= end for start,end in frozen):
            skipped.append(row.id); continue
        if body.quality_policy == 515 and not (row.pending_review and row.pending_review.get('action') == 'DELETE'):
            from ..services.entry_quality import validate_entry_quality
            proposal = row.pending_review or {}
            fat_value = proposal.get('fat',quality.fat if quality else row.collector_fat)
            snf_value = proposal.get('snf',quality.snf if quality else row.collector_snf)
            try:
                chart = (db.query(MilkRateChart).filter_by(id=valuation.rate_chart_id,
                    dairy_id=ctx.dairy.id,purpose='PURCHASE').first() if valuation else
                    service.get_active_chart(row.milk_type,row.collection_date))
                if chart is None: raise RateChartError('Original rate chart missing')
                validate_entry_quality(chart,Decimal(str(fat_value)) if fat_value is not None else None,
                                       Decimal(str(snf_value)) if snf_value is not None else None)
            except RateChartError:
                skipped.append(row.id);continue
        if row.pending_review and quality and valuation:
            proposal=row.pending_review
            _prepare_impl(row.id,StoredPrepareIn(expected_version=row.version,
                quantity_litres=Decimal(proposal.get('litres',str(row.quantity_litres))),
                fat=Decimal(proposal.get('fat',str(quality.fat))),snf=Decimal(proposal.get('snf',str(quality.snf)))),
                ctx,db,send=True,commit=False,prepared=(row,quality,valuation,farmer,None))
            sent.append(row.id)
            continue
        fat = quality.fat if quality else row.collector_fat
        snf = quality.snf if quality else row.collector_snf
        if fat is None or snf is None or not (0 < fat <= 15 and 0 < snf <= 20 and 0 < row.quantity_litres):
            skipped.append(row.id); continue
        if row.state == 'PRICED' and (quality is None or valuation is None):
            skipped.append(row.id); continue
        # An unchanged READY row already has an approved valuation (including
        # a term correction calculated on its original chart). Send it as-is;
        # no active-chart lookup or repricing is needed to acknowledge it.
        if row.state == 'PRICED' and row.delivery_state == 'READY':
            _prepare_impl(row.id, StoredPrepareIn(expected_version=row.version,
                quantity_litres=row.quantity_litres, fat=fat, snf=snf),
                ctx, db, send=True, commit=False, prepared=(row,quality,valuation,farmer,None))
            sent.append(row.id)
            continue
        key = (row.milk_type, row.collection_date)
        try:
            if key not in charts:
                try: charts[key] = service.get_active_chart(*key)
                except RateChartError as exc: charts[key] = exc
            if isinstance(charts[key], RateChartError): raise charts[key]
            service.calculate(charts[key], row.quantity_litres, fat, snf)
        except RateChartError:
            skipped.append(row.id); continue
        _prepare_impl(row.id, StoredPrepareIn(expected_version=row.version, quantity_litres=row.quantity_litres, fat=fat, snf=snf),
            ctx, db, send=True, commit=False, prepared=(row,quality,valuation,farmer,charts[key]))
        sent.append(row.id)
    db.commit()
    return {'confirmed_ids': sent, 'skipped_ids': sorted(set(body.entries)-set(sent))}


@router.get('/term')
def sent_term(ctx: Staff, start: date, end: date,
              center_id: int | None = Query(None, ge=1), db: Session = Depends(get_db)):
    if start > end or (end-start).days > 34:
        raise HTTPException(422, 'Choose a date range no longer than 35 days')
    _center(db, ctx.dairy.id, center_id)
    qry = db.query(
        Customer.id, Customer.code, Customer.name,
        V3MilkCollection.collection_date,
        func.sum(V3MilkCollection.quantity_litres).label('litres'),
        func.sum(V3MilkValuation.amount).label('amount'),
        func.count(V3MilkCollection.id).label('entries'),
    ).join(Customer, and_(Customer.id == V3MilkCollection.farmer_id,
                           Customer.dairy_id == ctx.dairy.id)).join(
        V3MilkValuation, and_(V3MilkValuation.collection_id == V3MilkCollection.id,
                              V3MilkValuation.dairy_id == ctx.dairy.id)
    ).filter(V3MilkCollection.dairy_id == ctx.dairy.id,
             V3MilkCollection.delivery_state == 'SENT',
             V3MilkCollection.collection_date.between(start,end))
    if center_id: qry = qry.filter(V3MilkCollection.center_id == center_id)
    groups = qry.group_by(Customer.id, Customer.code, Customer.name,
                          V3MilkCollection.collection_date).order_by(Customer.code).all()
    farmers = {}
    total_litres=Decimal('0'); total_amount=Decimal('0'); total_entries=0
    for fid, code, name, day, litres, amount, entries in groups:
        p = farmers.setdefault(fid, {'farmer_id':fid,'code':code,'name':name,
                                      'litres':'0','amount':'0','entries':0,'days':{}})
        p['days'][day.isoformat()] = {'litres':str(litres),'amount':str(amount),'entries':entries}
        p['litres'] = str(Decimal(p['litres'])+litres)
        p['amount'] = str(Decimal(p['amount'])+amount)
        p['entries'] += entries
        total_litres += litres;total_amount+=amount;total_entries+=entries
    return {'start':start.isoformat(),'end':end.isoformat(),
            'farmers':list(farmers.values()),'total_litres':str(total_litres),
            'total_amount':str(total_amount),'total_entries':total_entries,
            'notice':'Priced and sent V3 earnings can enter completed-term billing after all pending and duplicate rows are resolved.'}


@router.get('/term/farmer/{farmer_id}')
def farmer_term_details(farmer_id:int,ctx:Staff,start:date,end:date,
                        db:Session=Depends(get_db)):
    if end<start or (end-start).days>34:raise HTTPException(422,'Invalid date range')
    farmer=db.query(Customer).filter_by(id=farmer_id,dairy_id=ctx.dairy.id,active=True).first()
    if farmer is None:raise HTTPException(404,'Farmer not found')
    rows=db.query(V3MilkCollection,V3MilkQualityTest,V3MilkValuation).join(
        V3MilkQualityTest,V3MilkQualityTest.collection_id==V3MilkCollection.id
    ).join(V3MilkValuation,V3MilkValuation.collection_id==V3MilkCollection.id).filter(
        V3MilkCollection.dairy_id==ctx.dairy.id,
        V3MilkCollection.farmer_id==farmer_id,
        V3MilkCollection.delivery_state=='SENT',
        V3MilkCollection.collection_date.between(start,end)
    ).order_by(V3MilkCollection.collection_date,V3MilkCollection.shift).all()
    return {'farmer':{'id':farmer.id,'name':farmer.name,'code':farmer.code},
            'rows':[_row(c,farmer,q,v) for c,q,v in rows]}


class ScanToCheckIn(BaseModel):
    row_ids: list[int] = Field(min_length=1,max_length=250)
    # Only explicitly confirmed roll+litre rows may bypass low OCR confidence.
    # This does not override unknown farmers, duplicates, date, or quantity checks.
    reviewed_row_ids: list[int] = Field(default_factory=list, max_length=250)
    collection_date: date
    shift: Literal['morning','evening']


@router.post('/scans/{batch_id}/to-check')
def scan_to_check(batch_id:int,body:ScanToCheckIn,ctx:Manager,db:Session=Depends(get_db)):
    """Enqueue reviewed milk scan quantities; never post ledger / rate / farmer earnings."""
    batch=db.query(ScanBatch).filter_by(id=batch_id,dairy_id=ctx.dairy.id).first()
    if batch is None or batch.kind not in ('milk','MILK_REGISTER'):
        raise HTTPException(404,'Milk scan batch not found')
    _open_term(db,ctx.dairy.id,body.collection_date)
    if len(set(body.row_ids)) != len(body.row_ids):
        raise HTTPException(422,'Duplicate row IDs in request')
    if (len(set(body.reviewed_row_ids)) != len(body.reviewed_row_ids) or
            not set(body.reviewed_row_ids).issubset(set(body.row_ids))):
        raise HTTPException(422,'Reviewed rows must be unique and part of the selected scan rows')
    reviewed_ids = set(body.reviewed_row_ids)
    rows=db.query(ScanRow).filter(ScanRow.batch_id==batch_id,
         ScanRow.dairy_id==ctx.dairy.id,ScanRow.id.in_(body.row_ids)).all()
    if len(rows)!=len(body.row_ids):raise HTTPException(404,'Scan row not found')
    fid_set=[x.customer_id for x in rows if x.customer_id]
    profiles={p.farmer_id:p for p in db.query(FarmerMasterProfile).filter(
        FarmerMasterProfile.dairy_id==ctx.dairy.id,
        FarmerMasterProfile.farmer_id.in_(fid_set)).all()}
    valid_farmers={f.id for f in db.query(Customer).filter(
        Customer.dairy_id==ctx.dairy.id,Customer.active.is_(True),
        Customer.id.in_(fid_set)).all()}
    assigned={loc.farmer_id:loc.center_id for loc in db.query(CenterFarmer).filter(
        CenterFarmer.dairy_id==ctx.dairy.id,CenterFarmer.farmer_id.in_(fid_set)).all()}
    # Guard against double-entry across the legacy approved ledger and new V3 stream.
    legacy_rows = db.query(ScanRow.customer_id, ScanRow.session, ScanRow.milk_type).join(
        ScanBatch, ScanBatch.id == ScanRow.batch_id
    ).filter(ScanRow.dairy_id == ctx.dairy.id, ScanRow.approved.is_(True),
             ScanBatch.kind.in_(['milk','MILK_REGISTER']),
             ScanRow.collection_date == body.collection_date,
             ScanRow.customer_id.in_(fid_set)).all()
    legacy_keys = {(fid, session, milk_type) for fid, session, milk_type in legacy_rows}
    converted = []
    try:
        for scan in rows:
            if scan.approved or scan.approval_status=='deleted':
                raise HTTPException(409,f'Scan row {scan.id} already approved/deleted')
            if scan.customer_id not in valid_farmers or scan.customer_id not in assigned:
                raise HTTPException(422,f'Scan row {scan.id} needs a registered center-assigned farmer')
            if not Decimal(str(scan.quantity or '0')).is_finite() or not 0 < Decimal(str(scan.quantity or '0')):
                raise HTTPException(422,f'Scan row {scan.id} needs a positive milk quantity')
            if (scan.confidence or 0)<0.9 and not scan.corrected_by and scan.id not in reviewed_ids:
                raise HTTPException(422,f'Low-confidence row {scan.id} must be manually reviewed')
            if scan.duplicate_warning and not scan.corrected_by:
                raise HTTPException(422,f'Duplicate warning in scan row {scan.id}; review it')
            if scan.collection_date and scan.collection_date != body.collection_date:
                raise HTTPException(422,f'Date mismatch in row {scan.id}; fix it before import')
            if scan.session and scan.session != body.shift:
                raise HTTPException(422,f'Shift mismatch in row {scan.id}; fix it before import')
            category=profiles.get(scan.customer_id)
            milk_type='buffalo' if category and category.milk_category=='BUFFALO' else 'cow'
            if (scan.customer_id, body.shift, milk_type) in legacy_keys:
                raise HTTPException(409, f'Farmer {scan.customer_id} already has an approved legacy milk entry for this shift')
            req_key=f'scan-{batch_id}-{scan.id}'
            existing=db.query(V3MilkCollection).filter_by(
                dairy_id=ctx.dairy.id,client_request_id=req_key).first()
            if existing:
                converted.append(existing.id);continue
            if not (0 < Decimal(str(scan.fat or 0)) <= 15 and 0 < Decimal(str(scan.snf or 0)) <= 20):
                raise HTTPException(422,f'Scan row {scan.id} requires valid FAT and SNF')
            record=V3MilkCollection(
                dairy_id=ctx.dairy.id,center_id=assigned[scan.customer_id],
                farmer_id=scan.customer_id,collector_id=ctx.user.id,
                collection_date=body.collection_date,shift=body.shift,
                milk_type=milk_type,quantity_litres=Decimal(str(scan.quantity)),
                collector_fat=Decimal(str(scan.fat)),collector_snf=Decimal(str(scan.snf)),
                client_request_id=req_key,state='RECEIVED',delivery_state='CHECK')
            db.add(record);db.flush()
            scan.approval_status='queued_to_check'
            converted.append(record.id)
        record_audit(db,ctx.dairy.id,ctx.user.id,'milk_scan_to_check',
                     'scan_batch',batch_id,{'rows':body.row_ids,
                     'manually_reviewed_row_ids':sorted(reviewed_ids),
                     'collections':converted})
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409,'Milk entry already exists for farmer, date, shift and milk type') from exc
    return {'queued':len(converted),'collection_ids':converted,
            'message':'Milk quantities queued for FAT/SNF review; no milk earnings posted.'}


class ManualCreateIn(BaseModel):
    submission_mode: Literal['REVIEW'] | None = None
    quality_policy: Literal[515] | None = Field(None, exclude=True)
    payload_schema_version: Literal[1, 2] | None = Field(None, exclude=True)
    offline_replay: bool = Field(False, exclude=True)
    # Full-term entry permits a milk type override, as the original term editor did.
    milk_type: Literal['cow','buffalo'] | None = None
    expected_farmer_id: int | None = Field(None, ge=1)
    center_id: int | None = Field(None, ge=1)
    roll: str = Field(min_length=1, max_length=30)
    input_precision: Literal[1] | None = None
    quantity_litres: Decimal = Field(gt=0, max_digits=10, decimal_places=3)
    collection_date: date
    shift: Literal['morning','evening']
    client_request_id: str = Field(min_length=16,max_length=64)
    fat: Decimal | None = Field(None, gt=0, le=15, max_digits=6, decimal_places=3)
    snf: Decimal | None = Field(None, gt=0, le=20, max_digits=6, decimal_places=3)

    @model_validator(mode='after')
    def input_precision_policy(self):
        if self.payload_schema_version == 2 and self.submission_mode != 'REVIEW':
            raise ValueError('Manual payload v2 requires REVIEW intent')
        if self.submission_mode == 'REVIEW' and self.payload_schema_version != 2:
            raise ValueError('Review intent requires manual payload v2')
        if self.input_precision == 1 and any(v is not None and v*10 != (v*10).to_integral_value()
            for v in (self.quantity_litres, self.fat, self.snf)):
            raise ValueError('Milk entries permit only one decimal place')
        return self


@router.post('/manual', status_code=201)
def add_manual_to_check(body: ManualCreateIn, ctx: Manager, db: Session = Depends(get_db)):
    """One request from the original entry form; resolve center and milk category server-side."""
    return _manual_to_check(body, ctx, db)


def _manual_to_check(body, ctx, db, *, commit=True, existing=None, replay_checked=False, prepared=None):
    from ..services.sync_receipts import digest
    if not replay_checked:
        lock_dairy_for_collection(db,ctx.dairy.id)
        from ..models import MilkSyncReceipt
        if db.get(MilkSyncReceipt,(ctx.dairy.id,body.client_request_id)):
            raise HTTPException(409,'Request ID already used for a correction')
        existing=db.query(V3MilkCollection).filter_by(dairy_id=ctx.dairy.id,client_request_id=body.client_request_id).first()
    if existing and existing.client_payload_sha256:
        if existing.collector_id!=ctx.user.id or existing.client_payload_sha256!=digest(body):
            raise HTTPException(409,'Request ID used for different data')
        return _manual_receipt(existing, False)
    # Never guess historical farmer/type after roll reuse or a category change.
    # Exact committed receipts above remain replayable.
    if body.offline_replay and not existing and (body.expected_farmer_id is None or body.milk_type is None):
        raise HTTPException(409, 'Legacy offline entry needs farmer and milk type verification; preserve the original')
    if prepared is None:
        _open_term(db,ctx.dairy.id,body.collection_date)
        query=db.query(Customer,FarmerMasterProfile,CenterFarmer).outerjoin(
            FarmerMasterProfile,and_(FarmerMasterProfile.farmer_id==Customer.id,
                                     FarmerMasterProfile.dairy_id==ctx.dairy.id)
        ).outerjoin(CenterFarmer,and_(CenterFarmer.farmer_id==Customer.id,
                                      CenterFarmer.dairy_id==ctx.dairy.id)
        ).filter(Customer.dairy_id==ctx.dairy.id,Customer.code==body.roll.strip(),
                 Customer.active.is_(True))
        if body.center_id is not None:
            _center(db,ctx.dairy.id,body.center_id)
            query=query.filter(CenterFarmer.center_id==body.center_id)
        matches=query.limit(2).all()
    else:
        frozen,active_centers,by_roll,legacy=prepared
        if any(a<=body.collection_date<=b for a,b in frozen):
            raise HTTPException(409,'This collection belongs to a finalized term; use an adjustment workflow')
        if body.center_id is not None and body.center_id not in active_centers:
            raise HTTPException(404,'Collection center not found')
        matches=[r for r in by_roll.get(body.roll.strip(),[]) if
                 body.center_id is None or (r[2] and r[2].center_id==body.center_id)]
    if not matches:raise HTTPException(404,'Farmer roll number not found in selected centre')
    if len(matches)>1:raise HTTPException(409,'This roll exists at multiple centres; select a collection centre')
    farmer=matches[0]
    c,p,loc=farmer
    if body.expected_farmer_id is not None and c.id != body.expected_farmer_id:
        raise HTTPException(409, "Farmer assignment changed; review offline entry")
    if loc is None:raise HTTPException(422,'Assign this farmer to a collection center first')
    milk_type=body.milk_type or ('buffalo' if p and p.milk_category=='BUFFALO' else 'cow')
    if prepared is None:
        already_legacy=db.query(ScanRow.id).join(ScanBatch,ScanBatch.id==ScanRow.batch_id).filter(
            ScanRow.dairy_id==ctx.dairy.id,ScanRow.customer_id==c.id,
            ScanRow.collection_date==body.collection_date,ScanRow.session==body.shift,
            ScanRow.milk_type==milk_type,ScanRow.approved.is_(True),
            ScanBatch.kind.in_(['milk','MILK_REGISTER'])).first()
    else:
        already_legacy=(c.id,body.collection_date,body.shift,milk_type) in legacy
    if already_legacy:
        raise HTTPException(409,'An approved legacy milk record already exists for this farmer and shift')
    prior=existing
    if prior:
        if prior.collector_id != ctx.user.id: raise HTTPException(409,"Request ID used by another user")
        if (prior.farmer_id,prior.collection_date,prior.shift,prior.milk_type,prior.quantity_litres,prior.collector_fat,prior.collector_snf)!=(
            c.id,body.collection_date,body.shift,milk_type,body.quantity_litres,body.fat,body.snf):
            raise HTTPException(409,'Request ID used for different data')
        return _manual_receipt(prior, False)
    if body.fat is None or body.snf is None:
        raise HTTPException(422,'Owner milk entry requires both FAT and SNF')
    row=V3MilkCollection(dairy_id=ctx.dairy.id,center_id=loc.center_id,
         farmer_id=c.id,collector_id=ctx.user.id,collection_date=body.collection_date,
         shift=body.shift,milk_type=milk_type,quantity_litres=body.quantity_litres,
         collector_fat=body.fat,collector_snf=body.snf,client_request_id=body.client_request_id,client_payload_sha256=digest(body),state='RECEIVED',delivery_state='CHECK')
    try:
        db.add(row);db.flush()
        record_audit(db,ctx.dairy.id,ctx.user.id,'v3_owner_manual_to_check',
                     'v3_milk_collection',row.id,{'roll':c.code,'quantity':str(row.quantity_litres),
                      'fat':str(body.fat) if body.fat is not None else None,
                      'snf':str(body.snf) if body.snf is not None else None})
        try:
            chart=RateChartService(db,ctx.dairy.id,ctx.user.id).get_active_chart(milk_type,body.collection_date)
        except RateChartError as exc:
            raise HTTPException(422,str(exc)) from exc
        if body.quality_policy == 515:
            from ..services.entry_quality import validate_entry_quality
            try:
                validate_entry_quality(chart, body.fat, body.snf)
            except RateChartError as exc:
                raise HTTPException(422, str(exc)) from exc
        # ManualCreateIn already validates bounds and the versioned input precision.
        # Public PrepareIn is one-decimal for NEW edits, but historical queued
        # measurements may have three decimals. Preserve them without rounding.
        priced = _prepare_impl(row.id, StoredPrepareIn(expected_version=row.version,quantity_litres=body.quantity_litres,
            fat=body.fat,snf=body.snf),ctx,db,send=body.submission_mode != 'REVIEW',commit=False,prepared=(row,None,None,c,chart))
        if commit: db.commit()
        else: db.flush()
    except IntegrityError as exc:
        if not commit: raise
        db.rollback();raise HTTPException(409,'This milk entry already exists for that date and shift') from exc
    except Exception:
        if commit: db.rollback()
        raise
    return {**_manual_receipt(row, True), 'rate':priced['rate'], 'amount':priced['amount']}



def _manual_receipt(row, created):
    # Identity and version come from the persisted row, not the request's
    # inferred milk category. Replays may have since been corrected.
    return {'id':row.id,'version':row.version,'stage':row.delivery_state,
            'created':created,'farmer_id':row.farmer_id,
            'date':row.collection_date.isoformat(),'shift':row.shift,'milk_type':row.milk_type}


class ManualBatchIn(BaseModel):
    entries: list[ManualCreateIn] = Field(min_length=1, max_length=20)
    queue_metrics: QueueMetrics | None = None


@router.post('/manual/batch')
def manual_batch(body: ManualBatchIn, ctx: Manager, db: Session = Depends(get_db),
                 include_dispositions: bool = False):
    """Owner offline outbox: existing financial/checking semantics, one commit."""
    from ..services.sync_receipts import digest, begin_sqlite_transaction
    from ..services.admission import sync_rate_limit
    dairy, user = ctx.dairy.id, ctx.user.id
    sync_rate_limit(dairy, user)
    lock_dairy_for_collection(db,dairy)
    keys = [e.client_request_id for e in body.entries]
    if len(set(keys)) != len(keys):
        raise HTTPException(422, 'Duplicate request IDs')
    existing={r.client_request_id:r for r in db.query(V3MilkCollection).filter(
        V3MilkCollection.dairy_id==dairy,V3MilkCollection.client_request_id.in_(keys)).all()}
    from ..models import MilkSyncReceipt
    correction_keys={r[0] for r in db.query(MilkSyncReceipt.request_id).filter(
        MilkSyncReceipt.dairy_id==dairy,MilkSyncReceipt.request_id.in_(keys)).all()}
    days={e.collection_date for e in body.entries}
    frozen=db.query(BillingPeriod.start_date,BillingPeriod.end_date).filter(
        BillingPeriod.dairy_id==dairy,BillingPeriod.status=='FINALIZED',
        BillingPeriod.start_date<=max(days),BillingPeriod.end_date>=min(days)).all()
    center_ids={e.center_id for e in body.entries if e.center_id is not None}
    active_centers={r[0] for r in db.query(DairyCenter.id).filter(
        DairyCenter.dairy_id==dairy,DairyCenter.active.is_(True),DairyCenter.id.in_(center_ids)).all()}
    rows=db.query(Customer,FarmerMasterProfile,CenterFarmer).outerjoin(
        FarmerMasterProfile,and_(FarmerMasterProfile.farmer_id==Customer.id,FarmerMasterProfile.dairy_id==dairy)
    ).outerjoin(CenterFarmer,and_(CenterFarmer.farmer_id==Customer.id,CenterFarmer.dairy_id==dairy)
    ).filter(Customer.dairy_id==dairy,Customer.code.in_({e.roll.strip() for e in body.entries}),
             Customer.active.is_(True)).all()
    by_roll={}
    for row in rows:by_roll.setdefault(row[0].code,[]).append(row)
    farmer_ids={r[0].id for r in rows}
    legacy=set(db.query(ScanRow.customer_id,ScanRow.collection_date,ScanRow.session,ScanRow.milk_type)
        .join(ScanBatch,ScanBatch.id==ScanRow.batch_id).filter(
            ScanRow.dairy_id==dairy,ScanRow.customer_id.in_(farmer_ids),ScanRow.collection_date.in_(days),
            ScanRow.approved.is_(True),ScanBatch.kind.in_(['milk','MILK_REGISTER'])).all()) if farmer_ids else set()
    prepared=(frozen,active_centers,by_roll,legacy)
    begin_sqlite_transaction(db)
    results=[]
    for item in body.entries:
        key=item.client_request_id
        result={'client_request_id':key}
        try:
            if key in correction_keys:raise HTTPException(409,'Request ID already used for a correction')
            with db.begin_nested():
                value=_manual_to_check(item,ctx,db,commit=False,existing=existing.get(key),replay_checked=True,prepared=prepared)
            result.update(state='confirmed',record=value,disposition='inserted' if value['created'] else 'replayed')
        except IntegrityError:
            winner=db.query(V3MilkCollection).filter_by(dairy_id=dairy,client_request_id=key).first()
            try:
                if not winner or winner.collector_id!=user or winner.client_payload_sha256!=digest(item):
                    raise HTTPException(409,'Milk record already exists')
                result.update(state='confirmed',record=_manual_receipt(winner, False),disposition='replayed')
            except HTTPException as exc:
                result.update(state='conflict',error=str(exc.detail),status_code=exc.status_code)
        except HTTPException as exc:
            result.update(state='conflict' if exc.status_code in (403,404,409) else 'invalid',
                          error=str(exc.detail),status_code=exc.status_code)
        results.append(result)
    db.commit()
    count=sum(r['state']=='confirmed' for r in results)
    from ..telemetry import telemetry
    dispositions = {name: sum(r.get('disposition') == name for r in results) for name in ('inserted','replayed')}
    telemetry.record_sync(len(results),count,body.queue_metrics,dispositions)
    response = {'results':results,'confirmed':count,'needs_review':len(results)-count}
    if include_dispositions:
        response['dispositions'] = dispositions
    else:
        for item in results:
            item.pop('disposition', None)
    return response
