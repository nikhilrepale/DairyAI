"""Focused regression tests for farmer Difference and admin WhatsApp onboarding.

Offline only: no WhatsApp messages are sent and no production database is touched.
"""
import os
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DATABASE_URL', 'sqlite:///:memory:')
os.environ.setdefault('DAIRYAI_ENV', 'development')
os.environ.setdefault('PUBLIC_APP_BASE_URL', 'http://localhost:8000')

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Dairy, User, Customer, FarmerMilkDifference
from app.routes.centers import owner_farmer_register
from app.routes.onboarding import (
    FarmerQuickCreate, FarmerContact, quick_create, quick_update, invite,
)


def test_farmer_register_latest_effective_difference_is_dairy_scoped():
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        a = Dairy(name='A', dairy_code='AA')
        b = Dairy(name='B', dairy_code='BB')
        admin = User(name='Owner', email='owner@example.invalid', password_hash='unused')
        db.add_all([a,b,admin]);db.flush()
        f1 = Customer(dairy_id=a.id, code='001', name='Test 1', active=True)
        f2 = Customer(dairy_id=b.id, code='001', name='Test 2', active=True)
        db.add_all([f1,f2]);db.flush()
        for dairy_id, farmer_id, effective, amount in (
            (a.id, f1.id, date.today()-timedelta(days=20), Decimal('1.00')),
            (a.id, f1.id, date.today()-timedelta(days=1), Decimal('-0.25')),
            (a.id, f1.id, date.today()+timedelta(days=1), Decimal('99.00')),
            (b.id, f2.id, date.today()-timedelta(days=1), Decimal('5.00')),
        ):
            db.add(FarmerMilkDifference(dairy_id=dairy_id, customer_id=farmer_id,
                effective_from=effective, per_litre=amount, note='test', created_by=admin.id))
        db.commit()
        result=owner_farmer_register(ctx=SimpleNamespace(dairy=a),db=db,q="",center_id=None,offset=0,limit=250)
        assert result['total']==1
        assert result['rows'][0]['difference_per_litre']=='-0.2500'
        assert result['rows'][0]['difference_effective_from']==str(date.today()-timedelta(days=1))
        result2=owner_farmer_register(ctx=SimpleNamespace(dairy=b),db=db,q="",center_id=None,offset=0,limit=250)
        assert result2['rows'][0]['difference_per_litre']=='5.0000'
    engine.dispose()


def test_platform_created_farmer_can_have_different_whatsapp_phone(monkeypatch):
    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','http://localhost:8000')
    engine=create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        a=Dairy(name='A',dairy_code='AA')
        admin=User(name='Admin',email='admin2@example.invalid',password_hash='unused')
        db.add_all([a,admin]);db.flush();db.commit()
        ctx=SimpleNamespace(dairy=a,user=admin,platform_admin=True)
        result=quick_create(FarmerQuickCreate(name='Test Farmer',phone='9876543210',
                     whatsapp_phone='9123456789'),context=ctx,db=db)
        row=db.get(Customer,result['id'])
        assert row.phone=='9876543210'
        assert row.whatsapp_phone=='9123456789'
        quick_update(row.id,FarmerContact(name='Test Farmer',phone='9876543210',
                     whatsapp_phone='9234567890'),context=ctx,db=db)
        assert row.whatsapp_phone=='9234567890'
        result=invite(row.id,request=None,context=ctx,db=db)
        assert result['local_only'] is True
        assert '/onboarding/join.html?invite=' in result['url']
    engine.dispose()
