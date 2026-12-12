from datetime import date
from decimal import Decimal
from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Dairy
from app.services.referrals import code_for, decode_code, discounted_fee, next_month
from app.routes.referrals import complete, Completion
from fastapi import HTTPException


def test_discount():
    effective=date(2027,1,1)
    base=Decimal('100')
    assert sum(discounted_fee(base,effective,date(2027,1,a),date(2027,1,b)) for a,b in [(1,10),(11,20),(21,31)]) == Decimal('200')
    assert discounted_fee(base,effective,date(2026,12,21),date(2026,12,31)) == base
    assert discounted_fee(Decimal('10'),effective,date(2027,1,1),date(2027,1,10)) == 0
    assert next_month(date(2026,12,31)) == effective


def test_completion(monkeypatch):
    monkeypatch.setenv('JWT_SECRET_KEY','test-secret-only-for-referrals-123456789')
    monkeypatch.setattr('app.routes.referrals.india_today',lambda:date(2026,12,12))
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([Dairy(id=i,name=str(i),dairy_code=str(i)) for i in range(1,5)])
        db.commit()
        admin=SimpleNamespace(id=None)
        code=code_for(1)
        assert decode_code(code)==1 and decode_code(code+'x') is None
        assert complete(Completion(code=code,dairy_id=2),admin,db)['discount_from'] is None
        assert complete(Completion(code=code,dairy_id=2),admin,db)['discount_from'] is None
        assert complete(Completion(code=code,dairy_id=3),admin,db)['discount_from']==date(2027,1,1)
        with pytest.raises(HTTPException):complete(Completion(code=code_for(4),dairy_id=3),admin,db)
        with pytest.raises(HTTPException):complete(Completion(code=code,dairy_id=1),admin,db)


def test_pending_referral_and_public_page(monkeypatch):
    from app.routes.referrals import owner_referrals, landing
    monkeypatch.setenv('JWT_SECRET_KEY','test-secret-only-for-referrals-123456789')
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','https://example.test')
    monkeypatch.setenv('DAIRYAI_REFERRAL_CONTACT','919876543210')
    monkeypatch.setattr('app.routes.referrals.india_today',lambda:date(2026,12,12))
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        source=Dairy(id=1,name='Source <Dairy>',dairy_code='ONE')
        db.add_all([source,Dairy(id=2,name='Two',dairy_code='TWO',referred_by_dairy_id=1),Dairy(id=3,name='Three',dairy_code='THREE',referred_by_dairy_id=1)])
        db.commit()
        context=SimpleNamespace(dairy=source)
        assert owner_referrals(context,db)['completed']==0
        assert owner_referrals(context,db)['url']=='https://example.test/ref/'+code_for(1)
        page=landing(code_for(1),db).body.decode()
        assert 'Source &lt;Dairy&gt;' in page and 'https://wa.me/919876543210' in page
        assert code_for(1) not in page
        admin=SimpleNamespace(id=None)
        assert complete(Completion(dairy_id=2),admin,db)['discount_from'] is None
        assert owner_referrals(context,db)['completed']==1
        assert complete(Completion(dairy_id=3),admin,db)['discount_from']==date(2027,1,1)
        assert owner_referrals(context,db)['completed']==2
