"""Durable acknowledgements for batch operations, committed with the milk write."""
import hashlib
import json

from fastapi import HTTPException
from ..models import MilkSyncReceipt


def digest(item):
    # Field presence matters for corrections (omitted quality vs explicit null).
    # Canonical decimals (8.5 == 8.500). For CREATE optional null measurements
    # and omitted measurements are identical; corrections preserve presence.
    from decimal import Decimal
    payload = item.model_dump(mode='python', exclude_unset=getattr(item,'operation',None)=='CORRECT')
    # Precision is input-policy metadata, not an accounting value or receipt identity.
    payload.pop('input_precision', None)
    # Preserve hashes from v465 and earlier; new review intent is part of receipt identity.
    if payload.get('submission_mode') is None:
        payload.pop('submission_mode', None)
    # v429 manual receipts must remain replayable after the optional v430 term milk type.
    if 'roll' in payload and payload.get('milk_type') is None:
        payload.pop('milk_type', None)
    for field,value in payload.items():
        if isinstance(value,Decimal): payload[field]=str(value.normalize())
    payload=json.loads(json.dumps(payload,default=str))
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def replay(receipt, user_id, item):
    if receipt.user_id != user_id or receipt.payload_sha256 != digest(item):
        raise HTTPException(409, 'Request ID belongs to a different operation')
    if receipt.result.get("cancelled"):
        raise HTTPException(409, "This milk entry was cancelled")
    return receipt.result


def remember(db, dairy_id, user_id, item, result):
    db.add(MilkSyncReceipt(dairy_id=dairy_id, request_id=str(item.client_request_id),
                           user_id=user_id, payload_sha256=digest(item), result=result))
    db.flush()


def begin_sqlite_transaction(db):
    # sqlite3 legacy transaction control does not BEGIN for SELECT. Prevent
    # RELEASE SAVEPOINT from committing the first record outside the batch.
    if db.bind.dialect.name == 'sqlite':
        conn=db.connection()
        if not conn.connection.driver_connection.in_transaction:
            conn.exec_driver_sql('BEGIN')


from pydantic import BaseModel, Field


class QueueMetrics(BaseModel):
    pending: int = Field(ge=0, le=1000000)
    oldest_age_seconds: int = Field(ge=0, le=31536000)
    retries: int = Field(ge=0, le=1000000)
    failed: int = Field(ge=0, le=1000000)
    drain_seconds: int = Field(ge=0, le=86400)


def lock_dairy_for_collection(db, dairy_id):
    """Coordinate with the existing finalize_billing Dairy FOR UPDATE lock.

    A shared PostgreSQL lock allows concurrent collectors but cannot coexist
    with finalization. NOWAIT maps contention to 503, preserving local queues.
    No extra index and no change to payment calculations.
    """
    if db.bind.dialect.name == 'postgresql':
        from ..models import Dairy
        db.query(Dairy.id).filter_by(id=dairy_id).with_for_update(read=True,nowait=True).one()
