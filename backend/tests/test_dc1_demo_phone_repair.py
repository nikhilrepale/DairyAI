"""V3.20-after-V3.19 phone collision recovery: cannot leak real farmer history."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (AuditLog, Customer, Dairy, DairyCenter, DairyMembership,
                        User, V3FarmerLogin)
from app.security import hash_password
from scripts.repair_dc1_demo_phones import plan, release_demo_phones
from scripts.setup_dc1_cc1_demo import setup


@pytest.fixture
def db():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([Dairy(name='Test dairy', dairy_code='DC1'),
                         Dairy(name='Separate dairy', dairy_code='DC2')])
        session.flush()
        session.add(DairyCenter(dairy_id=1, name='Center 1', code='CC1'))
        owner = User(name='Owner', email='owner@example.invalid',
                     password_hash=hash_password('testpassword0000'))
        session.add(owner)
        session.flush()
        session.add(DairyMembership(dairy_id=1, user_id=owner.id, role='OWNER'))
        session.commit()
        yield session
    engine.dispose()


def conflict(db, *, login=False):
    farmer = Customer(dairy_id=1, code='OLD-702', name='Existing farmer', phone='7020444988',
                      whatsapp_phone='7020444988')
    db.add(farmer)
    db.flush()
    if login:
        user = User(name='Old login', phone='7020444988',
                    password_hash=hash_password('existingaccount123'))
        db.add(user)
        db.flush()
        db.add(DairyMembership(dairy_id=1, user_id=user.id, role='FARMER'))
        db.add(V3FarmerLogin(dairy_id=1, user_id=user.id, farmer_id=farmer.id))
    db.commit()
    return farmer


def test_dry_run_leaves_phone_untouched(db):
    old = conflict(db)
    output = release_demo_phones(db)
    assert output['release_count'] == 1 and not output['applied']
    assert db.get(Customer, old.id).phone == '7020444988'
    assert db.query(AuditLog).count() == 0


def test_requires_dev_and_explicit_phrase(db):
    old = conflict(db)
    with pytest.raises(ValueError, match='development'):
        release_demo_phones(db, apply=True, confirm='DC1/CC1', environment='production')
    with pytest.raises(ValueError, match='confirmation'):
        release_demo_phones(db, apply=True, environment='development')
    assert db.get(Customer, old.id).phone == '7020444988'


def test_releases_phone_but_preserves_old_farmer_and_other_dairy(db):
    old = conflict(db)
    other = Customer(dairy_id=2, code='OTHER', name='Other', phone='9955223344')
    db.add(other); db.commit()
    result = release_demo_phones(db, apply=True, confirm='DC1/CC1', environment='development')
    assert result['applied'] and result['release_count'] == 1
    assert db.get(Customer, old.id).code == 'OLD-702'
    assert db.get(Customer, old.id).phone == ''
    assert db.get(Customer, old.id).whatsapp_phone is None
    assert db.get(Customer, other.id).phone == '9955223344'
    assert db.query(AuditLog).filter_by(action='demo_phone_released').count() == 1
    assert release_demo_phones(db)['release_count'] == 0
    applied = setup(db, apply=True, environment='development', password='collector-demo-password')
    assert applied['demo_logins_created'] == 2
    new = db.query(Customer).filter_by(dairy_id=1, code='DEMO-02').one()
    assert new.phone == '7020444988' and new.id != old.id


def test_revokes_previous_farmer_membership_and_user(db):
    old = conflict(db, login=True)
    old_login = db.query(User).filter_by(phone='7020444988').one()
    result = release_demo_phones(db, apply=True, confirm='DC1/CC1', environment='development')
    assert result['release_count'] == 1
    db.refresh(old_login)
    assert old_login.phone is None and not old_login.active
    member = db.query(DairyMembership).filter_by(user_id=old_login.id).one()
    assert not member.active
    assert db.get(Customer, old.id).phone == ''
    applied = setup(db, apply=True, environment='development', password='collector-demo-password')
    assert applied['demo_logins_created'] == 2
    assert db.query(User).filter_by(phone='7020444988', active=True).count() == 1


def test_refuse_owner_login_phone_and_keep_db_unchanged(db):
    conflict(db)
    user = db.query(User).filter_by(email='owner@example.invalid').one()
    user.phone = '7020444988'
    db.commit()
    with pytest.raises(ValueError, match='privileged'):
        release_demo_phones(db, apply=True, confirm='DC1/CC1', environment='development')
    assert db.query(Customer).filter_by(code='OLD-702').one().phone == '7020444988'
    assert db.query(AuditLog).count() == 0


def test_other_dairy_phone_global_user_is_never_repurposed(db):
    conflict(db)
    outside = User(name='Other owner', phone='7020444988',
                   password_hash=hash_password('outside-password123'))
    db.add(outside)
    db.flush()
    db.add(DairyMembership(dairy_id=2, user_id=outside.id, role='OWNER'))
    db.commit()
    with pytest.raises(ValueError, match='privileged'):
        release_demo_phones(db, apply=True, confirm='DC1/CC1', environment='development')
    assert db.query(Customer).filter_by(code='OLD-702').one().phone == '7020444988'


def test_repair_after_successful_seed_is_noop(db):
    setup(db, apply=True, environment='development', password='collector-demo-password')
    assert release_demo_phones(db)['release_count'] == 0
    assert release_demo_phones(db, apply=True, confirm='DC1/CC1', environment='development')['release_count'] == 0
    assert db.query(AuditLog).filter_by(action='demo_phone_released').count() == 0


def test_same_phone_multiple_role_accounts_refuse_repair(db):
    old = conflict(db, login=True)
    user = db.query(User).filter_by(phone=old.phone).one()
    user.account_kind = 'FARMER'
    db.add(User(name='Collector', phone=old.phone, account_kind='COLLECTOR',
                password_hash=hash_password('collector-account-123')))
    db.commit()
    with pytest.raises(ValueError, match='multiple role accounts'):
        release_demo_phones(db, apply=True, confirm='DC1/CC1', environment='development')
    assert db.get(Customer, old.id).phone == '7020444988'
    assert db.query(AuditLog).filter_by(action='demo_phone_released').count() == 0
