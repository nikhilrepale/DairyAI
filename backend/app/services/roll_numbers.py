"""Centre-scoped farmer rolls; customer IDs remain durable accounting identities.

All writers lock the selected centre before reading occupancy and assigning a
number. PostgreSQL serializes concurrent writers; the partial unique database
index protects against any writer that bypasses this helper.
"""
from fastapi import HTTPException
from sqlalchemy.orm import Session
from ..models import Customer, DairyCenter


def lock_center(db: Session, dairy_id: int, center_id: int):
    center = (db.query(DairyCenter).filter_by(id=center_id, dairy_id=dairy_id, active=True)
              .with_for_update().first())
    if center is None:
        raise HTTPException(404, 'Active collection centre not found')
    return center


def used_rolls(db: Session, dairy_id: int, center_id: int, exclude_id: int | None = None):
    query = db.query(Customer.code).filter_by(dairy_id=dairy_id, center_id=center_id, active=True)
    if exclude_id is not None:
        query = query.filter(Customer.id != exclude_id)
    return {str(row[0]).strip().upper() for row in query.all()}


def next_free_roll(occupied: set[str]) -> str:
    taken = {int(value) for value in occupied if value.isascii() and value.isdecimal() and int(value) > 0}
    candidate = 1
    while candidate in taken:
        candidate += 1
    return str(candidate)


def allocate_roll(db: Session, dairy_id: int, center_id: int, requested: str = '',
                  exclude_id: int | None = None, reallocate_on_conflict: bool = False) -> str:
    """Call in the same transaction as the INSERT/UPDATE; blank reuses first gap."""
    lock_center(db, dairy_id, center_id)
    occupied = used_rolls(db, dairy_id, center_id, exclude_id)
    roll = str(requested or '').strip().upper() or next_free_roll(occupied)
    if not roll or len(roll) > 30:
        raise HTTPException(422, 'Farmer roll must contain 1–30 characters')
    # '001' and '1' refer to the same number on a farmer's paper roll.
    numeric = roll.isascii() and roll.isdecimal() and int(roll) > 0
    collision = roll in occupied or (numeric and int(roll) in {
        int(value) for value in occupied if value.isascii() and value.isdecimal()})
    if collision:
        if reallocate_on_conflict:
            return next_free_roll(occupied)
        raise HTTPException(409, f'Roll {roll} is already allocated in this collection centre')
    return roll
