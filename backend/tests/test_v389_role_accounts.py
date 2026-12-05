"""One mobile, independent role identities and authorization boundaries."""
from types import SimpleNamespace
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
import pytest
from app.database import Base
from app.models import User, Dairy, DairyMembership, DairyCenter, Customer
from app.routes.centers import owner_create_collector, OwnerCollectorIn
from app.routes.onboarding import create_farmer_account
from app.security import TenantContext, hash_password, create_access_token, get_ecosystem_context, require_v3_roles
from fastapi.security import HTTPAuthorizationCredentials


def test_three_roles_one_phone(monkeypatch):
    monkeypatch.setenv('JWT_SECRET_KEY', 'test-key-' + 'a'*50)
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        phone = '9876543210'
        dairy = Dairy(name='Test dairy', dairy_code='ROLE1')
        owner = User(name='Same person', phone=phone, password_hash=hash_password('Owner1234'))
        db.add_all([dairy, owner]); db.flush()
        membership = DairyMembership(dairy_id=dairy.id, user_id=owner.id, role='OWNER')
        center = DairyCenter(dairy_id=dairy.id, code='C1', name='Center')
        farmer = Customer(dairy_id=dairy.id, code='1', name='Same person', phone=phone, active=True)
        db.add_all([membership, center, farmer]); db.commit()
        ctx = TenantContext(owner, dairy, membership)
        collector_id = owner_create_collector(OwnerCollectorIn(name=owner.name, phone=phone, center_id=center.id), ctx, db)['user_id']
        farmer_user, _ = create_farmer_account(db, SimpleNamespace(phone=phone, dairy_id=dairy.id, farmer_id=farmer.id))
        db.commit()
        assert len({owner.id, collector_id, farmer_user.id}) == 3
        assert db.query(User).filter_by(phone=phone).count() == 3
        for uid, role in [(owner.id,'OWNER'), (collector_id,'COLLECTOR'), (farmer_user.id,'FARMER')]:
            user = db.get(User, uid)
            token = create_access_token(uid, dairy.id, password_hash=user.password_hash if role != 'FARMER' else None)
            context = get_ecosystem_context(HTTPAuthorizationCredentials(scheme='Bearer', credentials=token), db)
            assert context.membership.role == role
            if role != 'OWNER':
                with pytest.raises(HTTPException) as exc:
                    require_v3_roles('OWNER')(context)
                assert exc.value.status_code == 403
        # Reissuing a farmer invitation must not create another role account.
        again, _ = create_farmer_account(db, SimpleNamespace(phone=phone, dairy_id=dairy.id, farmer_id=farmer.id))
        assert again.id == farmer_user.id
        assert owner.password_hash != db.get(User, collector_id).password_hash
