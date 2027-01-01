"""Invitation-only farmer registration and low-friction Marathi mobile sign-in.

No public self-registration; a farmer is linked only after controlling their listed
phone number. All admin operations are dairy scoped and audited. SMS transmission
is delegated to an HTTPS webhook configured by the deployer.
"""
from __future__ import annotations

import csv
import json
import ipaddress
import hashlib
import io
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlsplit
from uuid import uuid4
from types import SimpleNamespace

import requests
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (CenterFarmer, Customer, Dairy, DairyCenter, DairyMembership,
                      FarmerInvite, FarmerMasterProfile, FarmerOtpChallenge,
                      FarmerRefreshSession, User, V3FarmerLogin, DeviceAuthSession)
from ..security import OwnerManagerDep, EcosystemDep, create_access_token, hash_password
from .platform_v39 import PlatformDep
from .centers import require_farmer_access
from ..services.audit import record_audit
from ..services.roll_numbers import allocate_roll, next_free_roll, lock_center

router = APIRouter(prefix='/api/v3/onboarding', tags=['farmer onboarding'])
platform_setup_router = APIRouter(prefix='/api/platform', tags=['platform farmer setup'])
PHONE_RE = re.compile(r'^[6-9][0-9]{9}$')
MAX_OTP_ATTEMPTS = 5
OTP_LIFETIME = timedelta(minutes=5)
INVITE_LIFETIME = timedelta(hours=24)
SESSION_LIFETIME = timedelta(days=365)


def now():
    # Naive UTC is deliberately used for portability across SQLite and PostgreSQL.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def safe_phone(value: str) -> str:
    phone = value.strip()
    if not PHONE_RE.fullmatch(phone):
        raise HTTPException(422, 'Enter a valid 10-digit Indian mobile number')
    return phone


def token_digest(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def otp_digest(challenge_id: str, code: str) -> str:
    # A separate OTP pepper is required. The signing secret is not reused.
    pepper = os.getenv('OTP_HASH_PEPPER', '')
    if len(pepper) < 32:
        raise HTTPException(503, 'Configure OTP_HASH_PEPPER (at least 32 characters)')
    return hmac.new(pepper.encode(), f'{challenge_id}:{code}'.encode(), hashlib.sha256).hexdigest()


def allow_farmer_magic_link() -> bool:
    """Use one-time WhatsApp links by default on configured HTTPS deployments.

    This proves control of the *invitation*, not the phone/SIM identity. Owners
    must verify the recipient. A deployment can explicitly disable this with
    FARMER_MAGIC_LINK_ENABLED=0. Public URLs must use HTTPS.
    """
    if os.getenv('FARMER_MAGIC_LINK_ENABLED','1')!='1':
        return False
    try:
        origin,_=invitation_origin()
        parsed=urlsplit(origin)
        return parsed.scheme=='https' or (os.getenv('DAIRYAI_ENV')=='development' and
              parsed.scheme=='http' and parsed.hostname in ('localhost','127.0.0.1'))
    except HTTPException:
        return False


def allow_local_link_claim() -> bool:
    """Explicitly enabled, LAN-only pilot alternative to an SMS provider.

    This is *not* verified-phone authentication. Possession of a one-time
    WhatsApp invitation link grants account access, so NEVER expose publicly.
    """
    if (os.getenv('DAIRYAI_ENV', '').strip().lower() != 'development'
            or os.getenv('LOCAL_FARMER_LINK_ACTIVATION') != '1'):
        return False
    try:
        origin, _ = invitation_origin()
        p = urlsplit(origin)
        return p.scheme == 'http' and (p.hostname == 'localhost' or
            (ipaddress.ip_address(p.hostname).is_private and
             not ipaddress.ip_address(p.hostname).is_unspecified))
    except (ValueError, HTTPException):
        return False


def is_dev_echo() -> bool:
    return os.getenv('DAIRYAI_ENV', 'production').lower() == 'development' and os.getenv('OTP_DEV_ECHO', '') == '1'


def send_otp(phone: str, code: str) -> None:
    if is_dev_echo():
        return
    url = os.getenv('SMS_WEBHOOK_URL', '').strip()
    key = os.getenv('SMS_WEBHOOK_TOKEN', '').strip()
    if not url.startswith('https://') or not key:
        raise HTTPException(503, 'SMS delivery is not configured (HTTPS webhook and token required)')
    try:
        result = requests.post(url,
            json={'mobile': phone, 'message': f'आपला DairyAI OTP: {code}. 5 मिनिटांसाठी वैध. कोणालाही सांगू नका.'},
            headers={'Authorization': f'Bearer {key}'}, timeout=8)
        result.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(503, 'Unable to send OTP. Please retry.') from exc


def invitation_origin() -> tuple[str, bool]:
    """Resolve an owner-configured invitation origin without trusting request Host.

    Missing PUBLIC_APP_BASE_URL is tolerated only in explicit development mode,
    for testing the join flow on the same computer. HTTP is limited to loopback
    and private LAN addresses; every public deployment needs HTTPS.
    """
    environment = os.getenv('DAIRYAI_ENV', 'production').strip().lower()
    configured = os.getenv('PUBLIC_APP_BASE_URL', '').strip()
    if not configured and environment == 'development':
        configured = 'http://localhost:8000'
    try:
        parsed = urlsplit(configured)
        # A base URL is an ORIGIN, not a page URL or a URL containing credentials.
        if (not parsed.hostname or not parsed.netloc or parsed.username is not None
                or parsed.password is not None or parsed.path not in ('', '/')
                or parsed.query or parsed.fragment or any(c.isspace() for c in configured)):
            raise ValueError('Not an origin')
        _ = parsed.port  # Check invalid port syntax before returning the URL.
        if parsed.scheme == 'https':
            return configured.rstrip('/'), False
        if parsed.scheme == 'http' and environment == 'development':
            host = parsed.hostname.lower()
            try:
                address = ipaddress.ip_address(host)
                allowed = (address.is_loopback or address.is_private) and not (
                    address.is_unspecified or address.is_multicast or address.is_reserved)
                same_device_only = address.is_loopback
            except ValueError:
                allowed = host == 'localhost'
                same_device_only = allowed
            if allowed:
                return configured.rstrip('/'), same_device_only
    except ValueError:
        pass
    raise HTTPException(503,
        'Configure PUBLIC_APP_BASE_URL as an HTTPS origin; for local testing set '
        'DAIRYAI_ENV=development (defaults to http://localhost:8000).')


def active_farmer(db: Session, dairy_id: int, farmer_id: int) -> Customer:
    farmer = db.query(Customer).filter_by(dairy_id=dairy_id, id=farmer_id, active=True).first()
    if farmer is None:
        raise HTTPException(404, 'Farmer is not active in this dairy')
    return farmer


def lock_phone(db: Session, phone: str, instant: datetime) -> None:
    recent = (db.query(FarmerOtpChallenge)
              .filter(FarmerOtpChallenge.phone == phone,
                      FarmerOtpChallenge.issued_at >= instant - timedelta(minutes=15))
              .order_by(FarmerOtpChallenge.issued_at.desc()).all())
    if recent and instant - recent[0].issued_at < timedelta(seconds=60):
        raise HTTPException(429, 'Please wait one minute before requesting another OTP')
    if len(recent) >= 5:
        raise HTTPException(429, 'Too many OTP requests. Try again later')


def fixed_demo_farmer_otp(db: Session, dairy_id: int, farmer_id: int, phone: str) -> str | None:
    """Explicitly enabled local demo only, scoped to two DC1 test farmer accounts.

    Do not create a generic OTP bypass: identity, dairy, phone and environment
    must all agree, and the normal challenge expiry/attempt limit still applies.
    """
    if (os.getenv('DAIRYAI_ENV', '').lower() != 'development'
            or os.getenv('OTP_DEV_ECHO') != '1'
            or os.getenv('DAIRYAI_DEMO_FIXED_OTP_ENABLED') != '1'):
        return None
    code = os.getenv('DAIRYAI_DEMO_FIXED_OTP', '123456')
    if not re.fullmatch(r'[0-9]{6}', code):
        raise HTTPException(503, 'DAIRYAI_DEMO_FIXED_OTP must be exactly six digits')
    dairy = db.get(Dairy, dairy_id)
    farmer = db.query(Customer).filter_by(id=farmer_id, dairy_id=dairy_id, active=True).first()
    expected = {'DEMO-NIKHIL': '8805926634', 'DEMO-02': '7020444988'}
    if (dairy is not None and dairy.active and dairy.dairy_code.upper() == 'DC1'
            and farmer is not None and farmer.phone == phone
            and expected.get(farmer.code) == phone):
        return code
    return None


def issue_challenge(db: Session, dairy_id: int, farmer_id: int, phone: str,
                    invite_id: int | None = None):
    instant = now()
    lock_phone(db, phone, instant)
    challenge_id = str(uuid4())
    code = fixed_demo_farmer_otp(db, dairy_id, farmer_id, phone) or f'{secrets.randbelow(1_000_000):06d}'
    challenge = FarmerOtpChallenge(id=challenge_id, phone=phone, dairy_id=dairy_id,
        farmer_id=farmer_id, invite_id=invite_id, issued_at=instant,
        expires_at=instant + OTP_LIFETIME, code_hash=otp_digest(challenge_id, code),
        attempts=0)
    db.add(challenge)
    db.commit()
    try:
        send_otp(phone, code)
    except HTTPException:
        challenge.consumed_at = now()
        db.commit()
        raise
    result = {'challenge_id': challenge_id, 'expires_in_seconds': 300}
    if is_dev_echo():
        result['dev_otp'] = code  # only when explicitly enabled in development
    return result


def require_setup_manager(context):
    """Only authenticated platform admins can provision mobile accounts.

    Dairy owners retain milk/register operations, not app enrollment. This
    deliberately rejects old owner-scoped onboarding API routes.
    """
    if not getattr(context, 'platform_admin', False):
        raise HTTPException(403, 'Only the platform administrator can manage app onboarding')


def platform_context(dairy_id: int, admin: User, db: Session):
    dairy = db.get(Dairy, dairy_id)
    if dairy is None or not dairy.active:
        raise HTTPException(404, 'Dairy not found or inactive')
    return SimpleNamespace(dairy=dairy, user=admin, platform_admin=True)


class FarmerQuickCreate(BaseModel):
    whatsapp_phone: str | None = Field(default=None, max_length=20)
    name: str = Field(min_length=2, max_length=120)
    phone: str
    village: str = Field(default='', max_length=100)
    code: str | None = Field(default=None, max_length=30)
    center_id: int | None = Field(default=None, ge=1)


class FarmerContact(BaseModel):
    whatsapp_phone: str | None = Field(default=None, max_length=20)
    name: str = Field(min_length=2, max_length=120)
    phone: str
    village: str = Field(default='', max_length=100)


class StatusChange(BaseModel):
    active: bool


@router.get('/admin/farmers')
def admin_farmers(context: OwnerManagerDep, db: Session = Depends(get_db),
                  q: str = '', include_inactive: bool = True,
                  limit: int = 50, offset: int = 0):
    require_setup_manager(context)
    if len(q) > 80 or not 1 <= limit <= 100 or not 0 <= offset <= 100000:
        raise HTTPException(422, 'Invalid pagination or search query')
    query = db.query(Customer).filter(Customer.dairy_id == context.dairy.id)
    if not include_inactive:
        query = query.filter(Customer.active.is_(True))
    if q.strip():
        pattern = '%' + q.strip().replace('%', r'\%').replace('_', r'\_') + '%'
        query = query.filter(or_(Customer.name.ilike(pattern, escape='\\'),
                                 Customer.code.ilike(pattern, escape='\\'),
                                 Customer.phone.ilike(pattern, escape='\\')))
    count = query.count()
    farmers = query.order_by(Customer.id.desc()).offset(offset).limit(limit).all()
    return {'total': count, 'farmers': [
        {'id': f.id, 'code': f.code, 'name': f.name, 'phone': f.phone,
         'village': f.village, 'whatsapp_phone': f.whatsapp_phone, 'active': bool(f.active)} for f in farmers]}


@router.get('/admin/centers')
def admin_centers(context: OwnerManagerDep, db: Session = Depends(get_db)):
    require_setup_manager(context)
    rows = db.query(DairyCenter).filter_by(dairy_id=context.dairy.id, active=True).order_by(DairyCenter.name).all()
    return {'centers': [{'id': r.id, 'name': r.name} for r in rows]}


@router.post('/admin/farmers', status_code=201)
def quick_create(body: FarmerQuickCreate, context: OwnerManagerDep, db: Session = Depends(get_db)):
    require_setup_manager(context)
    phone = safe_phone(body.phone)
    whatsapp_phone = safe_phone(body.whatsapp_phone) if body.whatsapp_phone else None
    from ..services.farmer_contacts import require_unique_farmer_phone
    phone=require_unique_farmer_phone(db,context.dairy.id,phone)
    centers = db.query(DairyCenter.id).filter_by(dairy_id=context.dairy.id, active=True).all()
    center_ids = {row[0] for row in centers}
    center_id = body.center_id or (next(iter(center_ids)) if len(center_ids) == 1 else None)
    if center_ids and center_id not in center_ids:
        raise HTTPException(422, 'Choose a valid collection center')
    if center_id is not None:
        code = allocate_roll(db,context.dairy.id,center_id,body.code or '')
    else:
        used={str(row[0]).upper() for row in db.query(Customer.code).filter_by(
            dairy_id=context.dairy.id,center_id=None,active=True).all()}
        code=(body.code or '').strip().upper() or next_free_roll(used)
        if code in used: raise HTTPException(409,'Roll already used by an unassigned farmer')
    farmer = Customer(dairy_id=context.dairy.id,center_id=center_id,code=code,
                      name=body.name.strip(), phone=phone, whatsapp_phone=whatsapp_phone, village=body.village.strip(),active=True)
    try:
        db.add(farmer)
        db.flush()
        db.add(FarmerMasterProfile(dairy_id=context.dairy.id,farmer_id=farmer.id,
                                   milk_category='COW1',bachat_per_litre=0))
        if center_id is not None:
            db.add(CenterFarmer(dairy_id=context.dairy.id, center_id=center_id, farmer_id=farmer.id))
        record_audit(db,context.dairy.id,context.user.id,'farmer_quick_added','customer',farmer.id,
                     {'center_id':center_id})
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Farmer record already exists') from exc
    return {'id': farmer.id, 'code': farmer.code, 'name': farmer.name}


@router.post('/admin/farmers/import')
async def bulk_import(context: OwnerManagerDep, file: UploadFile = File(...),
                      db: Session = Depends(get_db)):
    """Import up to 1000 farmers atomically; rejects duplicates before writing."""
    require_setup_manager(context)
    payload = await file.read(512_001)
    if len(payload) > 512_000:
        raise HTTPException(413, 'CSV is too large (max 500 KB)')
    try:
        reader = csv.DictReader(io.StringIO(payload.decode('utf-8-sig'), newline=''))
        if not reader.fieldnames or not {'name', 'phone'} <= set(reader.fieldnames):
            raise ValueError('CSV columns must include name and phone')
        rows = list(reader)
        if not 1 <= len(rows) <= 1000:
            raise ValueError('Upload between 1 and 1000 farmers')
        if not all(row and set(row)==set(reader.fieldnames) and None not in row for row in rows):
            raise ValueError('Some CSV rows have missing or extra columns')
    except (UnicodeDecodeError, csv.Error, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    from ..services.farmer_contacts import lock_farmer_contacts, normalized_phone
    lock_farmer_contacts(db,context.dairy.id)
    centers = {c.id for c in db.query(DairyCenter).filter_by(dairy_id=context.dairy.id,active=True).all()}
    known = db.query(Customer.center_id, Customer.code, Customer.phone).filter(
        Customer.dairy_id==context.dairy.id,Customer.active.is_(True)).all()
    known_codes = {(center_id,code.upper()) for center_id,code,_ in known}
    active_phones = {normalized_phone(phone) for _,phone in db.query(Customer.code,Customer.phone).filter_by(
        dairy_id=context.dairy.id,active=True).all() if phone}
    seen_phones,seen_codes=set(),set()
    prepared=[]
    errors=[]
    for idx,line in enumerate(rows,start=2):
        try:
            phone=safe_phone(line.get('phone') or '')
            name=(line.get('name') or '').strip()
            if len(name)<2 or len(name)>120:
                raise ValueError('Farmer name must contain 2–120 characters')
            center_value=(line.get('center_id') or '').strip()
            center_id=int(center_value) if center_value else (next(iter(centers)) if len(centers)==1 else None)
            if centers and center_id not in centers:
                raise ValueError('Choose a valid center_id')
            code=(line.get('code') or '').strip().upper()
            if code and (len(code)>30 or (center_id,code) in known_codes or (center_id,code) in seen_codes):
                raise ValueError('Duplicate or invalid farmer roll in this centre')
            if phone in active_phones or phone in seen_phones:
                raise ValueError('Mobile number already belongs to an active farmer')
            if len((line.get('village') or '').strip())>100:
                raise ValueError('Village name too long')
            seen_phones.add(phone)
            if code:seen_codes.add((center_id,code))
            prepared.append((name,phone,code,center_id,(line.get('village') or '').strip()))
        except (HTTPException,ValueError,TypeError) as exc:
            errors.append({'line':idx,'error':str(getattr(exc,'detail',exc))})
    if errors:
        return {'imported':0,'errors':errors[:30],'total_errors':len(errors)}
    try:
        # Keep centre locks in stable order to avoid cross-centre deadlocks.
        for cid in sorted({cid for _,_,_,cid,_ in prepared if cid is not None}):
            from ..services.roll_numbers import lock_center
            lock_center(db,context.dairy.id,cid)
        for name,phone,code,center_id,village in prepared:
            if center_id is not None:
                roll=allocate_roll(db,context.dairy.id,center_id,code)
            else:
                used={str(x[0]).upper() for x in db.query(Customer.code).filter_by(
                    dairy_id=context.dairy.id,center_id=None,active=True).all()}
                roll=code or next_free_roll(used)
                if roll in used: raise HTTPException(409,'Duplicate farmer roll without centre')
            farmer=Customer(dairy_id=context.dairy.id,center_id=center_id,code=roll,
                            name=name,phone=phone,village=village,active=True)
            db.add(farmer);db.flush()
            db.add(FarmerMasterProfile(dairy_id=context.dairy.id,farmer_id=farmer.id,
                                       milk_category='COW1',bachat_per_litre=0))
            if center_id is not None:
                db.add(CenterFarmer(dairy_id=context.dairy.id,center_id=center_id,farmer_id=farmer.id))
        record_audit(db,context.dairy.id,context.user.id,'farmer_bulk_import','dairy',context.dairy.id,
                     {'count':len(prepared)})
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'CSV import conflicts with an existing farmer record') from exc
    return {'imported':len(prepared),'errors':[],'total_errors':0}


@router.put('/admin/farmers/{farmer_id}')
def quick_update(farmer_id: int, body: FarmerContact, context: OwnerManagerDep,
                 db: Session = Depends(get_db)):
    require_setup_manager(context)
    from ..services.farmer_contacts import lock_farmer_contacts, require_unique_farmer_phone
    lock_farmer_contacts(db,context.dairy.id)
    farmer = active_farmer(db, context.dairy.id, farmer_id)
    phone = require_unique_farmer_phone(db,context.dairy.id,safe_phone(body.phone),farmer_id=farmer_id,previous=farmer.phone or '')
    old_phone = farmer.phone
    farmer.name = body.name.strip()
    farmer.phone = phone
    farmer.whatsapp_phone = safe_phone(body.whatsapp_phone) if body.whatsapp_phone else None
    farmer.village = body.village.strip()
    if old_phone != phone:
        # Old phone must never keep farmer access after a correction.
        deactivate_farmer_login(db,context.dairy.id, farmer_id)
    record_audit(db,context.dairy.id,context.user.id,'farmer_quick_updated','customer',farmer_id,
                 {'phone_changed':old_phone != phone})
    db.commit()
    return {'id':farmer.id,'name':farmer.name,'phone':farmer.phone}


def deactivate_farmer_login(db: Session, dairy_id: int, farmer_id: int):
    links = db.query(V3FarmerLogin).filter_by(dairy_id=dairy_id,farmer_id=farmer_id).all()
    for link in links:
        membership = db.query(DairyMembership).filter_by(dairy_id=dairy_id,user_id=link.user_id,role='FARMER').first()
        if membership:
            membership.active = False
        # A v459 device must not be able to migrate after access is revoked,
        # even if the same farmer/phone is subsequently reactivated.
        db.query(DeviceAuthSession).filter_by(dairy_id=dairy_id,user_id=link.user_id,
            role='FARMER',revoked_at=None).update({'revoked_at':now()},synchronize_session=False)
    db.query(FarmerRefreshSession).filter_by(dairy_id=dairy_id,farmer_id=farmer_id).update(
        {'revoked_at':now()},synchronize_session=False)
    db.query(FarmerInvite).filter_by(dairy_id=dairy_id,farmer_id=farmer_id,used_at=None).update(
        {'used_at':now()},synchronize_session=False)
    db.query(FarmerOtpChallenge).filter_by(dairy_id=dairy_id,farmer_id=farmer_id,consumed_at=None).update(
        {'consumed_at':now()},synchronize_session=False)


@router.put('/admin/farmers/{farmer_id}/status')
def change_status(farmer_id:int, body:StatusChange, context:OwnerManagerDep,
                  db:Session=Depends(get_db)):
    require_setup_manager(context)
    from ..services.farmer_contacts import lock_farmer_contacts, require_unique_farmer_phone
    lock_farmer_contacts(db,context.dairy.id)
    farmer = db.query(Customer).filter_by(dairy_id=context.dairy.id,id=farmer_id).first()
    if not farmer:
        raise HTTPException(404,'Farmer not found in this dairy')
    old_code=farmer.code
    if body.active and not farmer.active:
        require_unique_farmer_phone(db,context.dairy.id,farmer.phone,farmer_id=farmer.id,activating=True)
        if farmer.center_id is not None:
            farmer.code=allocate_roll(db,context.dairy.id,farmer.center_id,farmer.code,
                                      exclude_id=farmer.id,reallocate_on_conflict=True)
        else:
            used={str(r[0]).upper() for r in db.query(Customer.code).filter(
                Customer.dairy_id==context.dairy.id,Customer.center_id.is_(None),
                Customer.active.is_(True),Customer.id!=farmer.id).all()}
            if farmer.code.upper() in used: farmer.code=next_free_roll(used)
    farmer.active = body.active
    if not body.active:
        deactivate_farmer_login(db,context.dairy.id,farmer_id)
    record_audit(db,context.dairy.id,context.user.id,
                 'farmer_reactivated' if body.active else 'farmer_deactivated',
                 'customer',farmer_id,{'old_roll':old_code,'new_roll':farmer.code})
    try: db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Roll was allocated by another farmer; retry') from exc
    return {'id':farmer_id,'code':farmer.code,'active':body.active,
            'message':'History and financial records preserved'}


def _issue_farmer_invitation(farmer: Customer, context, db: Session):
    """Single audited, short-lived invitation path for platform and dairy staff.

    Inviting never bypasses the existing activation/OTP policy. It is scoped to
    the owner/manager dairy or a collector's assigned centre by the caller.
    """
    phone = safe_phone(farmer.phone or '')
    if db.query(Customer).filter(Customer.dairy_id==context.dairy.id, Customer.phone==phone,
             Customer.id!=farmer.id, Customer.active.is_(True)).first():
        raise HTTPException(409,'Phone number is shared by multiple farmers; verify before inviting')
    public_origin, local_only = invitation_origin()
    instant = now()
    # Only the newest invitation can work. Invalidate old OTP challenges too.
    for pending in db.query(FarmerInvite).filter_by(dairy_id=context.dairy.id,
            farmer_id=farmer.id,used_at=None).all():
        pending.used_at = instant
        db.query(FarmerOtpChallenge).filter_by(invite_id=pending.id,consumed_at=None).update(
            {'consumed_at':instant},synchronize_session=False)
    raw = secrets.token_urlsafe(32)
    db.add(FarmerInvite(dairy_id=context.dairy.id,farmer_id=farmer.id,
                        created_by=context.user.id,token_hash=token_digest(raw),
                        recipient_phone=phone,expires_at=instant+INVITE_LIFETIME))
    record_audit(db,context.dairy.id,context.user.id,'farmer_invited','customer',farmer.id,{})
    db.commit()
    return {'phone':phone,'url':f'{public_origin}/farmer/activate?invite={quote(raw)}',
            'expires_in_hours':24,'name':farmer.name,'local_only':local_only,
            'lan_only':public_origin.startswith('http://') and not local_only,
            'local_link_activation':allow_local_link_claim(),
            'magic_link_activation':allow_farmer_magic_link()}


@router.post('/admin/farmers/{farmer_id}/invite')
def invite(farmer_id:int, request:Request, context:OwnerManagerDep, db:Session=Depends(get_db)):
    require_setup_manager(context)
    farmer = active_farmer(db, context.dairy.id, farmer_id)
    return _issue_farmer_invitation(farmer, context, db)


@router.post('/staff/farmers/{farmer_id}/invite')
def staff_invite_farmer(farmer_id:int, ctx:EcosystemDep, db:Session=Depends(get_db)):
    """Owner/manager may invite dairy farmers; collectors only their centre's farmers.

    Only an existing, active farmer with a valid unique registered phone can be
    invited. Reusing the existing issuer preserves link expiry and auditing.
    """
    if ctx.membership.role not in ('OWNER', 'MANAGER', 'COLLECTOR'):
        raise HTTPException(403, 'Dairy staff role required')
    farmer = require_farmer_access(db, ctx, farmer_id)
    return _issue_farmer_invitation(farmer, ctx, db)


@router.get('/login-mode', include_in_schema=False)
def farmer_login_mode():
    # Never ask farmers for an SMS code on the hosted PWA. The one-time
    # invitation plus the renewable device session are the supported flows.
    return {'mode': 'invite', 'available':allow_farmer_magic_link() or allow_local_link_claim()}


@router.get('/invite/preview')
def invite_preview(invite: str, response:Response, db: Session=Depends(get_db)):
    response.headers['Cache-Control']='no-store'
    if len(invite)>200:
        raise HTTPException(404,'Invitation not available')
    row = db.query(FarmerInvite).filter_by(token_hash=token_digest(invite),used_at=None).first()
    if not row or row.expires_at <= now():
        raise HTTPException(404,'Invitation expired or already used')
    farmer = active_farmer(db,row.dairy_id,row.farmer_id)
    dairy = db.get(Dairy,row.dairy_id)
    if not row.recipient_phone or row.recipient_phone != farmer.phone:
        raise HTTPException(404, 'Invitation no longer valid')
    return {'dairy':dairy.name,'farmer_name':farmer.name,'phone_last4':row.recipient_phone[-4:],
            'local_link_activation':allow_local_link_claim(),
            'magic_link_activation':allow_farmer_magic_link()}


class OtpStart(BaseModel):
    phone: str
    invite: str | None = Field(default=None,max_length=200)
    dairy_code: str | None = Field(default=None,max_length=40)


@router.post('/otp/start')
def otp_start(body:OtpStart,db:Session=Depends(get_db)):
    if os.getenv('FARMER_SMS_OTP_ENABLED','0') != '1':
        raise HTTPException(410, 'SMS codes are disabled. Open your private dairy invitation link instead')
    phone = safe_phone(body.phone)
    if body.invite:
        item=db.query(FarmerInvite).filter_by(token_hash=token_digest(body.invite),used_at=None).first()
        if not item or item.expires_at<=now():
            raise HTTPException(400,'Invitation expired. Ask the dairy for a new link')
        farmer=active_farmer(db,item.dairy_id,item.farmer_id)
        if item.recipient_phone!=phone or farmer.phone!=phone:
            raise HTTPException(403,'Number does not match dairy records. Ask the owner to correct it')
        return issue_challenge(db,item.dairy_id,farmer.id,phone,item.id)
    # Returning generic errors for unknown phones avoids exposing private farmer lists.
    linked=(db.query(V3FarmerLogin,Customer,DairyMembership,Dairy)
        .join(Customer,(Customer.id==V3FarmerLogin.farmer_id)&(Customer.dairy_id==V3FarmerLogin.dairy_id))
        .join(DairyMembership,(DairyMembership.dairy_id==V3FarmerLogin.dairy_id)&
              (DairyMembership.user_id==V3FarmerLogin.user_id))
        .join(Dairy,Dairy.id==V3FarmerLogin.dairy_id)
        .join(User,User.id==V3FarmerLogin.user_id)
        .filter(User.phone==phone,Customer.phone==phone,Customer.active.is_(True),
                DairyMembership.active.is_(True),DairyMembership.role=='FARMER',
                Dairy.active.is_(True)).all())
    if body.dairy_code:
        linked=[x for x in linked if x[3].dairy_code.casefold()==body.dairy_code.casefold()]
    if len(linked)!=1:
        # In PRIVATE development only, repair the V3.20 demo bootstrap gap: a
        # seeded farmer may not yet have a V3FarmerLogin. Require exact DC1
        # dairy, roll and phone, and reject ambiguous farmer/phone ownership.
        if not body.dairy_code or body.dairy_code.strip().upper() == 'DC1':
            dairy = db.query(Dairy).filter_by(dairy_code='DC1', active=True).first()
            if dairy is not None:
                matches = db.query(Customer).filter_by(
                    dairy_id=dairy.id, phone=phone, active=True).all()
                if len(matches) == 1 and fixed_demo_farmer_otp(
                        db, dairy.id, matches[0].id, phone) is not None:
                    # Only inspect the separate farmer account.
                    user = db.query(User).filter_by(phone=phone, account_kind="FARMER").first()
                    if user is not None and db.query(DairyMembership).filter(
                            DairyMembership.user_id == user.id,
                            DairyMembership.role != 'FARMER').first():
                        raise HTTPException(409, 'This phone belongs to a staff account')
                    return issue_challenge(db, dairy.id, matches[0].id, phone)
        # Keep response shape independent of whether the number was registered.
        return {'challenge_id':str(uuid4()),'expires_in_seconds':300}
    link,farmer,_,dairy=linked[0]
    return issue_challenge(db,dairy.id,farmer.id,phone)


class OtpVerify(BaseModel):
    challenge_id: str = Field(max_length=36)
    code: str = Field(min_length=6,max_length=6)


def create_farmer_account(db:Session,challenge:FarmerOtpChallenge):
    farmer=active_farmer(db,challenge.dairy_id,challenge.farmer_id)
    user=db.query(User).filter_by(phone=challenge.phone, account_kind="FARMER").first()
    if user is None:
        user=User(name=farmer.name,phone=challenge.phone,account_kind="FARMER",
                  password_hash=hash_password(secrets.token_urlsafe(40)),active=True)
        db.add(user)
        db.flush()
    if not user.active:
        raise HTTPException(403,'Account is disabled')
    if db.query(DairyMembership).filter(DairyMembership.user_id == user.id,
                                      DairyMembership.role != 'FARMER').first():
        raise HTTPException(409, 'This phone belongs to a staff account')
    membership=db.query(DairyMembership).filter_by(dairy_id=challenge.dairy_id,user_id=user.id).first()
    if membership is not None and membership.role!='FARMER':
        raise HTTPException(409,'This number belongs to a staff account; contact the dairy')
    if not membership:
        membership=DairyMembership(dairy_id=challenge.dairy_id,user_id=user.id,role='FARMER',active=True)
        db.add(membership)
    else:
        membership.active=True
    previous=db.query(V3FarmerLogin).filter_by(dairy_id=challenge.dairy_id,farmer_id=farmer.id).first()
    if previous and previous.user_id!=user.id:
        prev_member=db.query(DairyMembership).filter_by(dairy_id=challenge.dairy_id,user_id=previous.user_id,role='FARMER').first()
        if prev_member:
            prev_member.active=False
        db.delete(previous)
        db.flush()
        previous=None
    own=db.query(V3FarmerLogin).filter_by(dairy_id=challenge.dairy_id,user_id=user.id).first()
    if own and own.farmer_id!=farmer.id:
        raise HTTPException(409,'This phone is already linked to a different farmer')
    if previous is None and own is None:
        db.add(V3FarmerLogin(dairy_id=challenge.dairy_id,user_id=user.id,farmer_id=farmer.id))
    return user,farmer


def set_refresh_cookie(response:Response,value:str):
    response.set_cookie('dairyai_farmer_device', value, httponly=True,
                        secure=(os.getenv('DAIRYAI_ENV','production')!='development' or
                                os.getenv('PUBLIC_APP_BASE_URL','').startswith('https://')),
                        samesite='lax', path='/', max_age=int(SESSION_LIFETIME.total_seconds()))
    response.set_cookie('dairyai_farmer_refresh', value,httponly=True,
                        secure=(os.getenv('DAIRYAI_ENV','production')!='development' or
                                os.getenv('PUBLIC_APP_BASE_URL','').startswith('https://')),
                        samesite='strict',path='/api/v3/onboarding/session',
                        max_age=int(SESSION_LIFETIME.total_seconds()))


def issue_passwordless_session(db: Session, response: Response, user: User,
                               dairy_id: int, farmer_id: int):
    """Issue a durable farmer credential only after trusted account verification."""
    raw = secrets.token_urlsafe(48)
    db.add(FarmerRefreshSession(token_hash=token_digest(raw), user_id=user.id,
            dairy_id=dairy_id, farmer_id=farmer_id, expires_at=now()+SESSION_LIFETIME))
    result = {'access_token': create_access_token(user.id, dairy_id,
                password_hash=user.password_hash), 'token_type': 'bearer',
              'role': 'FARMER',
              'identity': {'role':'FARMER','dairy_id':dairy_id,
                           'user_id':user.id,'farmer_id':farmer_id}}
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Farmer account changed. Please retry') from exc
    set_refresh_cookie(response, raw)
    response.headers['Cache-Control'] = 'no-store'
    return result


@router.post('/otp/verify')
def otp_verify(body:OtpVerify,response:Response,db:Session=Depends(get_db)):
    challenge=db.query(FarmerOtpChallenge).filter_by(id=body.challenge_id).with_for_update().first()
    if not re.fullmatch(r'[0-9]{6}', body.code):
        raise HTTPException(401,'Invalid or expired OTP')
    instant = now()
    if (challenge is None or challenge.consumed_at is not None
            or challenge.expires_at <= instant or challenge.attempts >= MAX_OTP_ATTEMPTS):
        raise HTTPException(401, 'Invalid or expired OTP')
    challenge.attempts += 1
    if not hmac.compare_digest(challenge.code_hash, otp_digest(challenge.id, body.code)):
        if challenge.attempts >= MAX_OTP_ATTEMPTS:
            challenge.consumed_at = instant
        db.commit()  # Failed attempts must survive an HTTP exception.
        raise HTTPException(401, 'Invalid or expired OTP')
    if challenge.invite_id:
        item=db.query(FarmerInvite).filter_by(id=challenge.invite_id,used_at=None).with_for_update().first()
        if not item or item.expires_at <= instant:
            raise HTTPException(401,'Invitation expired. Ask the dairy to resend it')
        farmer = active_farmer(db,item.dairy_id,item.farmer_id)
        if (item.dairy_id != challenge.dairy_id or item.farmer_id != challenge.farmer_id
                or item.recipient_phone != challenge.phone or farmer.phone != challenge.phone):
            raise HTTPException(401, 'Invitation recipient changed; request a new link')
        item.used_at=now()
    user,farmer=create_farmer_account(db,challenge)
    challenge.consumed_at=now()
    raw=secrets.token_urlsafe(48)
    db.add(FarmerRefreshSession(token_hash=token_digest(raw),user_id=user.id,
        dairy_id=challenge.dairy_id,farmer_id=farmer.id,
        expires_at=now()+SESSION_LIFETIME))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409,'Farmer account changed. Please retry') from exc
    set_refresh_cookie(response,raw)
    return {'access_token':create_access_token(user.id,challenge.dairy_id,password_hash=user.password_hash),
            'token_type':'bearer','role':'FARMER'}


def reject_farmer_refresh(request: Request, reason: str, detail: str):
    # A fixed reason code is safe for support logs; never log cookies, phone
    # numbers, bearer tokens, invitation links or arbitrary exception text.
    request.scope['dairyai_farmer_session_reason'] = reason
    raise HTTPException(401, detail, headers={
        'X-Farmer-Session-Reason': reason, 'Cache-Control': 'no-store'})


def valid_refresh(request:Request,db:Session):
    from ..services.farmer_session_credentials import select_farmer_credential
    session, cookie_name, reason = select_farmer_credential(
        request.cookies, lambda raw: db.query(FarmerRefreshSession).filter_by(
            token_hash=token_digest(raw)).with_for_update().first())
    if not session:
        reject_farmer_refresh(request, reason, 'Sign in required' if reason=='missing_cookie' else 'Session expired')
    # Carry only the selected cookie name, never the secret, in request scope.
    request.scope['dairyai_farmer_refresh_cookie_name'] = cookie_name
    if session.revoked_at:
        reject_farmer_refresh(request, 'revoked', 'Session expired')
    if session.expires_at<=now():
        reject_farmer_refresh(request, 'expired', 'Session expired')
    farmer=db.query(Customer).filter_by(id=session.farmer_id,dairy_id=session.dairy_id,active=True).first()
    user=db.get(User,session.user_id)
    member=db.query(DairyMembership).filter_by(dairy_id=session.dairy_id,user_id=session.user_id,
                                                 role='FARMER',active=True).first()
    link=db.query(V3FarmerLogin).filter_by(dairy_id=session.dairy_id,farmer_id=session.farmer_id,
                                            user_id=session.user_id).first()
    if not farmer or not user or not user.active or not member or not link or farmer.phone!=user.phone:
        session.revoked_at=now()
        db.commit()
        reason = 'phone_changed' if farmer and user and farmer.phone!=user.phone else 'account_inactive'
        reject_farmer_refresh(request, reason, 'Farmer no longer active')
    if not db.query(Dairy.id).filter_by(id=session.dairy_id,active=True).first():
        reject_farmer_refresh(request, 'dairy_inactive', 'Dairy is inactive')
    return session


class LocalLinkClaim(BaseModel):
    invite: str = Field(min_length=20, max_length=200)


@router.post('/invite/activate')
def claim_farmer_magic_link(body: LocalLinkClaim, response: Response,
                            db: Session = Depends(get_db)):
    """One-use link login for admin-approved WhatsApp enrollment (no SMS cost).

    Token is ~256 bits, hashed in DB; the GET preview never activates because
    messaging clients and security scanners may prefetch links. Successful
    activation issues the existing rolling one-year refresh cookie.
    """
    if not allow_farmer_magic_link():
        raise HTTPException(404,'WhatsApp link activation is not configured')
    instant=now()
    invitation=(db.query(FarmerInvite).filter_by(token_hash=token_digest(body.invite),
        used_at=None).with_for_update().first())
    if invitation is None or invitation.expires_at<=instant:
        raise HTTPException(401,'Link expired or already activated. Ask admin for a new one')
    farmer=active_farmer(db,invitation.dairy_id,invitation.farmer_id)
    dairy=db.get(Dairy,invitation.dairy_id)
    if not dairy or not dairy.active or invitation.recipient_phone!=farmer.phone:
        raise HTTPException(401,'Invitation has changed; request a new link')
    # Link possession is the deliberate alternative to receiving an SMS OTP.
    challenge=SimpleNamespace(phone=farmer.phone,dairy_id=invitation.dairy_id,farmer_id=farmer.id)
    user,_=create_farmer_account(db,challenge)
    invitation.used_at=instant
    raw=secrets.token_urlsafe(48)
    db.add(FarmerRefreshSession(token_hash=token_digest(raw),user_id=user.id,
        dairy_id=invitation.dairy_id,farmer_id=farmer.id,expires_at=instant+SESSION_LIFETIME))
    db.query(FarmerOtpChallenge).filter_by(invite_id=invitation.id,consumed_at=None).update(
        {'consumed_at':instant},synchronize_session=False)
    record_audit(db,invitation.dairy_id,user.id,'farmer_magic_link_activated',
                 'customer',farmer.id,{'invited_by':invitation.created_by})
    try:db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409,'Invitation already used. Ask admin for a new link') from exc
    set_refresh_cookie(response,raw)
    response.headers['Cache-Control']='no-store'
    return {'access_token':create_access_token(user.id,invitation.dairy_id,password_hash=user.password_hash),
        'token_type':'bearer','role':'FARMER','verification':'INVITE_LINK'}


@router.post('/invite/local-claim', include_in_schema=False)
def claim_local_invitation(body: LocalLinkClaim, response: Response,
                           db: Session = Depends(get_db)):
    """Local-LAN pilot only. This is possession-of-link, NOT verified SMS login.

    Disallowed by default and on every public HTTPS deployment. Single-use,
    locked invite with short expiry; existing farmer refresh sessions are reused.
    """
    if not allow_local_link_claim():
        raise HTTPException(404, 'Not available')
    instant = now()
    item = (db.query(FarmerInvite).filter_by(token_hash=token_digest(body.invite), used_at=None)
            .with_for_update().first())
    if item is None or item.expires_at <= instant:
        raise HTTPException(401, 'Invitation expired or already used')
    farmer = active_farmer(db, item.dairy_id, item.farmer_id)
    if item.recipient_phone != farmer.phone:
        raise HTTPException(401, 'Invitation recipient changed')
    # Reuse the same account membership validation as the verified OTP flow.
    challenge = SimpleNamespace(phone=farmer.phone, dairy_id=item.dairy_id, farmer_id=farmer.id)
    user, farmer = create_farmer_account(db, challenge)
    item.used_at = instant
    raw = secrets.token_urlsafe(48)
    db.add(FarmerRefreshSession(token_hash=token_digest(raw), user_id=user.id,
        dairy_id=item.dairy_id, farmer_id=farmer.id,
        expires_at=instant+SESSION_LIFETIME))
    db.query(FarmerOtpChallenge).filter_by(invite_id=item.id,consumed_at=None).update(
        {'consumed_at':instant},synchronize_session=False)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Invitation already used. Request a fresh one') from exc
    set_refresh_cookie(response, raw)
    return {'access_token':create_access_token(user.id, item.dairy_id,password_hash=user.password_hash),
            'token_type':'bearer','role':'FARMER', 'verification':'LOCAL_LINK_ONLY'}


@router.post('/session/refresh')
def refresh(request:Request,response:Response,db:Session=Depends(get_db)):
    session=valid_refresh(request,db)
    # Keep the device credential stable: a lost HTTP response must not revoke
    # the only credential held by the installed PWA. Renew its idle expiry.
    # The existing hash, account checks and explicit revocation remain in force.
    access_token=create_access_token(session.user_id,session.dairy_id,password_hash=db.get(User,session.user_id).password_hash)
    session.expires_at=now()+SESSION_LIFETIME
    db.commit()
    cookie_name=request.scope['dairyai_farmer_refresh_cookie_name']
    set_refresh_cookie(response,request.cookies[cookie_name])
    if cookie_name=='dairyai_farmer_refresh':
        request.scope['dairyai_farmer_session_reason']='cookie_repaired'
    response.headers['Cache-Control']='no-store'
    return {'access_token':access_token,'token_type':'bearer','role':'FARMER',
            'identity': {'role':'FARMER','dairy_id':session.dairy_id,
                         'user_id':session.user_id,'farmer_id':session.farmer_id}}


@router.post('/session/install-link')
def farmer_install_link(request: Request, response: Response, context: EcosystemDep,
                        db: Session = Depends(get_db)):
    """Explicit, short-lived transfer from an authenticated browser to an isolated PWA.

    The original invitation remains single-use. Require the current farmer JWT
    AND the verified device cookie; never issue a transfer by roll or phone.
    """
    if context.membership.role != 'FARMER':
        raise HTTPException(403, 'Farmer account required')
    if not (allow_farmer_magic_link() or allow_local_link_claim()):
        raise HTTPException(404, 'Invitation activation is not configured')
    session = valid_refresh(request, db)
    if session.user_id != context.user.id or session.dairy_id != context.dairy.id:
        raise HTTPException(403, 'Device session does not match this account')
    customer = db.query(Customer).filter_by(dairy_id=session.dairy_id,
        id=session.farmer_id, active=True).with_for_update().first()
    if not customer or customer.phone != context.user.phone:
        raise HTTPException(403, 'Farmer access must be reverified')
    origin, _ = invitation_origin()
    instant = now()
    # One live self-issued transfer per farmer. Do not revoke a dairy-issued
    # invitation. All links still pass the existing locked single-use claim.
    db.query(FarmerInvite).filter_by(dairy_id=session.dairy_id,
        farmer_id=session.farmer_id, created_by=session.user_id, used_at=None).update(
        {'used_at': instant}, synchronize_session=False)
    raw = secrets.token_urlsafe(32)
    db.add(FarmerInvite(dairy_id=session.dairy_id, farmer_id=session.farmer_id,
        created_by=session.user_id, token_hash=token_digest(raw),
        recipient_phone=customer.phone, expires_at=instant+timedelta(minutes=10)))
    record_audit(db, session.dairy_id, session.user_id, 'farmer_install_transfer_created',
                 'customer', session.farmer_id, {})
    db.commit()
    response.headers['Cache-Control'] = 'no-store'
    return {'url': f'{origin}/farmer/activate?invite=1#invite={quote(raw)}', 'expires_in_seconds': 600}


@router.post('/session/logout')
def logout(request:Request,response:Response,db:Session=Depends(get_db)):
    credentials={request.cookies.get('dairyai_farmer_device'),request.cookies.get('dairyai_farmer_refresh')}-{None,''}
    if credentials:
        db.query(FarmerRefreshSession).filter(FarmerRefreshSession.token_hash.in_([token_digest(raw) for raw in credentials])).update(
            {'revoked_at':now()},synchronize_session=False)
        db.commit()
    request.scope['dairyai_farmer_session_reason'] = 'explicit_logout'
    response.delete_cookie('dairyai_farmer_device',path='/',httponly=True, samesite='lax',
        secure=(os.getenv('DAIRYAI_ENV','production')!='development' or os.getenv('PUBLIC_APP_BASE_URL','').startswith('https://')))
    response.delete_cookie('dairyai_farmer_refresh',path='/api/v3/onboarding/session',
        httponly=True, secure=(os.getenv('DAIRYAI_ENV','production')!='development' or
                                os.getenv('PUBLIC_APP_BASE_URL','').startswith('https://')), samesite='strict')
    response.headers['Cache-Control']='no-store'
    return {'ok':True}


@platform_setup_router.get('/dairies/{dairy_id}/setup/farmers')
def platform_list_farmers(dairy_id:int, admin:PlatformDep, db:Session=Depends(get_db),
                          q:str='', include_inactive:bool=True, limit:int=50,offset:int=0):
    return admin_farmers(platform_context(dairy_id,admin,db),db,q,include_inactive,limit,offset)


@platform_setup_router.get('/dairies/{dairy_id}/setup/centers')
def platform_centers(dairy_id:int, admin:PlatformDep, db:Session=Depends(get_db)):
    return admin_centers(platform_context(dairy_id,admin,db),db)


@platform_setup_router.post('/dairies/{dairy_id}/setup/farmers',status_code=201)
def platform_add_farmer(dairy_id:int, body:FarmerQuickCreate, admin:PlatformDep,db:Session=Depends(get_db)):
    return quick_create(body,platform_context(dairy_id,admin,db),db)


@platform_setup_router.post('/dairies/{dairy_id}/setup/farmers/import')
async def platform_import_farmers(dairy_id:int,admin:PlatformDep,file:UploadFile=File(...),db:Session=Depends(get_db)):
    return await bulk_import(platform_context(dairy_id,admin,db),file,db)


# Farmer *master* migration is separate from mobile account enrollment.
# Owners/managers may create master records without phone or bank details;
# existing invitation, OTP and old CSV/workbook routes remain unchanged.
async def _farmer_migration(ctx, file, options, commit, expected_digest, db):
    from ..services.farmer_import import MAX_BYTES
    from ..services.farmer_migration import run_migration
    from starlette.concurrency import run_in_threadpool
    try:
        if len(options) > 200_000:
            raise ValueError()
        parsed = json.loads(options)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, 'Invalid migration options') from exc
    payload = await file.read(MAX_BYTES + 1)
    try:
        return await run_in_threadpool(run_migration, db, ctx, payload, file.filename or '',
                                       parsed, commit=commit, expected_digest=expected_digest)
    except Exception:
        db.rollback()
        raise


@router.post('/admin/farmers/migration')
async def owner_farmer_migration(context:OwnerManagerDep, file:UploadFile=File(...),
        options:str=Form('{}'), commit:bool=Form(False), expected_digest:str=Form(''),
        db:Session=Depends(get_db)):
    return await _farmer_migration(context, file, options, commit, expected_digest, db)


@platform_setup_router.post('/dairies/{dairy_id}/setup/farmers/migration')
async def platform_farmer_migration(dairy_id:int, admin:PlatformDep, file:UploadFile=File(...),
        options:str=Form('{}'), commit:bool=Form(False), expected_digest:str=Form(''),
        db:Session=Depends(get_db)):
    return await _farmer_migration(platform_context(dairy_id, admin, db), file, options, commit, expected_digest, db)


# New workbook migration is explicitly platform-admin only. The existing
# owner CSV and manual registration endpoints are unchanged.
@platform_setup_router.post('/dairies/{dairy_id}/setup/farmers/workbook')
async def platform_workbook_import(dairy_id:int,admin:PlatformDep,
        file:UploadFile=File(...),mapping:str=Form('{}'),overrides:str=Form('{}'),row_centers:str=Form('{}'),
        skip_blank:bool=Form(False),commit:bool=Form(False),expected_digest:str=Form(''),
        milk_category:str=Form('COW1'),include_bank:bool=Form(False),
        include_identity:bool=Form(False),db:Session=Depends(get_db)):
    from ..services.farmer_import import MAX_BYTES,run_import
    from starlette.concurrency import run_in_threadpool
    ctx=platform_context(dairy_id,admin,db)
    try:
        mapped=json.loads(mapping);edits=json.loads(overrides);destinations=json.loads(row_centers)
        if any(not isinstance(v,dict) or len(v)>1000 for v in (mapped,edits,destinations)):
            raise ValueError()
        if milk_category not in ('COW1','COW2','BUFFALO'):
            raise ValueError()
    except (ValueError,TypeError):
        raise HTTPException(422,'Invalid workbook options')
    payload=await file.read(MAX_BYTES+1)
    try:
        return await run_in_threadpool(run_import,db,ctx,payload,file.filename or '',mapped,edits,skip_blank,
                          commit,expected_digest,milk_category,include_bank,include_identity,destinations)
    except Exception:
        db.rollback()
        raise


@platform_setup_router.put('/dairies/{dairy_id}/setup/farmers/{farmer_id}')
def platform_update_farmer(dairy_id:int,farmer_id:int,body:FarmerContact,
                           admin:PlatformDep,db:Session=Depends(get_db)):
    return quick_update(farmer_id,body,platform_context(dairy_id,admin,db),db)


@platform_setup_router.put('/dairies/{dairy_id}/setup/farmers/{farmer_id}/status')
def platform_farmer_status(dairy_id:int,farmer_id:int,body:StatusChange,
                           admin:PlatformDep,db:Session=Depends(get_db)):
    return change_status(farmer_id,body,platform_context(dairy_id,admin,db),db)


@platform_setup_router.post('/dairies/{dairy_id}/setup/farmers/{farmer_id}/invite')
def platform_invite_farmer(dairy_id:int,farmer_id:int,request:Request,
                           admin:PlatformDep,db:Session=Depends(get_db)):
    return invite(farmer_id,request,platform_context(dairy_id,admin,db),db)


@platform_setup_router.post('/dairies/{dairy_id}/setup/farmers/{farmer_id}/revoke')
def platform_revoke_invite(dairy_id:int,farmer_id:int,admin:PlatformDep,db:Session=Depends(get_db)):
    ctx=platform_context(dairy_id,admin,db)
    farmer=db.query(Customer).filter_by(dairy_id=dairy_id,id=farmer_id).first()
    if not farmer:raise HTTPException(404,'Farmer not found')
    instant=now()
    pending=db.query(FarmerInvite).filter_by(dairy_id=dairy_id,farmer_id=farmer_id,used_at=None).all()
    for invite_row in pending:
        invite_row.used_at=instant
        db.query(FarmerOtpChallenge).filter_by(invite_id=invite_row.id,consumed_at=None).update(
            {'consumed_at':instant},synchronize_session=False)
    record_audit(db,dairy_id,ctx.user.id,'farmer_invites_revoked','customer',farmer_id,
                 {'count':len(pending)})
    db.commit()
    return {'revoked':len(pending)}
