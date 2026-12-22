"""Short access tokens with isolated, rotating, server-side device sessions."""
import hashlib
import hmac
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from ..models import (Customer, Dairy, DairyMembership, DeviceAuthSession, User,
                      V3FarmerLogin, CenterCollector, DairyCenter, StaffPinState)
from ..security import _credential_version, create_access_token

IDLE = timedelta(minutes=30)
MAX_AGE = timedelta(hours=12)
ROLES = {'owner': ('OWNER', 'MANAGER', 'OPERATOR'),
         'collector': ('COLLECTOR',), 'farmer': ('FARMER',)}


def now():
    return datetime.now(timezone.utc)


def aware(ts):
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def app_role(role):
    return 'collector' if role == 'COLLECTOR' else 'farmer' if role == 'FARMER' else 'owner'


def secure_cookie():
    return os.getenv('DAIRYAI_ENV', 'production').lower() != 'development' or os.getenv('PUBLIC_APP_BASE_URL', '').startswith('https://')


def cookie_name(role):
    if role not in ROLES:
        raise HTTPException(404, 'Unknown app')
    return 'dairyai_' + role + '_session_v459'


def cookie_path(role):
    return '/api/auth/device-session/' + role


def set_cookie(response, role, raw, max_age):
    response.headers['Cache-Control'] = 'no-store'
    response.set_cookie(cookie_name(role), raw, httponly=True, secure=secure_cookie(),
                        samesite='strict', path=cookie_path(role), max_age=max_age)


def clear_cookie(response, role):
    response.delete_cookie(cookie_name(role), path=cookie_path(role), httponly=True,
                           secure=secure_cookie(), samesite='strict')
    response.headers['Cache-Control'] = 'no-store'


def active_identity(db, user_id, dairy_id, role):
    user = db.get(User, user_id)
    dairy = db.get(Dairy, dairy_id)
    member = db.query(DairyMembership).filter_by(user_id=user_id, dairy_id=dairy_id, role=role, active=True).first()
    if not user or not user.active or not dairy or not dairy.active or not member:
        raise HTTPException(401, 'Account is not active')
    if role == 'FARMER':
        link = db.query(V3FarmerLogin).filter_by(user_id=user.id, dairy_id=dairy.id).first()
        farmer = db.query(Customer).filter_by(id=link.farmer_id, dairy_id=dairy.id, active=True).first() if link else None
        if not farmer or not user.phone or farmer.phone != user.phone:
            raise HTTPException(401, 'Farmer access must be reverified')
    if role == 'COLLECTOR':
        active = db.query(CenterCollector.id).join(DairyCenter, DairyCenter.id == CenterCollector.center_id).filter(
            CenterCollector.user_id == user.id, CenterCollector.dairy_id == dairy.id,
            DairyCenter.dairy_id == dairy.id, DairyCenter.active.is_(True)).first()
        if not active:
            raise HTTPException(403, 'Collector not assigned to an active center')
    return user, dairy, member


def payload(session, user, dairy, member):
    return {'access_token': create_access_token(user.id, dairy.id, password_hash=user.password_hash,
                                               session_id=session.id, session_role=member.role),
            'token_type': 'bearer', 'expires_in': 600,
            'user': {'id': user.id, 'name': user.name, 'phone': user.phone, 'email': user.email},
            'dairy': {'id': dairy.id, 'name': dairy.name, 'dairy_code': dairy.dairy_code},
            'role': member.role}


def issue(db, response, user, dairy, member):
    role = app_role(member.role)
    instant = now()
    raw = secrets.token_urlsafe(48)
    row = DeviceAuthSession(id=str(uuid.uuid4()), user_id=user.id, dairy_id=dairy.id,
                            role=member.role, password_version=_credential_version(user.password_hash),
                            token_hash=digest(raw), idle_until=instant + IDLE, expires_at=instant + MAX_AGE)
    db.add(row)
    result = payload(row, user, dairy, member)
    db.commit()
    set_cookie(response, role, raw, int(MAX_AGE.total_seconds()))
    return result


def refresh(db, request, response, role):
    raw = request.cookies.get(cookie_name(role), '')
    if not raw or len(raw) > 128:
        raise HTTPException(401, 'PIN required')
    hashed = digest(raw)
    row = db.query(DeviceAuthSession).filter_by(token_hash=hashed).with_for_update().first()
    instant = now()
    if row is None:
        # A second tab using the just-rotated cookie cannot obtain any credential.
        # It may retry after the first response updates the shared cookie.
        previous = db.query(DeviceAuthSession).filter_by(previous_hash=hashed).with_for_update().first()
        if previous and previous.role in ROLES[role] and not previous.revoked_at:
            if previous.rotated_at and instant - aware(previous.rotated_at) <= timedelta(seconds=10):
                raise HTTPException(409, 'Session renewal in progress')
            previous.revoked_at = instant
            db.commit()
        raise HTTPException(401, 'PIN required')
    if row.role not in ROLES[role] or row.revoked_at or aware(row.expires_at) <= instant or aware(row.idle_until) <= instant:
        raise HTTPException(401, 'PIN required')
    user, dairy, member = active_identity(db, row.user_id, row.dairy_id, row.role)
    if not hmac.compare_digest(row.password_version, _credential_version(user.password_hash)):
        row.revoked_at = instant
        db.commit()
        raise HTTPException(401, 'PIN changed')
    new_raw = secrets.token_urlsafe(48)
    row.previous_hash, row.token_hash, row.rotated_at = row.token_hash, digest(new_raw), instant
    row.idle_until = min(instant+IDLE, aware(row.expires_at))
    result = payload(row, user, dairy, member)
    db.commit()
    set_cookie(response, role, new_raw, max(1, int((aware(row.expires_at)-instant).total_seconds())))
    return result


def revoke(db, request, response, role):
    raw = request.cookies.get(cookie_name(role), '')
    if raw and len(raw) <= 128:
        hashed = digest(raw)
        from sqlalchemy import or_
        db.query(DeviceAuthSession).filter(
            DeviceAuthSession.role.in_(ROLES[role]),
            or_(DeviceAuthSession.token_hash == hashed, DeviceAuthSession.previous_hash == hashed),
            DeviceAuthSession.revoked_at.is_(None)).update({'revoked_at': now()}, synchronize_session=False)
        db.commit()
    clear_cookie(response, role)
