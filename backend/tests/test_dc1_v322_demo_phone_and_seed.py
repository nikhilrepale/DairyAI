"""V3.22 standalone CLI compatibility checks; test DB never touches real DC1."""
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (Customer, Dairy, DairyCenter, DairyMembership, User,
                        V3FarmerLogin, V3MilkCollection)
from app.security import hash_password
from scripts import fix_dc1_demo_nikhil_v322 as fix
from scripts import seed_register_farmers, setup_dc1_cc1_demo


@pytest.fixture
def db_csv(tmp_path, monkeypatch):
    path = tmp_path / 'register_farmers_seed.csv'
    path.write_bytes(Path(seed_register_farmers.DEFAULT_CSV).read_bytes())
    monkeypatch.setattr(seed_register_farmers, 'DEFAULT_CSV', path)
    monkeypatch.setattr(setup_dc1_cc1_demo, 'DEFAULT_CSV', path)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([Dairy(name='Test dairy', dairy_code='DC1'), Dairy(name='Other', dairy_code='DC2')]);db.flush()
        db.add(DairyCenter(dairy_id=1, name='Collection Center', code='CC1'))
        owner = User(name='Owner', email='owner@example.invalid', password_hash=hash_password('ownerpass123456789'))
        db.add(owner);db.flush()
        db.add(DairyMembership(dairy_id=1, user_id=owner.id, role='OWNER'))
        db.commit()
        yield db, path
    engine.dispose()


def test_preview_does_not_touch_csv_or_database(db_csv):
    db, path = db_csv
    original = path.read_bytes()
    result = fix.perform(db, csv_path=path)
    assert result['csv_rows'] == 57
    assert result['photographed_rolls'] == 55
    assert result['demo_phones']['DEMO-NIKHIL'] == '8805926634'
    assert db.query(Customer).count() == 0
    assert path.read_bytes() == original


def test_apply_creates_all_farmers_preserves_local_csv_edits_and_is_repeatable(db_csv):
    db, path = db_csv
    content = path.read_text(encoding='utf-8-sig')
    content = content.replace('शेतकरी क्र. 5', 'नाव सुधारले', 1).replace('8805926634','8830481920',1)
    path.write_text(content, encoding='utf-8-sig')
    old = path.read_bytes()
    result = fix.perform(db, csv_path=path, apply=True, confirm='DC1/CC1',
                         environment='development', collector_password='collectorpassword123', show_report=False)
    assert result['applied']
    assert result['csv_backup'] != 'unchanged'
    assert Path(result['csv_backup']).read_bytes() == old
    farmers = db.query(Customer).filter_by(dairy_id=1).all()
    assert len(farmers) == 57
    assert db.query(Customer).filter_by(dairy_id=1, code='5').one().name == 'नाव सुधारले'
    nikhil = db.query(Customer).filter_by(dairy_id=1, code='DEMO-NIKHIL').one()
    assert (nikhil.name, nikhil.phone) == ('Nikhil Repale', '8805926634')
    assert db.query(V3FarmerLogin).filter_by(dairy_id=1).count() == 2
    assert db.query(V3MilkCollection).filter_by(dairy_id=1).count() > 0
    result2 = fix.perform(db, csv_path=path, apply=True, confirm='DC1/CC1',
                          environment='development', collector_password='collectorpassword123', show_report=False)
    assert result2['applied']
    assert result2['csv_backup'] == 'unchanged'
    assert db.query(Customer).filter_by(dairy_id=1).count() == 57
    assert db.query(V3FarmerLogin).filter_by(dairy_id=1).count() == 2


def test_phone_collision_released_for_demo_without_deleting_farmer(db_csv):
    db, path = db_csv
    old = Customer(dairy_id=1, code='REAL-OLD', name='Existing farmer', phone='7020444988', whatsapp_phone='7020444988')
    db.add(old);db.flush();oid=old.id
    other = Customer(dairy_id=2, code='OTHER', name='Other farmer', phone='9999999999')
    db.add(other);db.commit()
    preview=fix.perform(db, csv_path=path)
    assert preview['phone_releases'] == [('REAL-OLD', '4988')]
    fix.perform(db, csv_path=path, apply=True, confirm='DC1/CC1',
                environment='development', collector_password='collectorpassword123', show_report=False)
    assert db.get(Customer, oid).name == 'Existing farmer'
    assert db.get(Customer, oid).phone == ''
    assert db.query(Customer).filter_by(dairy_id=2, code='OTHER').one().phone == '9999999999'
    assert db.query(Customer).filter_by(dairy_id=1, code='DEMO-02').one().phone == '7020444988'


def test_existing_nikhil_with_old_login_moves_safely(db_csv):
    db, path = db_csv
    f=Customer(dairy_id=1, code='DEMO-NIKHIL', name='Nikhil Repale', phone='8830481920')
    db.add(f);db.flush()
    user=User(name='Nikhil', phone='8830481920', password_hash=hash_password('oldpass12345678'))
    db.add(user);db.flush();uid=user.id
    db.add(DairyMembership(dairy_id=1, user_id=user.id, role='FARMER'))
    db.add(V3FarmerLogin(dairy_id=1, user_id=user.id, farmer_id=f.id))
    db.commit()
    result=fix.perform(db,csv_path=path,apply=True,confirm='DC1/CC1',
                       environment='development',collector_password='collectorpassword123',show_report=False)
    assert result['applied']
    assert db.get(User,uid).active is False
    assert db.get(User,uid).phone is None
    assert db.get(Customer,f.id).phone=='8805926634'
    link=db.query(V3FarmerLogin).filter_by(dairy_id=1,farmer_id=f.id).one()
    assert link.user_id!=uid
    assert db.get(User,link.user_id).phone=='8805926634'


def test_never_take_staff_phone(db_csv):
    db, path=db_csv
    holder=Customer(dairy_id=1,code='OLD-702',name='Old Farmer',phone='7020444988')
    db.add(holder)
    owner=db.query(User).filter_by(email='owner@example.invalid').one()
    owner.phone='7020444988'
    db.commit()
    before=path.read_bytes()
    with pytest.raises(ValueError,match='staff|another|platform-admin'):
        fix.perform(db,csv_path=path,apply=True,confirm='DC1/CC1',environment='development')
    assert path.read_bytes()==before
    assert db.query(Customer).filter_by(code='OLD-702').one().phone=='7020444988'


def test_requires_dev_and_confirm_even_if_csv_modified(db_csv):
    db,path=db_csv
    with pytest.raises(ValueError,match='development'):
        fix.perform(db,csv_path=path,apply=True,confirm='DC1/CC1',environment='production')
    with pytest.raises(ValueError,match='confirm'):
        fix.perform(db,csv_path=path,apply=True,environment='development')
    assert b'8805926634' in path.read_bytes()


def test_existing_photo_roll_without_center_is_linked_to_cc1(db_csv):
    from app.models import CenterFarmer, FarmerMasterProfile
    db, path = db_csv
    existing = Customer(dairy_id=1, code='5', name='Existing roll farmer', phone='')
    db.add(existing);db.commit()
    result = fix.perform(db, csv_path=path, apply=True, confirm='DC1/CC1',
                         environment='development', collector_password='collectorpassword123', show_report=False)
    assert result['unassigned_existing_added_to_cc1'] >= 1
    assert db.query(CenterFarmer).filter_by(dairy_id=1,farmer_id=existing.id,center_id=1).count()==1
    assert db.query(FarmerMasterProfile).filter_by(dairy_id=1,farmer_id=existing.id).count()==1
    assert db.get(Customer, existing.id).name == 'Existing roll farmer'
