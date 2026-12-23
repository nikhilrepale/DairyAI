"""Allocate stable master codes in the same transaction as creation."""
import re

from sqlalchemy.orm import Session
from sqlalchemy import func
from fastapi import HTTPException
from .audit import record_audit
from ..models import Dairy, DairyCenter, DairyWorker


def allocate_master_code(db: Session, dairy_id: int, model, column, prefix: str, requested=None):
    # Serializes new master records for this dairy (not milk entries).
    # Keep inactive rows in the sequence; historical codes are never reused.
    db.query(Dairy.id).filter_by(id=dairy_id).with_for_update().one()
    if requested is not None and requested.strip():
        return requested.strip()
    codes = (str(row[0]) for row in db.query(column).filter(model.dairy_id == dairy_id).all())
    pattern = re.compile(re.escape(prefix) + r'([0-9]{1,18})', re.IGNORECASE)
    highest = max((int(match.group(1)) for code in codes if (match := pattern.fullmatch(code))), default=0)
    return f'{prefix}{highest + 1}'


def center_code(db, dairy_id, requested=None):
    return allocate_master_code(db, dairy_id, DairyCenter, DairyCenter.code, 'CC', requested)


def worker_code(db, dairy_id, requested=None):
    return allocate_master_code(db, dairy_id, DairyWorker, DairyWorker.employee_code, '', requested)


def find_or_create_named_center(db, ctx, name):
    """An inline centre is saved only by the caller's transaction."""
    name = name.strip()
    if len(name) < 2 or len(name) > 120:
        raise HTTPException(422, 'Enter a valid centre name')
    did = ctx.dairy.id
    db.query(Dairy.id).filter_by(id=did).with_for_update().one()
    row = db.query(DairyCenter).filter(DairyCenter.dairy_id == did,
        DairyCenter.active.is_(True), func.lower(DairyCenter.name) == name.lower()).first()
    if row is None:
        row = DairyCenter(dairy_id=did, code=center_code(db,did),name=name)
        db.add(row);db.flush()
        record_audit(db,did,ctx.user.id,'center_created','dairy_center',row.id,{'code':row.code})
    return row
