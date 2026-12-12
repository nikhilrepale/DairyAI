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
