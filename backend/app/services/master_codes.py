"""Allocate stable master codes in the same transaction as creation."""
import re

from sqlalchemy.orm import Session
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
