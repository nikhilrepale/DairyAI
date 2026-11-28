"""The hosted initial-admin bootstrap must be safe to leave installed."""

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import PlatformAdministrator, User
from app.security import verify_password
from app.services import platform_admin_bootstrap as bootstrap


@pytest.fixture
def admin_db(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        engine, tables=[User.__table__, PlatformAdministrator.__table__]
    )
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(bootstrap, "SessionLocal", factory)
    monkeypatch.setattr(
        bootstrap, "engine",
        SimpleNamespace(url=SimpleNamespace(get_backend_name=lambda: "postgresql")),
    )
    monkeypatch.setenv("DAIRYAI_BOOTSTRAP_ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("DAIRYAI_BOOTSTRAP_ADMIN_NAME", "Test Admin")
    monkeypatch.setenv("DAIRYAI_BOOTSTRAP_ADMIN_PASSWORD", "Secure-Initial-Admin-1234")
    yield factory
    engine.dispose()


def test_bootstrap_creates_one_active_admin_with_hashed_password(admin_db):
    assert bootstrap.bootstrap_platform_admin() is True
    with admin_db() as db:
        user = db.query(User).one()
        admin = db.query(PlatformAdministrator).one()
        assert user.email == "admin@example.com"
        assert admin.user_id == user.id
        assert user.active and admin.active
        assert user.password_hash != "Secure-Initial-Admin-1234"
        assert verify_password("Secure-Initial-Admin-1234", user.password_hash)

    assert bootstrap.bootstrap_platform_admin() is False
    with admin_db() as db:
        assert db.query(User).count() == 1
        assert db.query(PlatformAdministrator).count() == 1


def test_bootstrap_is_disabled_when_password_removed(admin_db, monkeypatch):
    monkeypatch.delenv("DAIRYAI_BOOTSTRAP_ADMIN_PASSWORD")
    assert bootstrap.bootstrap_platform_admin() is False
    with admin_db() as db:
        assert db.query(User).count() == 0


def test_bootstrap_never_promotes_an_existing_non_admin(admin_db):
    with admin_db() as db:
        db.add(User(name="Ordinary User", email="admin@example.com",
                    password_hash="existing-hash", active=True))
        db.commit()
    with pytest.raises(RuntimeError, match="refusing automatic administrator promotion"):
        bootstrap.bootstrap_platform_admin()
    with admin_db() as db:
        assert db.query(PlatformAdministrator).count() == 0
        assert db.query(User).count() == 1


def test_bootstrap_skips_when_another_admin_exists(admin_db):
    with admin_db() as db:
        other = User(name="Other Admin", email="other@example.com",
                     password_hash="existing-hash", active=True)
        db.add(other)
        db.flush()
        db.add(PlatformAdministrator(user_id=other.id, active=True))
        db.commit()
    assert bootstrap.bootstrap_platform_admin() is False
    with admin_db() as db:
        assert db.query(User).count() == 1
        assert db.query(PlatformAdministrator).count() == 1


def test_bootstrap_rejects_weak_password(admin_db, monkeypatch):
    monkeypatch.setenv("DAIRYAI_BOOTSTRAP_ADMIN_PASSWORD", "short")
    with pytest.raises(RuntimeError, match="12-128"):
        bootstrap.bootstrap_platform_admin()
    with admin_db() as db:
        assert db.query(User).count() == 0
