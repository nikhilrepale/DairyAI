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
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import CenterFarmer, Customer, DairyCenter, FarmerMasterProfile, V3MilkCollection
from ..security import TenantContext, require_v3_roles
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
