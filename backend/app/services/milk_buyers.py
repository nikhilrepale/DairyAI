"""Dairy-scoped buyer directory, independent of financial mutations."""
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from ..models import MilkDispatch, MilkSaleBuyer


def buyer_key(name):
    return name.strip().casefold()


def list_buyers(db, dairy_id, history_query):
    name = func.trim(MilkDispatch.buyer)
    history = (history_query.with_entities(name)
               .filter(MilkDispatch.dairy_id == dairy_id, MilkDispatch.voided_at.is_(None), name != '')
               .group_by(name).order_by(func.max(MilkDispatch.dispatch_date).desc(),
                                       func.max(MilkDispatch.id).desc()).all())
    registered = db.query(MilkSaleBuyer).filter_by(dairy_id=dairy_id).order_by(MilkSaleBuyer.id.desc()).all()
    buyers = {}
    for value in [r.name for r in registered] + [value for (value,) in history]:
        buyers.setdefault(buyer_key(value), value)
    return list(buyers.values())


def save_buyer(db, dairy_id, name, history_query):
    name = name.strip()
    if not name or len(name) > 160:
        raise ValueError("Invalid buyer name")
    key = buyer_key(name)
    existing = db.query(MilkSaleBuyer).filter_by(dairy_id=dairy_id, name_key=key).first()
    if existing:
        return existing.name
    previous = next((value for value in list_buyers(db, dairy_id, history_query) if buyer_key(value) == key), None)
    row = MilkSaleBuyer(dairy_id=dairy_id, name=previous or name, name_key=key)
    try:
        db.add(row)
        db.commit()
    except IntegrityError:
        db.rollback()
        row = db.query(MilkSaleBuyer).filter_by(dairy_id=dairy_id, name_key=key).first()
        if row is None:
            raise
    return row.name
