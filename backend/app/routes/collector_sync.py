"""Collector offline synchronization (V3.12).

A batch is *not* one database transaction: existing create/correct services
commit individual records, and every result is reported independently. A lost
HTTP response must be reconciled by stable request ID/version before retry.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import CenterFarmer, Customer, DairyCenter, FarmerMasterProfile, V3MilkCollection, V3MilkValuation, FeedSale, FeedSaleItem
from ..security import TenantContext, require_v3_roles
from ..services.quantity_alerts import three_day_baselines, warning_for
from .centers import assigned_center, require_farmer_access
from .ecosystem import CollectionIn, CollectionCorrectionIn, record_collection, correct_unpriced_collection

router = APIRouter(prefix='/api/v3/collector', tags=['collector sync'])
Collector = Annotated[TenantContext, Depends(require_v3_roles('COLLECTOR'))]


class SyncItem(BaseModel):
    client_request_id: UUID
    farmer_id: int = Field(gt=0)
    collection_date: date
    shift: Literal['morning', 'evening']
    milk_type: Literal['cow', 'buffalo']
    quantity_litres: Decimal = Field(gt=0, le=200, max_digits=10, decimal_places=3)
    # Provisional readings; owner will confirm before pricing/settlement.
    collector_fat: Decimal | None = Field(None, gt=0, le=15, max_digits=6, decimal_places=3)
    collector_snf: Decimal | None = Field(None, gt=0, le=20, max_digits=6, decimal_places=3)
    operation: Literal['CREATE', 'CORRECT']
    collection_id: int | None = Field(default=None, gt=0)
    expected_version: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def check_operation(self):
        if self.operation == 'CREATE' and (self.collection_id is not None or self.expected_version is not None):
            raise ValueError('CREATE cannot contain a collection ID or version')
        if self.operation == 'CORRECT' and (self.collection_id is None or self.expected_version is None):
            raise ValueError('CORRECT needs a collection ID and expected version')
        return self


class SyncBatch(BaseModel):
    entries: list[SyncItem] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def no_duplicate_rows(self):
        keys = [(e.farmer_id, e.collection_date, e.shift, e.milk_type) for e in self.entries]
        request_ids = [e.client_request_id for e in self.entries]
        if len(keys) != len(set(keys)) or len(request_ids) != len(set(request_ids)):
            raise ValueError('Duplicate collection or request ID within one batch')
        return self


@router.get('/offline/bootstrap')
def bootstrap(ctx: Collector, cursor: str | None = None, limit: int = 500,
              db: Session = Depends(get_db)):
    """Download one center's active farmer directory for day/shift offline work."""
    if limit < 1 or limit > 1000 or (cursor is not None and len(cursor) > 30):
        raise HTTPException(422, 'Invalid pagination request')
    center_id = assigned_center(db, ctx)
    center = db.query(DairyCenter).filter_by(id=center_id, dairy_id=ctx.dairy.id, active=True).one()
    q = (db.query(Customer, FarmerMasterProfile)
         .join(CenterFarmer, and_(CenterFarmer.farmer_id == Customer.id,
                                  CenterFarmer.dairy_id == ctx.dairy.id,
                                  CenterFarmer.center_id == center_id))
         .outerjoin(FarmerMasterProfile, and_(FarmerMasterProfile.dairy_id == ctx.dairy.id,
                                             FarmerMasterProfile.farmer_id == Customer.id))
         .filter(Customer.dairy_id == ctx.dairy.id, Customer.active.is_(True)))
    if cursor:
        q = q.filter(Customer.code > cursor)
    records = q.order_by(Customer.code).limit(limit + 1).all()
    more = len(records) > limit
    records = records[:limit]
    return {
        'dairy_id': ctx.dairy.id, 'user_id': ctx.user.id,
        'center': {'id': center.id, 'name': center.name},
        'fetched_at': datetime.now(timezone.utc).isoformat(),
        'next_cursor': records[-1][0].code if more else None,
        'farmers': [{'id': f.id, 'code': f.code, 'name': f.name,
                     'milk_category': p.milk_category if p else 'COW1'}
                    for f, p in records],
    }


def _check_owned(db: Session, ctx: TenantContext, item: SyncItem) -> V3MilkCollection | None:
    farmer = require_farmer_access(db, ctx, item.farmer_id)
    if not farmer.active:
        raise HTTPException(404, 'Farmer inactive')
    if item.operation == 'CORRECT':
        record = db.query(V3MilkCollection).filter_by(
            id=item.collection_id, dairy_id=ctx.dairy.id,
            farmer_id=item.farmer_id, collector_id=ctx.user.id,
            collection_date=item.collection_date, shift=item.shift,
            milk_type=item.milk_type,
        ).first()
        if not record:
            raise HTTPException(409, 'Entry is not owned by this collector or has changed')
        return record
    return None


@router.post('/collections/reconcile')
def reconcile(body: SyncBatch, ctx: Collector, db: Session = Depends(get_db)):
    """Read-only resolution after lost responses. Never assumes a matching farmer/shift is ours."""
    assigned_center(db, ctx)
    results = []
    for item in body.entries:
        request_id = str(item.client_request_id)
        result = {'client_request_id': request_id, 'farmer_id': item.farmer_id,
                  'state': 'missing'}
        try:
            record = _check_owned(db, ctx, item)
            if item.operation == 'CREATE':
                record = db.query(V3MilkCollection).filter_by(
                    dairy_id=ctx.dairy.id, client_request_id=request_id,
                    collector_id=ctx.user.id,
                ).first()
                if record:
                    matching = (record.farmer_id == item.farmer_id and
                                record.collection_date == item.collection_date and
                                record.shift == item.shift and
                                record.milk_type == item.milk_type and
                                record.quantity_litres == item.quantity_litres and
                                record.collector_fat == item.collector_fat and
                                record.collector_snf == item.collector_snf)
                    result['state'] = 'confirmed' if matching else 'conflict'
                else:
                    # Another request created the same natural key. Do not adopt it.
                    another = db.query(V3MilkCollection.id).filter_by(
                        dairy_id=ctx.dairy.id, farmer_id=item.farmer_id,
                        collection_date=item.collection_date, shift=item.shift,
                        milk_type=item.milk_type,
                    ).first()
                    result['state'] = 'conflict' if another else 'missing'
            else:
                # An explicitly supplied null means "clear this reading"; an
                # omitted field from an older client means "leave unchanged".
                if (record.quantity_litres == item.quantity_litres
                    and ('collector_fat' not in item.model_fields_set or record.collector_fat == item.collector_fat)
                    and ('collector_snf' not in item.model_fields_set or record.collector_snf == item.collector_snf)
                    and record.version > item.expected_version):
                    result['state'] = 'confirmed'
                elif record.version != item.expected_version or record.state != 'RECEIVED':
                    result['state'] = 'conflict'
            if result['state'] == 'confirmed':
                result['record'] = {'id': record.id, 'version': record.version,
                                    'litres': str(record.quantity_litres), 'status': record.state,
                                    'collector_fat': str(record.collector_fat) if record.collector_fat is not None else None,
                                    'collector_snf': str(record.collector_snf) if record.collector_snf is not None else None}
        except HTTPException as exc:
            result.update(state='conflict', error=str(exc.detail))
        results.append(result)
    return {'results': results}


@router.post('/collections/batch')
def save_batch(body: SyncBatch, ctx: Collector, db: Session = Depends(get_db)):
    """Partial successes are explicit; retry/reconcile remains safe for lost responses."""
    assigned_center(db, ctx)
    results = []
    for item in body.entries:
        result = {'client_request_id': str(item.client_request_id), 'farmer_id': item.farmer_id}
        try:
            _check_owned(db, ctx, item)
            if item.operation == 'CREATE':
                value = record_collection(CollectionIn(
                    farmer_id=item.farmer_id, collection_date=item.collection_date,
                    shift=item.shift, milk_type=item.milk_type,
                    quantity_litres=item.quantity_litres,
                    collector_fat=item.collector_fat, collector_snf=item.collector_snf,
                    client_request_id=item.client_request_id,
                ), ctx, db)
            else:
                # Old collector versions omit quality fields; do not clear readings
                # already captured by a newer device unless an explicit null is sent.
                measurements = {}
                for field in ('collector_fat', 'collector_snf'):
                    if field in item.model_fields_set:
                        measurements[field] = getattr(item, field)
                value = correct_unpriced_collection(item.collection_id,
                    CollectionCorrectionIn(quantity_litres=item.quantity_litres,
                                           expected_version=item.expected_version,
                                           **measurements), ctx, db)
            result.update(state='confirmed', record=value)
        except HTTPException as exc:
            # A normal conflict on one row must not discard other committed rows.
            db.rollback()
            result.update(state='conflict' if exc.status_code in (403, 404, 409) else 'invalid',
                          error=str(exc.detail), status_code=exc.status_code)
        results.append(result)
    return {'results': results,
            'confirmed': sum(r.get('state') == 'confirmed' for r in results),
            'needs_review': sum(r.get('state') != 'confirmed' for r in results)}

@router.get('/shift/progress')
def shift_progress(ctx: Collector, collection_date: date, shift: Literal['morning', 'evening'],
                   db: Session = Depends(get_db)):
    """Center-scoped checklist; validated rows are read-only for collectors."""
    center_id = assigned_center(db, ctx)
    farmers = (db.query(Customer).join(CenterFarmer, and_(
        CenterFarmer.farmer_id == Customer.id,
        CenterFarmer.dairy_id == ctx.dairy.id,
        CenterFarmer.center_id == center_id))
        .filter(Customer.dairy_id == ctx.dairy.id, Customer.active.is_(True))
        .order_by(Customer.code).all())
    rows = db.query(V3MilkCollection).filter_by(
        dairy_id=ctx.dairy.id, center_id=center_id,
        collection_date=collection_date, shift=shift).all()
    # One extra scoped query for priced amounts avoids an N+1 query per farmer.
    valuations = {v.collection_id: v for v in db.query(V3MilkValuation).filter(
        V3MilkValuation.dairy_id == ctx.dairy.id,
        V3MilkValuation.collection_id.in_([r.id for r in rows])).all()} if rows else {}
    # Feed has a sale *date*, not a milk shift. The same daily purchases are
    # shown in both shift views with an explicit "full day" label on the client.
    # Join to CenterFarmer: collectors must never read another center's sales.
    feed_sales = (db.query(FeedSale)
        .join(CenterFarmer, and_(CenterFarmer.farmer_id == FeedSale.customer_id,
                                 CenterFarmer.dairy_id == ctx.dairy.id,
                                 CenterFarmer.center_id == center_id))
        .options(joinedload(FeedSale.items).joinedload(FeedSaleItem.product))
        .filter(FeedSale.dairy_id == ctx.dairy.id,
                FeedSale.sale_date == collection_date)
        .order_by(FeedSale.created_at.desc(), FeedSale.id.desc())
        .limit(1001).all())
    feed_truncated = len(feed_sales) > 1000
    feed_by_farmer = {}
    for sale in feed_sales[:1000]:
        feed_by_farmer.setdefault(sale.customer_id, []).append({
            'id': sale.id, 'sale_date': sale.sale_date.isoformat(),
            'created_at': sale.created_at.isoformat() if sale.created_at else None,
            'total_amount': str(sale.total_amount),
            'voided': sale.voided_at is not None,
            'items': [{'product_name': line.product.product_name if line.product else 'पशुखाद्य',
                       'quantity': str(line.quantity),
                       'unit': line.product.unit if line.product else ''}
                      for line in sale.items]
        })
    by_farmer = {}
    for r in rows:
        by_farmer.setdefault(r.farmer_id, []).append(r)
    result = []
    for farmer in farmers:
        records = by_farmer.get(farmer.id, [])
        locked = any(r.state != 'RECEIVED' for r in records)
        result.append({'farmer_id': farmer.id, 'code': farmer.code, 'name': farmer.name,
                       'completed': bool(records), 'locked': locked,
                       'feed_sales': feed_by_farmer.get(farmer.id, []),
                       'entries': [{'id': r.id, 'milk_type': r.milk_type,
                                    'litres': str(r.quantity_litres), 'status': r.state,
                                    'version': r.version,
                                    'created_at': r.created_at.isoformat() if r.created_at else None,
                                    'editable': r.state == 'RECEIVED'
                                    and r.collector_id == ctx.user.id,
                                    'collector_fat': str(r.collector_fat) if r.collector_fat is not None else None,
                                    'collector_snf': str(r.collector_snf) if r.collector_snf is not None else None,
                                    'amount': str(valuations[r.id].amount) if r.id in valuations else None,
                                    'rate': str(valuations[r.id].rate_per_litre) if r.id in valuations else None}
                                   for r in records]})
    return {'date': collection_date.isoformat(), 'shift': shift, 'center_id': center_id,
            'total': len(result), 'completed': sum(x['completed'] for x in result),
            'feed_truncated': feed_truncated,
            'farmers': result}


@router.get('/collections/quantity-baselines')
def quantity_baselines(ctx: Collector, collection_date: date,
                       shift: Literal['morning', 'evening'],
                       db: Session = Depends(get_db)):
    """One bounded centre-scoped read, suitable for mobile/offline caching."""
    center_id = assigned_center(db, ctx)
    ids = [r[0] for r in db.query(CenterFarmer.farmer_id).join(
        Customer, Customer.id == CenterFarmer.farmer_id).filter(
        CenterFarmer.dairy_id == ctx.dairy.id, CenterFarmer.center_id == center_id,
        Customer.dairy_id == ctx.dairy.id, Customer.active.is_(True)).all()]
    baselines = three_day_baselines(db, ctx.dairy.id, collection_date, ids, shift=shift)
    return {'collection_date': collection_date.isoformat(), 'shift': shift,
            'threshold_litres': '10.000',
            'baselines': [{'farmer_id': fid, 'milk_type': milk_type,
                           'average_litres': str(avg), 'sample_count': 3}
                          for (fid, milk_type, _), avg in baselines.items()]}


@router.get('/collections/quantity-warning')
def quantity_warning(ctx: Collector, farmer_id: int, milk_type: Literal['cow', 'buffalo'],
                     quantity_litres: Decimal, collection_date: date,
                     shift: Literal['morning', 'evening'] = 'morning',
                     db: Session = Depends(get_db)):
    """Compatibility endpoint: advisory only; uses the same three-day rule."""
    require_farmer_access(db, ctx, farmer_id)
    if quantity_litres <= 0 or quantity_litres > 200:
        raise HTTPException(422, 'Quantity must be between 0 and 200 litres')
    baselines = three_day_baselines(db, ctx.dairy.id, collection_date, [farmer_id], shift=shift)
    return warning_for(baselines.get((farmer_id, milk_type, shift)), quantity_litres)
