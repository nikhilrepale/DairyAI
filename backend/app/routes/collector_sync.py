"""Collector offline synchronization (V3.12).

A batch is *not* one database transaction: existing create/correct services
commit individual records, and every result is reported independently. A lost
HTTP response must be reconciled by stable request ID/version before retry.
"""
from datetime import date, datetime, timezone
import logging
import time
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..services.feed_inventory import payment_payload
from ..models import BillingPeriod, MilkSyncReceipt, CenterFarmer, Customer, DairyCenter, FarmerMasterProfile, V3MilkCollection, V3MilkQualityTest, V3MilkValuation, V3Notification, V3OutboxEvent, FeedSale, FeedSaleItem
from ..security import TenantContext, require_v3_roles
from ..services.quantity_alerts import three_day_baselines, warning_for
from .centers import assigned_center, require_farmer_access
from .ecosystem import collection_json, notify
from ..services.audit import record_audit
from ..services.sync_receipts import replay, remember, digest, QueueMetrics, lock_dairy_for_collection
from ..services.admission import sync_rate_limit

router = APIRouter(prefix='/api/v3/collector', tags=['collector sync'])
Collector = Annotated[TenantContext, Depends(require_v3_roles('COLLECTOR'))]


class SyncItem(BaseModel):
    quality_policy: Literal[515] | None = Field(None, exclude=True)
    payload_schema_version: Literal[1] | None = Field(None, exclude=True)
    client_request_id: UUID
    farmer_id: int = Field(gt=0)
    collection_date: date
    shift: Literal['morning', 'evening']
    milk_type: Literal['cow', 'buffalo']
    quantity_litres: Decimal = Field(gt=0, max_digits=10, decimal_places=3)
    # Provisional readings; owner will confirm before pricing/settlement.
    collector_fat: Decimal | None = Field(None, gt=0, le=15, max_digits=6, decimal_places=3)
    collector_snf: Decimal | None = Field(None, gt=0, le=20, max_digits=6, decimal_places=3)
    input_precision: Literal[1] | None = None
    operation: Literal['CREATE', 'CORRECT']
    collection_id: int | None = Field(default=None, gt=0)
    expected_version: int | None = Field(default=None, ge=1)

    @model_validator(mode='after')
    def check_operation(self):
        if self.input_precision == 1 and any(v is not None and v * 10 != (v * 10).to_integral_value()
            for v in (self.quantity_litres, self.collector_fat, self.collector_snf)):
            raise ValueError('Milk entries permit only one decimal place')
        if self.operation == 'CREATE' and (self.collection_id is not None or self.expected_version is not None):
            raise ValueError('CREATE cannot contain a collection ID or version')
        if self.operation == 'CORRECT' and (self.collection_id is None or self.expected_version is None):
            raise ValueError('CORRECT needs a collection ID and expected version')
        return self


class SyncBatch(BaseModel):
    entries: list[SyncItem] = Field(min_length=1, max_length=100)
    queue_metrics: QueueMetrics | None = None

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
    from ..services.settlements import billing_cycle
    return {
        'billing_cycle': billing_cycle(db,ctx.dairy.id),
        'dairy_id': ctx.dairy.id, 'user_id': ctx.user.id,
        'center': {'id': center.id, 'name': center.name},
        'fetched_at': datetime.now(timezone.utc).isoformat(),
        'next_cursor': records[-1][0].code if more else None,
        'farmers': [{'id': f.id, 'code': f.code, 'name': f.name,
                     'milk_category': p.milk_category if p else 'COW1', 'village': f.village or ''}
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
            receipt = db.get(MilkSyncReceipt, (ctx.dairy.id, request_id))
            if receipt:
                result.update(state='confirmed', record=replay(receipt, ctx.user.id, item))
                results.append(result)
                continue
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
                    if record.client_payload_sha256:
                        matching = record.client_payload_sha256 == digest(item)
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
                # Pre-v429 correction without an immutable receipt: matching
                # quantities alone do not prove which request changed the row.
                # Keep the local work for review rather than guessing.
                if record.version != item.expected_version or record.state != 'RECEIVED':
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
def save_batch(body: SyncBatch, ctx: Collector, db: Session = Depends(get_db),
               include_dispositions: bool = False):
    """One bounded transaction, per-row savepoints, tenant-scoped bulk reads.

    Receipts, notifications and collections commit together. The client can
    replay the exact batch after a lost response without a reconciliation GET.
    """
    started = time.monotonic()
    dairy_id, user_id = ctx.dairy.id, ctx.user.id
    sync_rate_limit(dairy_id, user_id)
    lock_dairy_for_collection(db,dairy_id)
    # Keep max_length=100 for deployed older clients; new clients send 15.
    center_id = assigned_center(db, ctx)
    farmer_ids = {e.farmer_id for e in body.entries}
    accessible = {r[0] for r in db.query(Customer.id).join(CenterFarmer, and_(
        CenterFarmer.farmer_id == Customer.id,
        CenterFarmer.dairy_id == Customer.dairy_id,
        CenterFarmer.center_id == center_id)).filter(
            Customer.dairy_id == dairy_id, Customer.active.is_(True),
            Customer.id.in_(farmer_ids)).all()}
    request_ids = [str(e.client_request_id) for e in body.entries]
    receipts = {r.request_id: r for r in db.query(MilkSyncReceipt).filter(
        MilkSyncReceipt.dairy_id == dairy_id, MilkSyncReceipt.request_id.in_(request_ids)).all()}
    prior = {r.client_request_id: r for r in db.query(V3MilkCollection).filter(
        V3MilkCollection.dairy_id == dairy_id, V3MilkCollection.client_request_id.in_(request_ids)).all()}
    days = [e.collection_date for e in body.entries]
    frozen = db.query(BillingPeriod.start_date, BillingPeriod.end_date).filter(
        BillingPeriod.dairy_id == dairy_id, BillingPeriod.status == 'FINALIZED',
        BillingPeriod.start_date <= max(days), BillingPeriod.end_date >= min(days)).all()
    correction_ids = [e.collection_id for e in body.entries if e.operation == 'CORRECT']
    # Acquire locks in stable order to avoid deadlock between overlapping corrections.
    corrections = {c.id: c for c in db.query(V3MilkCollection).filter(
        V3MilkCollection.dairy_id == dairy_id, V3MilkCollection.center_id == center_id,
        V3MilkCollection.collector_id == user_id, V3MilkCollection.id.in_(correction_ids)
    ).order_by(V3MilkCollection.id).with_for_update().all()} if correction_ids else {}

    def create_matches(c, e):
        if c.collector_id != user_id or c.center_id != center_id:
            return False
        if c.client_payload_sha256:
            return c.client_payload_sha256 == digest(e)
        return c.collector_id == user_id and c.center_id == center_id and (
            c.farmer_id, c.collection_date, c.shift, c.milk_type,
            c.quantity_litres, c.collector_fat, c.collector_snf
        ) == (e.farmer_id, e.collection_date, e.shift, e.milk_type,
              e.quantity_litres, e.collector_fat, e.collector_snf)

    from ..services.sync_receipts import begin_sqlite_transaction
    begin_sqlite_transaction(db)
    # For new CREATEs, use conflict-safe multi-row INSERT/RETURNING on both
    # supported DBs. No update/upsert of quantities: the natural key and UUID
    # constraints decide winners. Notifications are inserted only for winners.
    from ..services.entry_quality import validate_collector_capture, REJECTION
    from ..services.rate_charts import RateChartError
    invalid_quality = {}
    for e in body.entries:
        key = str(e.client_request_id)
        if e.quality_policy != 515 or key in receipts or key in prior or e.farmer_id not in accessible:
            continue
        try:
            validate_collector_capture(e.collector_fat, e.collector_snf)
        except RateChartError as exc:
            invalid_quality[key] = str(exc)
    candidates=[e for e in body.entries if e.operation=='CREATE' and str(e.client_request_id) not in invalid_quality
        and e.farmer_id in accessible and str(e.client_request_id) not in receipts
        and str(e.client_request_id) not in prior
        and not any(a<=e.collection_date<=b for a,b in frozen)]
    created={}
    if candidates:
        if db.bind.dialect.name=='postgresql':
            from sqlalchemy.dialects.postgresql import insert as conflict_insert
        elif db.bind.dialect.name=='sqlite':
            from sqlalchemy.dialects.sqlite import insert as conflict_insert
        else:
            conflict_insert=None
        if conflict_insert is not None:
            values=[dict(dairy_id=dairy_id,center_id=center_id,farmer_id=e.farmer_id,
                collector_id=user_id,collection_date=e.collection_date,shift=e.shift,
                milk_type=e.milk_type,quantity_litres=e.quantity_litres,
                collector_fat=e.collector_fat,collector_snf=e.collector_snf,
                client_request_id=str(e.client_request_id),client_payload_sha256=digest(e),
                state='RECEIVED',delivery_state='CHECK',version=1) for e in candidates]
            rows=list(db.scalars(conflict_insert(V3MilkCollection).values(values)
                .on_conflict_do_nothing().returning(V3MilkCollection)).all())
            created={r.client_request_id:r for r in rows}
            rejected=[str(e.client_request_id) for e in candidates if str(e.client_request_id) not in created]
            # A concurrent same-UUID winner returns the persisted ID; natural
            # key conflicts without the same UUID stay conflicts.
            if rejected:
                prior.update({r.client_request_id:r for r in db.query(V3MilkCollection).filter(
                    V3MilkCollection.dairy_id==dairy_id,V3MilkCollection.client_request_id.in_(rejected)).all()})
            bulk_attempted={str(e.client_request_id) for e in candidates}
        else:
            bulk_attempted=set()
    else:
        bulk_attempted=set()

    results = []
    for item in body.entries:
        key = str(item.client_request_id)
        result = {'client_request_id': key, 'farmer_id': item.farmer_id}
        try:
            if item.farmer_id not in accessible:
                raise HTTPException(404, 'Farmer not found in your center')
            if key in created:
                disposition = 'inserted'
                value = collection_json(created[key])
            elif key in receipts:
                disposition = 'replayed'
                value = replay(receipts[key], user_id, item)
            elif key in prior:
                disposition = 'replayed'
                if item.operation != 'CREATE' or not create_matches(prior[key], item):
                    raise HTTPException(409, 'Request ID belongs to a different operation')
                value = collection_json(prior[key])
            elif key in invalid_quality:
                raise HTTPException(422, invalid_quality[key])
            elif key in bulk_attempted:
                raise HTTPException(409,'A collection already exists for this farmer and shift')
            else:
                disposition = 'inserted' if item.operation == 'CREATE' else 'corrected'
                with db.begin_nested():
                    if any(a <= item.collection_date <= b for a, b in frozen):
                        raise HTTPException(409, 'This collection belongs to a finalized term')
                    if item.operation == 'CREATE':
                        row = V3MilkCollection(
                            dairy_id=dairy_id, center_id=center_id, farmer_id=item.farmer_id,
                            collector_id=user_id, collection_date=item.collection_date, shift=item.shift,
                            milk_type=item.milk_type, quantity_litres=item.quantity_litres.quantize(Decimal("0.001")),
                            collector_fat=item.collector_fat.quantize(Decimal("0.001")) if item.collector_fat is not None else None,
                            collector_snf=item.collector_snf.quantize(Decimal("0.001")) if item.collector_snf is not None else None,
                            client_request_id=key, client_payload_sha256=digest(item), state='RECEIVED')
                        db.add(row)
                        db.flush()
                    else:
                        row = corrections.get(item.collection_id)
                        if row is None or (row.farmer_id, row.collection_date, row.shift, row.milk_type) != (
                                item.farmer_id, item.collection_date, item.shift, item.milk_type):
                            raise HTTPException(409, 'Entry is not owned by this collector or has changed')
                        if row.state != 'RECEIVED' or row.version != item.expected_version:
                            # A concurrent replay may have committed while we waited for the row lock.
                            receipt = db.get(MilkSyncReceipt,(dairy_id,key))
                            if receipt:
                                value=replay(receipt,user_id,item)
                                result.update(state='confirmed',record=value,disposition='replayed')
                                results.append(result)
                                continue
                            raise HTTPException(409, 'Entry changed elsewhere. Refresh before editing')
                        changes = {'quantity_litres': item.quantity_litres.quantize(Decimal('0.001'))}
                        changes.update({f: getattr(item, f).quantize(Decimal('0.001')) if getattr(item, f) is not None else None for f in ('collector_fat', 'collector_snf')
                                        if f in item.model_fields_set})
                        if any(getattr(row, f) != v for f, v in changes.items()):
                            old = str(row.quantity_litres)
                            from .ecosystem import correction_values
                            before = correction_values(row)
                            for f, v in changes.items():
                                setattr(row, f, v)
                            row.version += 1
                            record_audit(db, dairy_id, user_id, 'v3_collection_quantity_corrected',
                                         'v3_milk_collection', row.id,
                                         {'from': old, 'to': str(row.quantity_litres), 'version': row.version,
                                          'before':before,'after':correction_values(row)})
                    # Read only application-side fields (no post-commit ORM refresh).
                    value = collection_json(row)
                    if item.operation == 'CORRECT':
                        remember(db, dairy_id, user_id, item, value)
                    else:
                        db.flush()
            result.update(state='confirmed', record=value, disposition=disposition)
        except IntegrityError:
            # A competing transaction may have won after our initial bulk read.
            receipt = db.get(MilkSyncReceipt, (dairy_id, key))
            try:
                if receipt:
                    value=replay(receipt,user_id,item)
                elif item.operation=='CREATE':
                    winner=db.query(V3MilkCollection).filter_by(dairy_id=dairy_id,client_request_id=key).first()
                    if not winner or not create_matches(winner,item):
                        raise HTTPException(409,'A collection already exists for this farmer and shift')
                    value=collection_json(winner)
                else:
                    raise HTTPException(409,'Entry changed elsewhere')
                result.update(state='confirmed',record=value,disposition='replayed')
            except HTTPException as exc:
                result.update(state='conflict', error=str(exc.detail), status_code=409)
        except HTTPException as exc:
            result.update(state='conflict' if exc.status_code in (403, 404, 409) else 'invalid',
                          error=str(exc.detail), status_code=exc.status_code)
        results.append(result)
    # No acknowledgement if commit fails; every row remains safely replayable.
    db.commit()
    confirmed = sum(r['state'] == 'confirmed' for r in results)
    from ..telemetry import telemetry
    dispositions = {name: sum(r.get('disposition') == name for r in results) for name in ('inserted','corrected','replayed')}
    telemetry.record_sync(len(results), confirmed, body.queue_metrics, dispositions)
    logging.getLogger('dairyai.sync').info(
        'milk_sync count=%d confirmed=%d review=%d duration_ms=%d',
        len(results), confirmed, len(results)-confirmed, (time.monotonic()-started)*1000)
    response = {'results': results, 'confirmed': confirmed, 'needs_review': len(results)-confirmed}
    if include_dispositions:
        response['dispositions'] = dispositions
    else:
        # Preserve the original response contract for existing clients.
        for item in results:
            item.pop('disposition', None)
    return response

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
    quality={q.collection_id:q for q in db.query(V3MilkQualityTest).filter(
        V3MilkQualityTest.dairy_id==ctx.dairy.id,V3MilkQualityTest.collection_id.in_([r.id for r in rows])).all()} if rows else {}
    term_locked=bool(db.query(BillingPeriod.id).filter(
        BillingPeriod.dairy_id==ctx.dairy.id,BillingPeriod.status=='FINALIZED',
        BillingPeriod.start_date<=collection_date,BillingPeriod.end_date>=collection_date).first())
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
            'total_amount': str(sale.total_amount), 'payment_mode': sale.payment_mode, **payment_payload(sale),
            'voided': sale.voided_at is not None, 'notice_state': sale.notice_state,
            'can_delete': not term_locked and sale.voided_at is None and sale.created_by==ctx.user.id and sale.notice_state=='PENDING' and not sale.paid_amount,
            'can_request_cancel': not term_locked and sale.voided_at is None and sale.created_by==ctx.user.id and (sale.notice_state=='SENT' or bool(sale.paid_amount)),
            'items': [{'product_name': line.product.product_name if line.product else 'पशुखाद्य',
                       'quantity': str(line.quantity),
                       'unit': line.product.unit if line.product else ''}
                      for line in sale.items]
        })
    by_farmer = {}
    for r in rows:
        by_farmer.setdefault(r.farmer_id, []).append(r)
    baselines=three_day_baselines(db,ctx.dairy.id,collection_date,[f.id for f in farmers],shift=shift)
    result = []
    for farmer in farmers:
        records = by_farmer.get(farmer.id, [])
        locked = term_locked or any(r.state != 'RECEIVED' for r in records)
        result.append({'farmer_id': farmer.id, 'code': farmer.code, 'name': farmer.name,
                       'completed': bool(records), 'locked': locked,
                       'feed_sales': feed_by_farmer.get(farmer.id, []),
                       'entries': [{'id': r.id, 'milk_type': r.milk_type,
                                    'litres': str(r.quantity_litres), 'status': r.state,
                                    'delivery_state': r.delivery_state, 'pending_review': bool(r.pending_review),
                                    'version': r.version,
                                    'volume_baseline': str(baselines[(r.farmer_id,r.milk_type,shift)]) if (r.farmer_id,r.milk_type,shift) in baselines else None,
                                    'created_at': r.created_at.isoformat() if r.created_at else None,
                                    'editable': not term_locked and r.state == 'RECEIVED'
                                    and r.collector_id == ctx.user.id and r.delivery_state!='SENT' and not r.pending_review and r.settled_bill_id is None,
                                    'fat': str(quality[r.id].fat) if r.id in quality else (str(r.collector_fat) if r.collector_fat is not None else None),
                                    'snf': str(quality[r.id].snf) if r.id in quality else (str(r.collector_snf) if r.collector_snf is not None else None),
                                    'collector_fat': str(r.collector_fat) if r.collector_fat is not None else None,
                                    'collector_snf': str(r.collector_snf) if r.collector_snf is not None else None,
                                    'amount': str(valuations[r.id].amount) if r.id in valuations else None,
                                    'rate': str(valuations[r.id].rate_per_litre) if r.id in valuations else None}
                                   for r in records]})
    return {'date': collection_date.isoformat(), 'shift': shift, 'center_id': center_id,
            'total': len(result), 'completed': sum(x['completed'] for x in result),
            'feed_truncated': feed_truncated, 'locked': term_locked,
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
    baselines = three_day_baselines(db, ctx.dairy.id, collection_date, ids, shift=shift, with_counts=True)
    return {'collection_date': collection_date.isoformat(), 'shift': shift,
            'threshold_litres': '10.000',
            'baselines': [{'farmer_id': fid, 'milk_type': milk_type,
                           'average_litres': str(avg), 'sample_count': count}
                          for (fid, milk_type, _), (avg,count) in baselines.items()]}


@router.get('/collections/quantity-warning')
def quantity_warning(ctx: Collector, farmer_id: int, milk_type: Literal['cow', 'buffalo'],
                     quantity_litres: Decimal, collection_date: date,
                     shift: Literal['morning', 'evening'] = 'morning',
                     db: Session = Depends(get_db)):
    """Compatibility endpoint: advisory only; uses the same three-day rule."""
    require_farmer_access(db, ctx, farmer_id)
    if not quantity_litres.is_finite() or quantity_litres <= 0:
        raise HTTPException(422, 'Quantity must be positive')
    baselines = three_day_baselines(db, ctx.dairy.id, collection_date, [farmer_id], shift=shift, with_counts=True)
    avg,count = baselines.get((farmer_id, milk_type, shift), (None,0))
    return warning_for(avg, quantity_litres, count)


# Collector sales entry is center- and submitter-scoped; no approval route exists.
from .experience import (MilkSaleIn, MilkSaleCreate, MilkSaleUpdate, milk_sales,
    milk_sale_buyers, MilkBuyerIn, register_milk_sale_buyer, milk_sale_preview, create_milk_sale, update_milk_sale, cancel_milk_sale)


@router.get('/milk-sales')
def collector_milk_sales(day: date, ctx: Collector, db: Session = Depends(get_db),
                         start: date | None = None, end: date | None = None):
    return milk_sales(day, ctx, db, start, end)


@router.get('/milk-sales/buyers')
def collector_sale_buyers(ctx: Collector, db: Session = Depends(get_db)):
    return milk_sale_buyers(ctx, db)


@router.post('/milk-sales/buyers', status_code=201)
def collector_register_sale_buyer(body: MilkBuyerIn, ctx: Collector, db: Session = Depends(get_db)):
    return register_milk_sale_buyer(body, ctx, db)


@router.post('/milk-sales/preview')
def collector_sale_preview(body: MilkSaleIn, ctx: Collector, db: Session = Depends(get_db),
                           sale_id: int | None = Query(None, gt=0)):
    assigned_center(db, ctx)
    return milk_sale_preview(body, ctx, sale_id, db)


@router.post('/milk-sales', status_code=201)
def collector_sale_create(body: MilkSaleCreate, ctx: Collector, db: Session = Depends(get_db)):
    return create_milk_sale(body, ctx, db)


@router.put('/milk-sales/{sale_id}')
def collector_sale_update(sale_id: int, body: MilkSaleUpdate, ctx: Collector, db: Session = Depends(get_db)):
    return update_milk_sale(sale_id, body, ctx, db)


@router.delete('/milk-sales/{sale_id}')
def collector_sale_cancel(sale_id: int, ctx: Collector, expected_version: int = Query(..., ge=1), db: Session = Depends(get_db)):
    return cancel_milk_sale(sale_id, ctx, expected_version, db)
