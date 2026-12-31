from __future__ import annotations

import os
import re
import hmac
import hashlib
from time import perf_counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from sqlalchemy import and_

from .database import get_db
from .request_metrics import current_sql
from .models import Dairy, DairyMembership, User

password_hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class TenantContext:
    user: User
    dairy: Dairy
    membership: DairyMembership
    platform_actor: int | None = None


def _jwt_secret() -> str:
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if os.getenv("DAIRYAI_CI_ISOLATED") != "1":
        load_dotenv(dotenv_path=env_file, override=False)
    secret = os.getenv("JWT_SECRET_KEY", "")
    if len(secret) < 32 or secret.startswith('REPLACE_WITH_') or secret.lower() in {'change-me', 'your-secret'}:
        raise HTTPException(
            status_code=503,
            detail=(
                "Authentication is not configured. Set JWT_SECRET_KEY in backend/.env "
                "or the deployment environment to a random secret of at least 32 characters."
            ),
        )
    return secret


def ensure_auth_configured() -> None:
    _jwt_secret()
    # v459 access JWT is fixed at ten minutes. Session renewal is separate.


def validate_regular_password(password: str) -> str:
    """Dairy owners and collectors: memorable but not easily guessable.

    Admins retain their separate 12+ character setup policy. Passwords are
    never sent in URLs or logged and are stored only as Argon2 hashes.
    """
    if not (8 <= len(password) <= 128) or not re.search(r'[A-Za-z]', password) or not re.search(r'[0-9]', password):
        raise ValueError('Use 8–128 characters, including at least one letter and one digit')
    if password.casefold() in {'password123', 'password1', '12345678a', 'admin123',
                               'dairyai123', 'welcome123', 'qwerty123'}:
        raise ValueError('Choose a less predictable password')
    return password


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    started = perf_counter()
    try:
        return password_hasher.verify(password_hash, password)
    except (VerificationError, ValueError):
        return False
    finally:
        stats = current_sql.get()
        if stats is not None:
            stats.password_verify_ms += (perf_counter()-started)*1000


def _credential_version(password_hash: str) -> str:
    """Short non-secret fingerprint; JWT remains signed and expires normally."""
    return hashlib.sha256(password_hash.encode('utf-8')).hexdigest()


def create_access_token(user_id: int, dairy_id: int, *, password_hash: str | None = None, session_id: str | None = None, session_role: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    ensure_auth_configured()
    payload = {
        "sub": str(user_id),
        "dairy_id": dairy_id,
        "iat": now,
        "exp": now + timedelta(minutes=10),
        "type": "access",
    }
    if session_id is not None:
        payload['sid'] = session_id
        payload['role'] = session_role
    if password_hash is not None:
        payload['pwdv'] = _credential_version(password_hash)
    return jwt.encode(payload, _jwt_secret(), algorithm="HS256")


def create_platform_account_token(user, dairy, membership, administrator, expires_at):
    """Direct, scoped account access for an already authenticated platform admin.
    No device cookies or user credentials are issued or changed."""
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user.id), "dairy_id": dairy.id, "role": membership.role,
        "iat": now, "exp": expires_at, "type": "access", "pwdv": _credential_version(user.password_hash),
        "platform_actor": administrator.id, "platform_pwdv": _credential_version(administrator.password_hash)},
        _jwt_secret(), algorithm="HS256")


def get_ecosystem_context(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> TenantContext:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    try:
        payload = jwt.decode(credentials.credentials, _jwt_secret(), algorithms=["HS256"])
        if payload.get("type") != "access":
            raise unauthorized
        user_id, dairy_id = int(payload["sub"]), int(payload["dairy_id"])
    except HTTPException:
        raise
    except (jwt.PyJWTError, KeyError, TypeError, ValueError) as exc:
        raise unauthorized from exc

    # One snapshot and round trip for the unique user/dairy membership.
    # OUTER JOINs preserve the distinction between missing user, membership
    # and inactive dairy. Authorization and PIN revocation still apply.
    identity = db.query(User, DairyMembership, Dairy).outerjoin(
        DairyMembership, and_(DairyMembership.user_id == User.id,
                              DairyMembership.dairy_id == dairy_id,
                              DairyMembership.active.is_(True))
    ).outerjoin(Dairy, and_(Dairy.id == DairyMembership.dairy_id, Dairy.active.is_(True))
    ).filter(User.id == user_id).first()
    if identity is None or not identity[0].active:
        raise unauthorized
    user, membership, dairy = identity
    if membership is None:
        raise HTTPException(status_code=403, detail="No active membership for this dairy")
    if dairy is None:
        raise HTTPException(status_code=403, detail="Dairy is inactive")
    if "platform_actor" in payload:
        from .models import PlatformAdministrator
        actor = db.get(User, payload["platform_actor"])
        if (not actor or not actor.active or not db.query(PlatformAdministrator.id).filter_by(
                user_id=actor.id, active=True).first() or payload.get("role") != membership.role
                or not hmac.compare_digest(str(payload.get("platform_pwdv", "")), _credential_version(actor.password_hash))
                or not hmac.compare_digest(str(payload.get("pwdv", "")), _credential_version(user.password_hash))):
            raise unauthorized
        if membership.role in ('FARMER','COLLECTOR'):
            from .services.device_sessions import active_identity
            active_identity(db,user.id,dairy.id,membership.role)
    # Billing configuration is not an authentication or membership requirement.
    if membership.role in ('OWNER', 'COLLECTOR'):
        from .models import StaffPinState
        activated = (membership.role == 'OWNER' and 'pwdv' not in payload
                     and db.query(StaffPinState.id).filter_by(user_id=user.id).first() is not None)
        # Older owner tokens are tolerated only until their first PIN activation.
        # On activation/recovery all old sessions become invalid immediately.
        if (membership.role == 'COLLECTOR' or activated or 'pwdv' in payload) and not hmac.compare_digest(
                str(payload.get('pwdv', '')), _credential_version(user.password_hash)):
            raise unauthorized
    if payload.get('sid'):
        from .models import DeviceAuthSession
        from .services.device_sessions import aware
        device = db.get(DeviceAuthSession, str(payload['sid']))
        if (not device or device.revoked_at or device.user_id != user_id or device.dairy_id != dairy_id
                or device.role != membership.role or aware(device.idle_until) <= datetime.now(timezone.utc) or aware(device.expires_at) <= datetime.now(timezone.utc)
                or not hmac.compare_digest(device.password_version, _credential_version(user.password_hash))):
            raise unauthorized
    if membership.role == 'FARMER':
        from .models import Customer, V3FarmerLogin, StaffPinState
        pin_enabled = db.query(StaffPinState.id).filter_by(user_id=user.id).first() is not None
        if (pin_enabled or 'pwdv' in payload) and not hmac.compare_digest(str(payload.get('pwdv', '')), _credential_version(user.password_hash)):
            raise unauthorized
        link = db.query(V3FarmerLogin).filter_by(dairy_id=dairy_id, user_id=user_id).first()
        customer = db.query(Customer).filter_by(dairy_id=dairy_id, id=link.farmer_id, active=True).first() if link else None
        # Changing a farmer's phone or deactivating their record immediately blocks old sessions.
        if customer is None or (customer.phone or '') != (user.phone or ''):
            raise HTTPException(status_code=403, detail='Farmer access must be reverified')
    return TenantContext(user=user, dairy=dairy, membership=membership, platform_actor=payload.get("platform_actor"))


def get_tenant_context(
    context: Annotated[TenantContext, Depends(get_ecosystem_context)],
) -> TenantContext:
    """Legacy V1/V2 APIs are never exposed to new collector/farmer/tester roles."""
    if context.membership.role not in ('OWNER', 'MANAGER', 'OPERATOR'):
        raise HTTPException(status_code=403, detail='Not permitted on management API')
    return context


def require_v3_roles(*allowed_roles: str):
    def dependency(context: Annotated[TenantContext, Depends(get_ecosystem_context)]) -> TenantContext:
        if context.membership.role not in allowed_roles:
            raise HTTPException(403, 'Role not permitted')
        return context
    return dependency


EcosystemDep = Annotated[TenantContext, Depends(get_ecosystem_context)]


def require_roles(*allowed_roles: str):
    def dependency(
        context: Annotated[TenantContext, Depends(get_tenant_context)],
    ) -> TenantContext:
        if context.membership.role not in allowed_roles:
            raise HTTPException(status_code=403, detail="Insufficient dairy membership role")
        return context

    return dependency


TenantDep = Annotated[TenantContext, Depends(get_tenant_context)]
OwnerManagerDep = Annotated[TenantContext, Depends(require_roles("OWNER", "MANAGER"))]
OwnerDep = Annotated[TenantContext, Depends(require_roles("OWNER"))]
