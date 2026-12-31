"""Owner/collector setup through private, single-use WhatsApp links.

The invitation token itself is the setup credential. There are no SMS OTPs,
activation codes, or public phone-number-only account claims. Invite issuers
must verify the WhatsApp recipient before sharing the one-use link.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    CenterCollector, Dairy, DairyMembership, PlatformAdministrator,
    StaffActivationInvite, StaffPinState, User,
)
from ..security import OwnerManagerDep, ensure_auth_configured, hash_password
from ..services.audit import record_audit
from ..services.staff_device_hint import set_device_hint
from ..services import device_sessions
from .onboarding import invitation_origin, safe_phone
from .platform_v39 import PlatformDep

admin_router = APIRouter(prefix='/api/platform', tags=['admin staff invitations'])
owner_router = APIRouter(prefix='/api/v3/owner', tags=['owner collector invitations'])
join_router = APIRouter(prefix='/api/staff-activation', tags=['staff activation'])
ROLES = ('OWNER', 'COLLECTOR')
LIFETIME = timedelta(hours=24)


def utc(value):
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def instant():
    return datetime.now(timezone.utc)


def digest(token):
    return hashlib.sha256(token.encode('ascii')).hexdigest()


def member_for(db, dairy_id, user_id, lock=False, role=None):
    q = db.query(DairyMembership, User).join(User, User.id == DairyMembership.user_id).filter(
        DairyMembership.dairy_id == dairy_id, DairyMembership.user_id == user_id,
        DairyMembership.role.in_(ROLES), DairyMembership.active.is_(True), User.active.is_(True))
    if role:
        q = q.filter(DairyMembership.role == role)
    if lock:
        q = q.with_for_update(of=User)
    row = q.first()
    if row is None:
        raise HTTPException(404, 'Existing active dairy owner or collector not found')
    return row


def get_invite(db, token, lock=False):
    q = db.query(StaffActivationInvite).filter_by(token_hash=digest(token))
    if lock:
        q = q.with_for_update()
    invite = q.first()
    if invite is None or invite.used_at is not None or utc(invite.expires_at) <= instant():
        raise HTTPException(410, 'Invitation expired or already used. Request a new link from the administrator.')
    return invite


class PhoneEdit(BaseModel):
    phone: str


@admin_router.get('/dairies/{dairy_id}/staff')
def staff_directory(dairy_id: int, admin: PlatformDep, db: Session = Depends(get_db)):
    dairy = db.query(Dairy).filter_by(id=dairy_id, active=True).first()
    if dairy is None:
        raise HTTPException(404, 'Dairy not found')
    memberships = (db.query(DairyMembership, User).join(User, User.id == DairyMembership.user_id)
                   .filter(DairyMembership.dairy_id == dairy_id,
                           DairyMembership.role.in_(ROLES), DairyMembership.active.is_(True),
                           User.active.is_(True))
                   .order_by(DairyMembership.role.desc(), User.name, User.id).all())
    ids = [u.id for _, u in memberships]
    invitations = (db.query(StaffActivationInvite).filter(StaffActivationInvite.dairy_id == dairy_id,
                     StaffActivationInvite.user_id.in_(ids))
                   .order_by(StaffActivationInvite.id.desc()).all()) if ids else []
    latest = {}
    for invite in invitations:
        latest.setdefault(invite.user_id, invite)
    pins = set(uid for (uid,) in db.query(StaffPinState.user_id).filter(
        StaffPinState.user_id.in_(ids), StaffPinState.pin_enabled_at.isnot(None)).all()) if ids else set()
    assignments = dict(db.query(CenterCollector.user_id, CenterCollector.center_id).filter(
        CenterCollector.dairy_id == dairy_id, CenterCollector.user_id.in_(ids)).all()) if ids else {}
    result = []
    for membership, user in memberships:
        inv = latest.get(user.id)
        status = ('ACTIVE' if user.id in pins else
                  'PENDING' if inv and inv.used_at is None and utc(inv.expires_at) > instant()
                  else 'NOT_INVITED')
        result.append({'user_id': user.id, 'name': user.name,
                       'phone': user.phone or '', 'role': membership.role,
                       'center_id': assignments.get(user.id), 'activation': status,
                       'expires_at': inv.expires_at.isoformat() if status == 'PENDING' else None})
    from ..services.kapat import pending, onboarding_repair_evidence
    return {'setup_repairable': bool(onboarding_repair_evidence(db,dairy.id)), 'setup_pending': pending(db, dairy.id), 'dairy_id': dairy.id, 'dairy_name': dairy.name, 'dairy_code': dairy.dairy_code,
            'owners': [x for x in result if x['role'] == 'OWNER'],
            'collectors': [x for x in result if x['role'] == 'COLLECTOR']}


@admin_router.post('/dairies/{dairy_id}/staff/repair-setup')
def repair_staff_setup(dairy_id: int, admin: PlatformDep, db: Session = Depends(get_db)):
    from ..services.kapat import repair_onboarding
    changed=repair_onboarding(db,dairy_id,admin.id)
    db.commit()
    return {'setup_pending':False,'changed':changed}


@admin_router.put('/dairies/{dairy_id}/staff/{user_id}/phone')
def update_staff_phone(dairy_id: int, user_id: int, body: PhoneEdit,
                       admin: PlatformDep, db: Session = Depends(get_db)):
    member, user = member_for(db, dairy_id, user_id, lock=True)
    phone = safe_phone(body.phone)
    conflict = db.query(User.id).filter(User.phone == phone, User.account_kind == user.account_kind, User.id != user.id).first()
    if conflict:
        raise HTTPException(409, 'Phone already assigned to another account')
    old_phone = user.phone
    if old_phone != phone:
        user.phone = phone
        # Changes in phone number revoke every outstanding invitation.
        db.query(StaffActivationInvite).filter_by(user_id=user_id).filter(
            StaffActivationInvite.used_at.is_(None)).update({'used_at': instant()}, synchronize_session=False)
        record_audit(db, dairy_id, admin.id, 'staff_phone_updated', 'user', user_id,
                     {'role': member.role, 'had_previous_number': bool(old_phone)})
        db.commit()
    return {'ok': True, 'phone': phone}


def issue_staff_invite(dairy_id: int, user_id: int, actor_id: int,
                       response: Response, db: Session, required_role: str | None = None):
    response.headers['Cache-Control'] = 'no-store'
    member, user = member_for(db, dairy_id, user_id, lock=True, role=required_role)
    # Invitations are identity setup, not permission to post financial data.
    from ..services.kapat import pending, onboarding_repair_evidence, repair_onboarding
    if pending(db,dairy_id) and onboarding_repair_evidence(db,dairy_id):
        repair_onboarding(db,dairy_id,actor_id)
    dairy = db.query(Dairy).filter_by(id=dairy_id, active=True).first()
    if not dairy:
        raise HTTPException(404, 'Dairy not found')
    if db.query(PlatformAdministrator.id).filter_by(user_id=user.id, active=True).first():
        raise HTTPException(409, 'Platform administrator credentials cannot be changed through staff activation')
    phone = safe_phone(user.phone or '')
    if member.role == 'COLLECTOR' and not db.query(CenterCollector.id).filter_by(
            dairy_id=dairy_id, user_id=user_id).first():
        raise HTTPException(409, 'Assign the collector to a centre first')
    # Validate the public HTTPS origin before invalidating older invitations.
    origin, local_only = invitation_origin()
    db.query(StaffActivationInvite).filter_by(dairy_id=dairy_id, user_id=user_id).filter(
        StaffActivationInvite.used_at.is_(None)).update({'used_at': instant()}, synchronize_session=False)
    token = secrets.token_urlsafe(36)  # 288 bits
    token_hash = digest(token)
    # Keep the existing non-null database column without sending/using a code.
    legacy_hash = digest(secrets.token_urlsafe(32))
    row = StaffActivationInvite(dairy_id=dairy_id, user_id=user_id, role=member.role,
                                token_hash=token_hash, code_hash=legacy_hash,
                                expires_at=instant() + LIFETIME, attempts=0, created_by=actor_id)
    db.add(row)
    db.flush()
    record_audit(db, dairy_id, actor_id, 'staff_activation_link_created', 'staff_activation_invite', row.id,
                 {'user_id': user.id, 'role': member.role, 'expires_hours': 24})
    db.commit()
    role_path = 'owner' if member.role == 'OWNER' else 'collector'
    url = f'{origin}/{role_path}/activate?invite=1#invite={token}'
    role_mr = 'डेअरी मालक' if member.role == 'OWNER' else 'दूध संकलक'
    if member.role == 'OWNER':
        message = (f'नमस्कार {user.name},\n{dairy.name} · DairyAI ({role_mr}) नवीन PIN सेट करण्यासाठी:\n'
                   f'{url}\n\nनोंदणीकृत मोबाइल: {phone}\n'
                   'लिंक उघडा, नवीन ४ अंकी PIN टाका आणि पुन्हा तोच PIN टाकून खाते सुरू करा. '
                   'नवीन फोन किंवा संगणकावरही चालेल. ॲप आधी इन्स्टॉल करण्याची गरज नाही. '
                   'खाते सुरू झाल्यावर ॲप इन्स्टॉल करा आणि होम स्क्रीन किंवा संगणकावर जोडा. '
                   'लिंक २४ तास वैध आहे आणि एकदाच वापरता येते. '
                   'कृपया हा खासगी मेसेज दुसऱ्याला पाठवू नका.')
    else:
        message = (f'नमस्कार {user.name},\n{dairy.name} · DairyAI ({role_mr}) खाते सुरू करण्यासाठी:\n'
                   f'{url}\n\nनोंदणीकृत मोबाइल: {phone}\n'
                   'लिंक २४ तास वैध आहे आणि एकदाच वापरता येते. ॲप होम स्क्रीनवर जोडा. '
                   'होम स्क्रीनवरून ॲप उघडून तुमचा PIN तयार करा. '
                   'कृपया हा खासगी मेसेज दुसऱ्याला पाठवू नका.')
    return {'phone': phone, 'name': user.name, 'role': member.role, 'url': url,
            'message': message, 'expires_in_hours': 24,
            'local_only': local_only}


@admin_router.post('/dairies/{dairy_id}/staff/{user_id}/invite')
def create_staff_invite(dairy_id: int, user_id: int, admin: PlatformDep,
                        response: Response, db: Session = Depends(get_db)):
    return issue_staff_invite(dairy_id, user_id, admin.id, response, db)


@owner_router.post('/collectors/{user_id}/invite')
def owner_collector_invite(user_id: int, response: Response,
                           context: OwnerManagerDep, db: Session = Depends(get_db)):
    """Owners may invite only collectors belonging to their own dairy."""
    return issue_staff_invite(context.dairy.id, user_id, context.user.id,
                              response, db, required_role='COLLECTOR')


class ActivateIn(BaseModel):
    invite: str = Field(min_length=40, max_length=150)
    pin: str = Field(pattern=r'^(?:\d{4}|\d{6})$')
    confirm_pin: str = Field(pattern=r'^(?:\d{4}|\d{6})$')


def valid_pin(pin, phone):
    if pin != pin[::-1] and (len(set(pin)) > 2) and pin != phone[-len(pin):]:
        sequential = ['0123456789', '9876543210', '1234567890', '0987654321']
        if not any(pin in seq for seq in sequential):
            return True
    return False


class InviteLookup(BaseModel):
    invite: str = Field(min_length=40, max_length=150)


@join_router.post('/info')
def invitation_info(body: InviteLookup, response: Response, db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'no-store'
    row = get_invite(db, body.invite)
    membership, user = member_for(db, row.dairy_id, row.user_id)
    if membership.role != row.role:
        raise HTTPException(410, 'Invitation role changed')
    dairy = db.get(Dairy, row.dairy_id)
    if not dairy or not dairy.active:
        raise HTTPException(410, 'Dairy inactive')
    return {'name': user.name, 'dairy_name': dairy.name, 'dairy_code': dairy.dairy_code,
            'role': row.role, 'expires_at': row.expires_at.isoformat()}


@join_router.post('/activate')
def activate_staff(body: ActivateIn, response: Response, db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'no-store'
    ensure_auth_configured()
    invite = get_invite(db, body.invite, lock=True)
    return activate_invite_row(body, invite, response, db)


def activate_invite_row(body, invite, response, db):
    membership, user = member_for(db, invite.dairy_id, invite.user_id, lock=True)
    if membership.role != invite.role:
        raise HTTPException(410, 'Invitation role changed')
    dairy = db.get(Dairy, invite.dairy_id)
    if not dairy or not dairy.active:
        raise HTTPException(410, 'Dairy inactive')
    # A new staff member may redeem the one-time invitation before rates
    # are published. Account access is independent from rate validation.
    if body.pin != body.confirm_pin:
        raise HTTPException(422, 'PIN confirmation does not match')
    if invite.role == 'OWNER' and len(body.pin) != 4:
        raise HTTPException(422, 'Dairy owner PIN must have exactly four digits')
    if not valid_pin(body.pin, safe_phone(user.phone or '')):
        raise HTTPException(422, 'Use a less predictable 4- or 6-digit PIN')
    # One-time redemption under a row lock: concurrent reuse cannot change PIN.
    user.password_hash = hash_password(body.pin)
    state = db.query(StaffPinState).filter_by(user_id=user.id).with_for_update().first()
    if not state:
        state = StaffPinState(user_id=user.id, pin_enabled_at=instant())
        db.add(state)
    else:
        state.pin_enabled_at = instant()
    state.failed_attempts = 0
    state.locked_until = None
    invite.used_at = instant()
    record_audit(db, dairy.id, user.id, 'staff_pin_activated', 'user', user.id,
                 {'role': invite.role, 'method': 'one_time_whatsapp_invitation'})
    # The invite redemption, PIN and renewable session commit together.
    session = device_sessions.issue(db, response, user, dairy, membership)
    set_device_hint(response, 'owner' if invite.role == 'OWNER' else 'collector', user, dairy)
    return {**session, 'ok': True, 'role': invite.role, 'dairy_code': dairy.dairy_code,
            'phone': user.phone, 'name': user.name, 'dairy_name': dairy.name,
            'login_url': ('/owner/?dairy_code=' if invite.role == 'OWNER' else '/collector/?dairy_code=') + quote(dairy.dairy_code, safe='')}
