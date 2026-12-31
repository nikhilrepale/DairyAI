"""Account activation and financial readiness are independent gates."""
import pytest
from fastapi import HTTPException, Response
from test_v513_feed_accounts import fx513
from app.models import DairyRuleAccess, DairyMembership, User, StaffPinState, StaffActivationInvite
from app.routes import staff_activation as staff
from app.services.kapat import pending, require_ready
from app.security import verify_password


def test_owner_invite_and_pin_before_initial_billing_approval(fx513, monkeypatch):
    db = fx513
    monkeypatch.setenv('JWT_SECRET_KEY', 'fixture-v526-auth-secret-not-for-production')
    monkeypatch.setattr(staff, 'invitation_origin', lambda: ('https://fixture.invalid', False))
    admin = User(name='Admin fixture', password_hash='unused')
    owner = User(name='Owner fixture', phone='9876543210', password_hash='unused')
    db.add_all([admin, owner]); db.flush()
    db.add_all([DairyMembership(dairy_id=1, user_id=owner.id, role='OWNER'),
                DairyRuleAccess(dairy_id=1, onboarding={'ready': False})])
    db.commit()
    issued = staff.issue_staff_invite(1, owner.id, admin.id, Response(), db)
    assert 'ॲप आधी इन्स्टॉल करण्याची गरज नाही' in issued['message']
    assert 'होम स्क्रीनवरून' not in issued['message']
    token = issued['url'].split('#invite=')[1]
    assert issued['expires_in_hours'] == 24 and pending(db, 1)
    info = staff.invitation_info(staff.InviteLookup(invite=token), Response(), db)
    assert info['role'] == 'OWNER' and info['dairy_code'] == 'ONE'
    response = Response()
    result = staff.activate_staff(staff.ActivateIn(invite=token, pin='5831', confirm_pin='5831'), response, db)
    assert result['ok'] and result['access_token']
    assert db.query(StaffPinState).filter_by(user_id=owner.id).one()
    assert verify_password('5831', db.get(User, owner.id).password_hash)
    assert db.query(StaffActivationInvite).filter_by(user_id=owner.id).one().used_at is not None
    assert pending(db, 1)
    # The invitation activates account access independently of finance setup.
    from fastapi.security import HTTPAuthorizationCredentials
    from app.security import get_ecosystem_context
    ctx=get_ecosystem_context(HTTPAuthorizationCredentials(scheme='Bearer',credentials=result['access_token']),db)
    assert ctx.user.id==owner.id and ctx.dairy.id==1
    with pytest.raises(HTTPException) as denied:
        require_ready(db, 1)
    assert denied.value.status_code == 409
    with pytest.raises(HTTPException) as replay:
        staff.get_invite(db, token)
    assert replay.value.status_code == 410
    with pytest.raises(HTTPException) as wrong_tenant:
        staff.issue_staff_invite(2, owner.id, admin.id, Response(), db)
    assert wrong_tenant.value.status_code == 404
