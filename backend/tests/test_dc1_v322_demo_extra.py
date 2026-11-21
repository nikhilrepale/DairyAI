"""Additional guard for existing farmer user linked to conflicting demo phone."""
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from pathlib import Path
import pytest
from app.database import Base
from app.models import Customer,Dairy,DairyCenter,DairyMembership,User,V3FarmerLogin
from app.security import hash_password
from scripts import fix_dc1_demo_nikhil_v322 as fix
from scripts import seed_register_farmers,setup_dc1_cc1_demo


def test_existing_login_phone_conflict_deactivated_and_new_demo_works(tmp_path,monkeypatch):
    csv=tmp_path/'register_farmers_seed.csv';csv.write_bytes(Path(seed_register_farmers.DEFAULT_CSV).read_bytes())
    monkeypatch.setattr(seed_register_farmers,'DEFAULT_CSV',csv)
    monkeypatch.setattr(setup_dc1_cc1_demo,'DEFAULT_CSV',csv)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        dairy=Dairy(dairy_code='DC1',name='DC1 Test');db.add(dairy);db.flush()
        db.add(DairyCenter(dairy_id=dairy.id,code='CC1',name='CC1 Test'))
        owner=User(name='Owner',email='owner@demo.invalid',password_hash=hash_password('testpassword12345'));db.add(owner);db.flush()
        db.add(DairyMembership(dairy_id=dairy.id,user_id=owner.id,role='OWNER'))
        holder=Customer(dairy_id=dairy.id,code='OLD-702',name='Previous farmer',phone='7020444988');db.add(holder);db.flush()
        old_user=User(name='Old user',phone='7020444988',password_hash=hash_password('testpassword12345'));db.add(old_user);db.flush()
        db.add(DairyMembership(dairy_id=dairy.id,user_id=old_user.id,role='FARMER'))
        db.add(V3FarmerLogin(dairy_id=dairy.id,user_id=old_user.id,farmer_id=holder.id));db.commit()
        outcome=fix.perform(db,csv_path=csv,apply=True,confirm='DC1/CC1',environment='development',collector_password='collectorpassword123',show_report=False)
        assert outcome['applied']
        assert db.get(User,old_user.id).active is False
        assert db.get(User,old_user.id).phone is None
        assert db.get(Customer,holder.id).phone==''
        assert db.query(User).filter_by(phone='7020444988',active=True).count()==1
        assert db.query(V3FarmerLogin).filter_by(dairy_id=dairy.id).count()==3  # old link inactive + two new links
    engine.dispose()
