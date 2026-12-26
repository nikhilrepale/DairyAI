"""No cross-role conflict, no duplicate farmer contact, no legacy data loss."""
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Base, Customer, Dairy, DairyMembership, User
from app.services.farmer_contacts import normalized_phone, require_unique_farmer_phone


def test_roles_allowed_but_new_duplicate_farmer_blocked():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        dairy = Dairy(name='Demo', dairy_code='V505')
        other = Dairy(name='Other', dairy_code='V505B')
        db.add_all([dairy, other])
        db.flush()
        phone = '9876543210'
        for kind in ('OWNER', 'COLLECTOR', 'FARMER'):
            user = User(name='Demo', phone=phone, account_kind=kind, password_hash='test')
            db.add(user)
            db.flush()
            db.add(DairyMembership(dairy_id=dairy.id, user_id=user.id, role=kind))
        db.flush()
        assert require_unique_farmer_phone(db, dairy.id, '+91 98765-43210') == phone
        farmer = Customer(dairy_id=dairy.id, code='1', name='A', phone=phone)
        db.add(farmer)
        db.flush()
        with pytest.raises(HTTPException) as exc:
            require_unique_farmer_phone(db, dairy.id, '09876543210')
        assert exc.value.status_code == 409
        assert require_unique_farmer_phone(db, other.id, phone) == phone
        assert require_unique_farmer_phone(db, dairy.id, '') == ''
        # Existing legacy duplicate can continue unrelated edits, no merges.
        legacy = Customer(dairy_id=dairy.id, code='2', name='B', phone=phone)
        db.add(legacy)
        db.flush()
        assert require_unique_farmer_phone(db, dairy.id, phone, farmer_id=legacy.id, previous=phone) == phone
        with pytest.raises(HTTPException):
            require_unique_farmer_phone(db, dairy.id, phone, farmer_id=legacy.id, activating=True)
        assert db.query(Customer).filter_by(dairy_id=dairy.id).count() == 2
        assert db.query(DairyMembership).filter_by(dairy_id=dairy.id).count() == 3
        assert normalized_phone(' 9876543210 ') == phone
        assert require_unique_farmer_phone(db, dairy.id, '9999999999', farmer_id=legacy.id, previous=phone) == '9999999999'
    engine.dispose()
