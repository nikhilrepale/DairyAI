"""Validate invitation before installation; redeem through the role-specific flow.

The handoff is a separate, short-lived bearer credential. The original private
invite is never stored in browser storage or placed in the installed start URL.
"""
import logging
import re
import secrets
from datetime import timedelta
from types import SimpleNamespace
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (AppInstallHandoff, Dairy, FarmerInvite, FarmerOtpChallenge,
                      StaffActivationInvite)
from ..security import ensure_auth_configured
from ..services import device_sessions as ds
from ..services.audit import record_audit
from . import onboarding as farmer
from . import staff_activation as staff

router = APIRouter(prefix='/api/auth/install', tags=['installed account setup'])
Role = Literal['owner', 'collector', 'farmer']
CODE_ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'
HANDOFF_LIFETIME = timedelta(minutes=30)
logger = logging.getLogger('dairyai.api.install')


class InstallDiagnostic(BaseModel):
    # Fixed, low-cardinality fields only. No invitation, URL, IP or raw UA.
    model_config = ConfigDict(extra='forbid')
    role: Role
    platform: Literal['android', 'ios', 'desktop']
    browser: Literal['chrome', 'edge', 'samsung', 'firefox', 'safari', 'embedded', 'other']
    os_major: int | None = Field(default=None, ge=0, le=999)
    browser_major: int | None = Field(default=None, ge=0, le=999)
    secure: bool
    manifest: bool
    service_worker: Literal['unavailable', 'registering', 'registered', 'failed']
    native_prompt: bool
    outcome: Literal['browser_continue', 'installed', 'accepted', 'dismissed', 'prompt_failed', 'manual_help']


@router.post('/diagnostic', status_code=204)
async def install_diagnostic(body: InstallDiagnostic):
    # Best-effort diagnostics. Do not obtain a database connection or block
    # installation if observability is unavailable.
    logger.info('pwa_install_diagnostic %s', body.model_dump_json())
    return Response(status_code=204, headers={'Cache-Control': 'no-store'})


def fail():
    return HTTPException(410, 'Installation code expired or already used. Reopen the original invitation.')


def handoff_cookie(role):
    return 'dairyai_install_' + role


def handoff_path(role):
    return '/api/auth/install/' + role


def staff_info(db, row, role, lock=False):
    if not row or row.used_at or ds.aware(row.expires_at) <= ds.now() or row.role.lower() != role:
        raise fail()
    member, user = staff.member_for(db, row.dairy_id, row.user_id, lock=lock, role=row.role)
    dairy = db.get(Dairy, row.dairy_id)
    if not dairy or not dairy.active:
        raise fail()
    # Staff membership can be reassigned after issuing an invitation.
    ds.active_identity(db, user.id, dairy.id, member.role)
    return {'name': user.name, 'dairy_name': dairy.name, 'role': role}, user, dairy


def farmer_info(db, row):
    if not (farmer.allow_farmer_magic_link() or farmer.allow_local_link_claim()):
        raise HTTPException(404, 'Invitation activation is not configured')
    if not row or row.used_at or ds.aware(row.expires_at) <= ds.now():
        raise fail()
    customer = farmer.active_farmer(db, row.dairy_id, row.farmer_id)
    dairy = db.get(Dairy, row.dairy_id)
    if not dairy or not dairy.active or not customer.phone or row.recipient_phone != customer.phone:
        raise fail()
    return {'name': customer.name, 'dairy_name': dairy.name, 'role': 'farmer'}, customer, dairy


class Prepare(BaseModel):
    invite: str = Field(min_length=20, max_length=200, pattern=r'^[A-Za-z0-9_-]+$')


class Lookup(BaseModel):
    code: str | None = Field(default=None, max_length=32)


class Activate(Lookup):
    pin: str = Field(pattern=r'^[0-9]{4}$|^[0-9]{6}$')
    confirm_pin: str = Field(pattern=r'^[0-9]{4}$|^[0-9]{6}$')


@router.post('/{role}/prepare')
def prepare(role: Role, body: Prepare, response: Response, db: Session = Depends(get_db)):
    ensure_auth_configured()
    if role == 'farmer':
        row = db.query(FarmerInvite).filter_by(token_hash=farmer.token_digest(body.invite)).with_for_update().first()
        info, _, _ = farmer_info(db, row)
    else:
        row = staff.get_invite(db, body.invite, lock=True)
        info, _, _ = staff_info(db, row, role)
    # Reopening a private invite can recover a lost bridge. Collector handoffs
    # retain a bounded number of installation contexts until one redeems it.
    key = {'farmer_invite_id': row.id} if role == 'farmer' else {'staff_invite_id': row.id}
    pending = db.query(AppInstallHandoff).filter_by(**key, consumed_at=None)
    if role == 'collector':
        # A browser and its installed app can have separate cookie stores.
        # Preparing the same private link again must not break the first icon.
        # The invitation itself is still locked and strictly single-use.
        # Bound live handoffs while allowing a few browser/profile retries.
        pending.filter(AppInstallHandoff.expires_at <= ds.now()).update(
            {'consumed_at': ds.now()}, synchronize_session=False)
        recent = pending.order_by(AppInstallHandoff.id.desc()).all()
        for older in recent[3:]:
            older.consumed_at = ds.now()
    else:
        pending.update({'consumed_at': ds.now()}, synchronize_session=False)
    raw = secrets.token_urlsafe(32)
    code = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(12))
    expiry = ds.aware(row.expires_at) if role == 'collector' else min(ds.aware(row.expires_at), ds.now() + HANDOFF_LIFETIME)
    db.add(AppInstallHandoff(role=role, **key, token_hash=ds.digest(raw),
                            code_hash=ds.digest(code), expires_at=expiry))
    db.commit()
    response.headers['Cache-Control'] = 'no-store'
    response.set_cookie(handoff_cookie(role), raw, path=handoff_path(role),
                        httponly=True, secure=ds.secure_cookie(), samesite='strict',
                        max_age=max(1, int((expiry-ds.now()).total_seconds())))
    return {**info, **({'code': '-'.join(code[i:i+4] for i in range(0,12,4))} if role != 'farmer' else {}),
            'expires_in_seconds': max(1,int((expiry-ds.now()).total_seconds()))}


def resolve(role, body, request, db, lock=False):
    if body.code:
        if role == 'farmer':
            raise HTTPException(404, 'Open the original farmer invitation')
        code = re.sub(r'[\s-]', '', body.code).upper()
        if len(code) != 12 or any(c not in CODE_ALPHABET for c in code):
            raise fail()
        q = db.query(AppInstallHandoff).filter_by(role=role, code_hash=ds.digest(code))
    else:
        raw = request.cookies.get(handoff_cookie(role), '')
        if not raw or len(raw) > 128:
            raise HTTPException(404, 'No pending installation')
        q = db.query(AppInstallHandoff).filter_by(role=role, token_hash=ds.digest(raw))
    handoff = q.first()
    if not handoff or handoff.consumed_at or ds.aware(handoff.expires_at) <= ds.now():
        raise fail()
    model, key = (FarmerInvite, handoff.farmer_invite_id) if role == 'farmer' else (StaffActivationInvite, handoff.staff_invite_id)
    invite_query = db.query(model).filter_by(id=key)
    invite = (invite_query.with_for_update() if lock else invite_query).first()
    if lock:
        handoff = q.populate_existing().with_for_update().first()
        if not handoff or handoff.consumed_at or ds.aware(handoff.expires_at) <= ds.now():
            raise fail()
    info, person, dairy = farmer_info(db, invite) if role == 'farmer' else staff_info(db, invite, role, lock)
    return handoff, invite, info, person, dairy


@router.post('/{role}/info')
def info(role: Role, body: Lookup, request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'no-store'
    return resolve(role, body, request, db)[2]


def validate_pin(body, phone, role):
    if body.pin != body.confirm_pin:
        raise HTTPException(422, 'PIN confirmation does not match')
    if role != 'collector' and len(body.pin) != 4:
        raise HTTPException(422, 'Use a four-digit PIN')
    if not staff.valid_pin(body.pin, phone or ''):
        raise HTTPException(422, 'Choose a less predictable PIN')


@router.post('/{role}/activate')
def activate(role: Role, body: Activate, request: Request, response: Response,
             db: Session = Depends(get_db)):
    ensure_auth_configured()
    if role == 'farmer':
        raise HTTPException(404, 'Farmer PIN activation is not supported')
    handoff, invitation, _, person, dairy = resolve(role, body, request, db, lock=True)
    validate_pin(body, person.phone, role)
    handoff.consumed_at = ds.now()
    if role == 'collector':
        db.query(AppInstallHandoff).filter_by(staff_invite_id=invitation.id, consumed_at=None).update(
            {'consumed_at': ds.now()}, synchronize_session=False)
    result = staff.activate_invite_row(body, invitation, response, db)
    response.delete_cookie(handoff_cookie(role), path=handoff_path(role), httponly=True,
                           secure=ds.secure_cookie(), samesite='strict')
    return result


class FarmerClaim(BaseModel):
    # The original private invitation is the cross-storage fallback, not a code.
    invite: str | None = Field(default=None, min_length=20, max_length=200,
                               pattern=r'^[A-Za-z0-9_-]+$')


@router.post('/farmer/claim')
def claim_farmer(body: FarmerClaim, request: Request, response: Response,
                 db: Session = Depends(get_db)):
    """Redeem only a verified invitation or its secure installation cookie."""
    ensure_auth_configured()
    if body.invite:
        invitation = db.query(FarmerInvite).filter_by(
            token_hash=farmer.token_digest(body.invite)).with_for_update().first()
        _, person, dairy = farmer_info(db, invitation)
    else:
        _, invitation, _, person, dairy = resolve('farmer', Lookup(), request, db, lock=True)
    challenge = SimpleNamespace(phone=person.phone, dairy_id=dairy.id, farmer_id=person.id)
    user, _ = farmer.create_farmer_account(db, challenge)
    invitation.used_at = farmer.now()
    db.query(AppInstallHandoff).filter_by(farmer_invite_id=invitation.id, consumed_at=None).update(
        {'consumed_at': ds.now()}, synchronize_session=False)
    db.query(FarmerOtpChallenge).filter_by(invite_id=invitation.id, consumed_at=None).update(
        {'consumed_at': farmer.now()}, synchronize_session=False)
    record_audit(db, dairy.id, user.id, 'farmer_install_link_activated',
                 'customer', person.id, {'invited_by': invitation.created_by})
    result = farmer.issue_passwordless_session(db, response, user, dairy.id, person.id)
    response.delete_cookie(handoff_cookie('farmer'), path=handoff_path('farmer'),
                           httponly=True, secure=ds.secure_cookie(), samesite='strict')
    return result
