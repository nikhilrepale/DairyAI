"""Persistent lockout for activated staff PINs (also protects short PINs)."""
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from ..models import StaffPinState
from ..security import verify_password


def _aware(ts):
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)


def verify_staff_credential(db, user, supplied):
    """Also works with pre-existing passwords before invitation activation."""
    state = db.query(StaffPinState).filter_by(user_id=user.id).with_for_update().first()
    if not state:
        return verify_password(supplied, user.password_hash)
    now = datetime.now(timezone.utc)
    if state.locked_until and _aware(state.locked_until) > now:
        raise HTTPException(429, 'Too many incorrect PIN attempts. Please retry after 15 minutes.')
    if verify_password(supplied, user.password_hash):
        state.failed_attempts = 0
        state.locked_until = None
        db.commit()
        return True
    state.failed_attempts = (state.failed_attempts or 0) + 1
    if state.failed_attempts >= 5:
        state.failed_attempts = 0
        state.locked_until = now + timedelta(minutes=15)
    db.commit()
    return False
