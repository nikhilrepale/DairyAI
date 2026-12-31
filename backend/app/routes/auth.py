import os
import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Dairy, DairyMembership, User, DeviceAuthSession, V3FarmerLogin
from ..services.staff_pin_auth import verify_staff_credential
from ..services import device_sessions
from ..services.staff_device_hint import cookie_name, read_device_hint, set_device_hint, valid_for_user
from ..schemas import LoginIn, MembershipIn, RegisterDairyIn, SelectDairyIn
from ..security import (
    _credential_version,
    OwnerManagerDep,
    TenantDep,
    create_access_token,
    ensure_auth_configured,
    get_tenant_context,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["authentication"])


class DevicePinIn(BaseModel):
    # Existing six-digit PINs remain valid; all new owner activations use four.
    pin: str = Field(pattern=r"^(?:[0-9]{4}|[0-9]{6})$")
    role: str = Field(default="owner", pattern=r"^(owner|collector)$")


def _remembered_membership(role: str, request: Request, db: Session):
    """Resolve the signed device binding, never an identity supplied by JS."""
    name = cookie_name(role)
    data = read_device_hint(role, request.cookies.get(name)) if name else None
    if not data:
        raise HTTPException(status_code=404, detail='No remembered account on this device')
    user = db.get(User, data['user_id'])
    dairy = db.get(Dairy, data['dairy_id'])
    if not user or not dairy or not user.active or not dairy.active or not valid_for_user(data, user):
        raise HTTPException(status_code=404, detail='Remembered account is no longer available')
    membership = db.query(DairyMembership).filter(
        DairyMembership.user_id == user.id,
        DairyMembership.dairy_id == dairy.id,
        DairyMembership.active.is_(True),
        DairyMembership.role.in_(device_sessions.ROLES[role]),
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail='Remembered membership is no longer available')
    return device_sessions.active_identity(db, user.id, dairy.id, membership.role)


def _session_response(user: User, dairy: Dairy, membership: DairyMembership) -> dict:
    return {
        "access_token": create_access_token(user.id, dairy.id,
            password_hash=user.password_hash if membership.role in ("OWNER", "COLLECTOR") else None),
        "token_type": "bearer",
        "user": {"id": user.id, "name": user.name, "phone": user.phone, "email": user.email},
        "dairy": {"id": dairy.id, "name": dairy.name, "dairy_code": dairy.dairy_code},
        "role": membership.role,
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_dairy(body: RegisterDairyIn, response: Response, db: Session = Depends(get_db)):
    ensure_auth_configured()
    # Quick Tunnel exposes a development server to the public internet. Do not
    # let an anonymous visitor provision new dairies through that public URL.
    if (os.getenv("DAIRYAI_ENV", "development").lower() == "production" or
            os.getenv('PUBLIC_APP_BASE_URL','').startswith('https://')):
        raise HTTPException(status_code=403, detail="Dairy setup is managed by the platform administrator")
    dairy = Dairy(
        name=body.dairy_name.strip(),
        dairy_code=body.dairy_code.strip().upper(),
        address=body.address,
        village=body.village,
        phone=body.phone or "",
        preferred_language=body.preferred_language,
    )
    user = User(
        name=body.name.strip(),
        email=body.email,
        phone=body.phone,
        password_hash=hash_password(body.password),
    )
    try:
        db.add_all([dairy, user])
        db.flush()
        membership = DairyMembership(dairy_id=dairy.id, user_id=user.id, role="OWNER")
        db.add(membership)
        db.commit()
        db.refresh(user)
        db.refresh(dairy)
        db.refresh(membership)
        return device_sessions.issue(db, response, user, dairy, membership)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Dairy code, email, or phone is already registered",
        ) from exc


@router.post("/login")
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    ensure_auth_configured()
    identifier = body.identifier.strip()
    user = (
        db.query(User)
        .filter(
            or_(
                func.lower(User.email) == identifier.lower(),
                (User.phone == identifier) & (User.account_kind == "OWNER"),
            )
        )
        .first()
    )
    if user is None or not user.active or user.account_kind == "FARMER" or not verify_staff_credential(db, user, body.password):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    memberships = (
        db.query(DairyMembership, Dairy)
        .join(Dairy, Dairy.id == DairyMembership.dairy_id)
        .filter(
            DairyMembership.user_id == user.id,
            DairyMembership.active.is_(True),
            Dairy.active.is_(True),
        )
        .all()
    )
    if body.dairy_code:
        selected = next(
            (pair for pair in memberships
             if pair[1].dairy_code.casefold() == body.dairy_code.strip().casefold()),
            None,
        )
    elif len(memberships) == 1:
        selected = memberships[0]
    else:
        selected = None
    if selected is None:
        if memberships:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Select a dairy membership using dairy_code",
                    "dairies": [
                        {"name": dairy.name, "dairy_code": dairy.dairy_code}
                        for _, dairy in memberships
                    ],
                },
            )
        raise HTTPException(status_code=403, detail="No active dairy membership")
    membership, dairy = selected
    if membership.role in ('OWNER', 'MANAGER', 'COLLECTOR', 'FARMER'):
        set_device_hint(response, device_sessions.app_role(membership.role), user, dairy)
    return device_sessions.issue(db, response, user, dairy, membership)


@router.get('/device-hint')
def device_hint(role: str, request: Request, response: Response, db: Session = Depends(get_db)):
    """Return only non-secret login display details, never an auth session."""
    response.headers['Cache-Control'] = 'no-store'
    user, dairy, _ = _remembered_membership(role, request, db)
    return {'identifier': user.phone or user.email, 'dairy_code': dairy.dairy_code,
            'dairy_name': dairy.name, 'display_name': user.name}


@router.post('/device-pin-login')
def owner_device_pin_login(body: DevicePinIn, request: Request, response: Response,
                           db: Session = Depends(get_db)):
    """Returning owner signs in with only a PIN and the signed device cookie.

    The cookie is an account selector, NOT authentication: the PIN is checked
    against the current password hash with the same persistent lockout as /login.
    """
    ensure_auth_configured()
    response.headers['Cache-Control'] = 'no-store'
    user, dairy, membership = _remembered_membership(body.role, request, db)
    if not verify_staff_credential(db, user, body.pin):
        raise HTTPException(status_code=401, detail='Invalid PIN')
    set_device_hint(response, body.role, user, dairy)
    return device_sessions.issue(db, response, user, dairy, membership)


@router.delete('/device-hint', status_code=204)
def forget_device_hint(role: str, response: Response):
    """Forget a saved account on a shared computer (no authentication effect)."""
    name = cookie_name(role)
    if name:
        response.delete_cookie(name, path='/', samesite='lax')
    return None


@router.get("/me")
def current_session(context: TenantDep, response: Response, db: Session=Depends(get_db)):
    from ..services.settlements import billing_cycle
    # Existing V372/V373 sessions may have been created before device cookies
    # were introduced. Enroll them on the next authenticated app load so a
    # future session expiry offers PIN-only login without another full form.
    if context.membership.role in ('OWNER', 'MANAGER', 'COLLECTOR'):
        set_device_hint(response, 'collector' if context.membership.role == 'COLLECTOR'
                        else 'owner', context.user, context.dairy)
    response.headers['Cache-Control'] = 'no-store'
    memberships = [
        membership
        for membership in context.user.memberships
        if membership.active and membership.dairy and membership.dairy.active
    ]
    return {
        "user": {"id": context.user.id, "name": context.user.name,
                 "phone": context.user.phone, "email": context.user.email},
        "dairy": {
            "id": context.dairy.id,
            "name": context.dairy.name,
            "dairy_code": context.dairy.dairy_code,
        },
        "role": context.membership.role,
        "billing_cycle": billing_cycle(db,context.dairy.id),
        "memberships": [
            {
                "dairy_code": membership.dairy.dairy_code,
                "name": membership.dairy.name,
                "role": membership.role,
            }
            for membership in memberships
        ],
    }


@router.post("/select-dairy")
def select_dairy(
    body: SelectDairyIn,
    context: TenantDep,
    response: Response,
    db: Session = Depends(get_db),
):
    result = (
        db.query(DairyMembership, Dairy)
        .join(Dairy, Dairy.id == DairyMembership.dairy_id)
        .filter(
            DairyMembership.user_id == context.user.id,
            DairyMembership.active.is_(True),
            Dairy.active.is_(True),
            func.lower(Dairy.dairy_code) == body.dairy_code.strip().lower(),
        )
        .first()
    )
    if result is None:
        raise HTTPException(status_code=403, detail="No active membership for this dairy")
    membership, dairy = result
    return device_sessions.issue(db, response, context.user, dairy, membership)


@router.get("/memberships")
def list_memberships(context: OwnerManagerDep, db: Session = Depends(get_db)):
    memberships = (
        db.query(DairyMembership, User)
        .join(User, User.id == DairyMembership.user_id)
        .filter(DairyMembership.dairy_id == context.dairy.id)
        .order_by(User.name)
        .all()
    )
    return [
        {
            "id": membership.id, "user_id": user.id, "name": user.name,
            "email": user.email, "phone": user.phone,
            "role": membership.role, "active": membership.active,
        }
        for membership, user in memberships
    ]


@router.post("/memberships", status_code=status.HTTP_201_CREATED)
def add_membership(
    body: MembershipIn,
    context: OwnerManagerDep,
    db: Session = Depends(get_db),
):
    if context.membership.role != "OWNER" and body.role != "OPERATOR":
        raise HTTPException(403, "Managers can only add operators")
    identifier = body.identifier.strip()
    user = db.query(User).filter(
        or_(func.lower(User.email) == identifier.lower(), (User.phone == identifier) & (User.account_kind == "OWNER"))
    ).first()
    if user is None or not user.active:
        raise HTTPException(404, "Register the user's account before adding a membership")
    existing = db.query(DairyMembership).filter_by(
        dairy_id=context.dairy.id, user_id=user.id
    ).first()
    if existing:
        if existing.active:
            raise HTTPException(409, "User is already a member of this dairy")
        existing.active = True
        existing.role = body.role
        membership = existing
    else:
        membership = DairyMembership(
            dairy_id=context.dairy.id, user_id=user.id, role=body.role
        )
        db.add(membership)
    db.commit()
    return {"id": membership.id, "user_id": user.id, "role": membership.role}

@router.post('/device-session/farmer/passwordless')
def migrate_farmer_session(request: Request, response: Response, db: Session = Depends(get_db)):
    """Upgrade a v459 device credential, never authenticate a remembered hint."""
    from . import onboarding
    ensure_auth_configured()
    ds = device_sessions
    # An old client can still call the migration endpoint after a 401.
    # A current root credential is authoritative; do not let a surviving v459
    # cookie resurrect a known expired/revoked or disabled farmer session.
    if request.cookies.get('dairyai_farmer_device'):
        try:
            onboarding.valid_refresh(request, db)
        except HTTPException:
            if request.scope.get('dairyai_farmer_session_reason') != 'unknown_cookie':
                raise
            request.scope.pop('dairyai_farmer_session_reason', None)
        else:
            raise HTTPException(401, 'Use the current passwordless farmer session')
    raw = request.cookies.get(ds.cookie_name('farmer'), '')
    if not raw or len(raw) > 128:
        raise HTTPException(401, 'Open the private farmer invitation')
    row = db.query(DeviceAuthSession).filter_by(role='FARMER',
            token_hash=ds.digest(raw)).with_for_update().first()
    # Farmers no longer have an idle PIN lock; honor the original absolute expiry.
    if not row or row.revoked_at or ds.aware(row.expires_at) <= ds.now():
        raise HTTPException(401, 'Open a new private farmer invitation')
    user, dairy, _ = ds.active_identity(db, row.user_id, row.dairy_id, 'FARMER')
    if not hmac.compare_digest(row.password_version, _credential_version(user.password_hash)):
        raise HTTPException(401, 'Open a new private farmer invitation')
    link = db.query(V3FarmerLogin).filter_by(user_id=user.id, dairy_id=dairy.id).one()
    row.revoked_at = ds.now()
    result = onboarding.issue_passwordless_session(db, response, user, dairy.id, link.farmer_id)
    ds.clear_cookie(response, 'farmer')
    return result


@router.post('/device-session/{role}/refresh')
def renew_device_session(role: str, request: Request, response: Response, db: Session = Depends(get_db)):
    if role == "farmer":
        raise HTTPException(401, "Use the passwordless farmer session")
    return device_sessions.refresh(db, request, response, role)


@router.post('/device-session/{role}/logout')
def end_device_session(role: str, request: Request, response: Response, db: Session = Depends(get_db)):
    device_sessions.revoke(db, request, response, role)
    return {'ok': True}
