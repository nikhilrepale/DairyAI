"""One-time, environment-driven platform admin setup for hosted deployments.

Only the initial platform admin can be created. Never put a password in source
control or an Alembic migration. After successful setup, remove the temporary
DAIRYAI_BOOTSTRAP_ADMIN_* environment variables from the hosting service.
"""

import logging
import os

from sqlalchemy import func

from ..database import SessionLocal, engine
from ..models import PlatformAdministrator, User
from ..security import hash_password


logger = logging.getLogger(__name__)


def bootstrap_platform_admin() -> bool:
    """Create an initial administrator if explicitly enabled, once only.

    Returns True only when a new account was committed. Existing accounts are
    never reactivated, promoted, assigned new passwords, or otherwise changed.
    """
    password = os.getenv("DAIRYAI_BOOTSTRAP_ADMIN_PASSWORD", "")
    if not password:
        # Removing the temporary password safely disables the startup hook.
        return False

    email = os.getenv("DAIRYAI_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    name = os.getenv("DAIRYAI_BOOTSTRAP_ADMIN_NAME", "").strip()

    if not email or email.count("@") != 1 or len(email) > 255:
        raise RuntimeError("DAIRYAI_BOOTSTRAP_ADMIN_EMAIL must be a valid email")
    if not 2 <= len(name) <= 120:
        raise RuntimeError("DAIRYAI_BOOTSTRAP_ADMIN_NAME must be 2-120 characters")
    if not 12 <= len(password) <= 128:
        raise RuntimeError("Bootstrap admin password must be 12-128 characters")
    if engine.url.get_backend_name() != "postgresql":
        raise RuntimeError("Platform admin bootstrap requires PostgreSQL")

    with SessionLocal() as db:
        existing_user = (
            db.query(User)
            .filter(func.lower(User.email) == email)
            .first()
        )
        if existing_user is not None:
            admin = (
                db.query(PlatformAdministrator)
                .filter(PlatformAdministrator.user_id == existing_user.id)
                .first()
            )
            if existing_user.active and admin is not None and admin.active:
                logger.info("Platform admin bootstrap: account already exists; skipped")
                return False
            raise RuntimeError(
                "Bootstrap email already belongs to another or inactive account; "
                "refusing automatic administrator promotion"
            )

        if db.query(PlatformAdministrator.id).first() is not None:
            logger.warning("Platform admin bootstrap: an admin already exists; skipped")
            return False

        try:
            user = User(
                name=name,
                email=email,
                password_hash=hash_password(password),
                active=True,
            )
            db.add(user)
            db.flush()
            db.add(PlatformAdministrator(user_id=user.id, active=True))
            db.commit()
        except Exception:
            db.rollback()
            raise

    logger.info("Platform admin bootstrap: initial account created")
    return True
