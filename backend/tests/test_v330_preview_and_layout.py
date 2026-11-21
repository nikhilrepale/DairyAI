"""V3.30 compact screens: authoritative read-only term amount preview."""
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException

from test_term_ledger_v329 import DAY, dairy_data  # noqa: F401: shared fixture
from app.models import BillingPeriod, V3MilkQualityTest, V3MilkValuation, V3Notification, AuditLog
from app.routes.term_ledger import MilkAmountPreview, milk_amount_preview


def test_preview_reuses_original_chart_without_mutating_or_notifying(dairy_data):
    db,ctx,farmer,row,*_=dairy_data
    result=milk_amount_preview(row.id,MilkAmountPreview(expected_version=row.version,
        litres='12.000',fat='4.000',snf='8.500'),ctx,db)
    assert result['calculation_status']=='CALCULATED'
    assert result['rate_per_litre']=='40.0000'
    assert result['amount']=='480.00'
    assert db.query(V3MilkValuation).filter_by(collection_id=row.id).one().amount==Decimal('400')
    assert row.quantity_litres==Decimal('10.000')
    assert db.query(V3Notification).count()==0
    assert db.query(AuditLog).count()==0


def test_preview_unapproved_quality_is_unpriced(dairy_data):
    db,ctx,farmer,row,*_=dairy_data
    row.state='RECEIVED';row.delivery_state='CHECK'
    db.query(V3MilkValuation).filter_by(collection_id=row.id).delete()
    db.query(V3MilkQualityTest).filter_by(collection_id=row.id).delete()
    db.commit()
    result=milk_amount_preview(row.id,MilkAmountPreview(expected_version=row.version,
        litres='12.000',fat=None,snf=None),ctx,db)
    assert result['calculation_status']=='AWAITING_QUALITY'
    assert result['amount'] is None


def test_preview_refuses_stale_and_finalized_record(dairy_data):
    db,ctx,farmer,row,*_=dairy_data
    with pytest.raises(HTTPException) as stale:
        milk_amount_preview(row.id,MilkAmountPreview(expected_version=1,
            litres='12',fat='4',snf='8.5'),ctx,db)
    assert stale.value.status_code==409
    db.add(BillingPeriod(dairy_id=ctx.dairy.id,start_date=date(2026,11,11),
        end_date=date(2026,11,20),status='FINALIZED'))
    db.commit()
    with pytest.raises(HTTPException) as locked:
        milk_amount_preview(row.id,MilkAmountPreview(expected_version=row.version,
            litres='12',fat='4',snf='8.5'),ctx,db)
    assert locked.value.status_code==409


def test_preview_http_requires_owner_membership_and_never_posts(dairy_data, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database import get_db
    from app.security import create_access_token
    from app.models import V3Notification
    db,ctx,farmer,row,*_=dairy_data
    monkeypatch.setenv('JWT_SECRET_KEY','term-preview-testing-'+'s'*40)
    def override():
        yield db
    app.dependency_overrides[get_db]=override
    try:
        with TestClient(app) as client:
            url=f'/api/v3/owner/term-ledger/milk/{row.id}/preview'
            request={'expected_version':row.version,'litres':'12.000','fat':'4.000','snf':'8.500'}
            assert client.post(url,json=request).status_code==401
            headers={'Authorization':f'Bearer {create_access_token(ctx.user.id,ctx.dairy.id)}'}
            response=client.post(url,json=request,headers=headers)
            assert response.status_code==200,response.text
            assert response.json()['amount']=='480.00'
            assert row.quantity_litres==Decimal('10.000')
            assert db.query(V3Notification).count()==0
    finally:
        app.dependency_overrides.clear()
