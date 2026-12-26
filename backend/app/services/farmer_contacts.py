"""Farmer phone uniqueness is dairy-specific, not role-specific authentication.

Existing farmer IDs, historical ledgers and duplicate legacy contacts are never
merged or deleted. Serialise new/changed claims using the dairy record lock.
"""
import re

from fastapi import HTTPException
from ..models import Customer, Dairy


def normalized_phone(value):
    raw = str(value or '').strip()
    digits = re.sub(r'[\s()+-]', '', raw)
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    return digits if re.fullmatch(r'[6-9][0-9]{9}', digits) else raw


def lock_farmer_contacts(db, dairy_id):
    # PostgreSQL row lock participates in the caller's transaction; no new
    # index/migration is required on databases that already contain duplicates.
    db.query(Dairy.id).filter_by(id=dairy_id).with_for_update().one()


def require_unique_farmer_phone(db, dairy_id, phone, *, farmer_id=None, previous=None, activating=False):
    value = normalized_phone(phone)
    # Optional phone numbers remain optional. An unrelated edit to a legacy
    # duplicate contact is allowed; changing/re-activating it is not.
    if not value or (farmer_id is not None and not activating and
                     normalized_phone(previous) == value):
        return str(phone or '').strip() if previous is not None else value
    lock_farmer_contacts(db, dairy_id)
    candidates = db.query(Customer.id, Customer.phone).filter_by(
        dairy_id=dairy_id, active=True).filter(Customer.phone.isnot(None))
    if farmer_id is not None:
        candidates = candidates.filter(Customer.id != farmer_id)
    if any(normalized_phone(other) == value for _, other in candidates):
        raise HTTPException(409, 'Another active farmer in this dairy uses this mobile number')
    return value
