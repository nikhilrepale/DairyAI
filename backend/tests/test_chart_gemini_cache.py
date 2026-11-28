"""Offline regression tests; no Gemini key, external network, or production DB."""
from __future__ import annotations

import io
import os
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Dairy, User, Customer, V3MilkCollection, MilkRateChart
from app.services.rate_charts import RateChartService, RateChartError, MilkRateCalculationService
from app.services.vision_contracts import normalize_result, build_payload
from app.services.extraction import ExtractionService
from app.services.ocr import GeminiVisionOCRProvider
from app.routes.owner_workflow import farmer_recent_window

@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        dairy = Dairy(name="Integration Test Dairy", dairy_code="TEST")
        user = User(name="Test Owner", email="test@example.invalid", password_hash="x")
        session.add_all([dairy, user]); session.flush()
        session.commit()
        yield session, dairy.id, user.id, engine
    engine.dispose()


def grid(day, rate="40.00", milk_type="cow"):
    return dict(name="Live rates", milk_type=milk_type, chart_type="FAT_SNF_MATRIX",
                effective_from=day, effective_to=None, fixed_rate=None,
                fat_increment=None, snf_increment=None, match_policy="EXACT_MATCH",
                entries=[{"fat_value": Decimal(f), "snf_value": Decimal(s), "rate": Decimal(rate)}
                         for f in ("3.5", "3.6") for s in ("8.4", "8.5")])


def test_chart_save_activate_same_day_replacement_and_stale_guard(db):
    session, dairy, uid, _ = db
    service = RateChartService(session, dairy, uid)
    day = date(2026, 11, 20)
    first = service.save_and_activate(grid(day), None)
    session.commit()
    assert first.status == "ACTIVE"
    assert service.calculate(first, Decimal("2"), Decimal("3.5"), Decimal("8.4"))[1] == Decimal("80.00")
    with pytest.raises(RateChartError, match="changed since"):
        service.save_and_activate(grid(day, "41"), None)
    session.rollback()
    second = service.save_and_activate(grid(day, "41"), first.id)
    session.commit()
    session.expire_all()
    assert session.get(MilkRateChart, first.id).status == "RETIRED"
    assert service.get_active_chart("cow", day).id == second.id
    assert service.calculate(session.get(MilkRateChart, first.id), Decimal("2"), Decimal("3.5"), Decimal("8.4"))[1] == Decimal("80.00")
    assert service.calculate(second, Decimal("2"), Decimal("3.5"), Decimal("8.4"))[1] == Decimal("82.00")


def test_earlier_chart_is_bounded_not_deleted(db):
    session, dairy, uid, _ = db
    service = RateChartService(session, dairy, uid)
    first_day, next_day = date(2026, 11, 1), date(2026, 11, 11)
    first = service.save_and_activate(grid(first_day), None); session.commit()
    second = service.save_and_activate(grid(next_day, "45"), first.id); session.commit()
    session.expire_all()
    assert first.effective_to == next_day - timedelta(days=1)
    assert service.get_active_chart("cow", first_day).id == first.id
    assert service.get_active_chart("cow", next_day).id == second.id


def test_incomplete_matrix_is_rejected_without_chart_writes(db):
    session, dairy, uid, _ = db
    service = RateChartService(session, dairy, uid)
    values = grid(date(2026, 11, 20)); values["entries"].pop()
    with pytest.raises(RateChartError, match="incomplete"):
        service.save_and_activate(values, None)
    session.rollback()
    assert session.query(MilkRateChart).count() == 0


def test_compact_chart_and_feed_normalize_without_fake_confidence():
    data = normalize_result({"milk_type":"cow", "fats":["३.५", "3.6"],
                             "snfs":["8.4","8.5"], "rates":[["40.00", None],["41.00", "42.00"]]}, "RATE_CHART")
    assert len(data["matrix_cells"]) == 4
    assert data["matrix_cells"][1]["rate"]["value"] is None
    assert data["fat_values"][0]["value"] == "3.5"
    feed = normalize_result({"rows":[
        {"roll":"००१", "product":"feed A", "product_code":None,"qty":"2", "unit":"BAG", "date":None, "amount":None},
        {"roll":"००१", "product":"feed B", "product_code":None,"qty":"1", "unit":"BAG", "date":None, "amount":None},
    ]}, "CATTLE_FEED_PURCHASE")
    assert len(feed["extracted_rows"]) == 2
    farmers=[SimpleNamespace(id=10, code="001", name="Farmer", dairy_id=1)]
    rows = ExtractionService._rows_from_structured(feed, "CATTLE_FEED_PURCHASE", farmers)
    assert len(rows) == 2 and all("Duplicate" not in str(r["warnings"]) for r in rows)
    assert rows[0]["code"] == "001"
    assert ExtractionService._match_roll("01", farmers) is None


def test_gemini_rate_and_feed_use_single_generation_request_not_preflight(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test-secret")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    monkeypatch.delenv("GEMINI_THINKING_LEVEL", raising=False)
    photo=io.BytesIO();Image.new("RGB",(1600,1200),"white").save(photo,format="JPEG")
    picture=photo.getvalue()
    provider=GeminiVisionOCRProvider()
    class Envelope:
        status_code=200
        def json(self):
            return {"candidates":[{"finishReason":"STOP", "content":{"parts":[{"text":'{"milk_type":"cow","fats":["3.5"],"snfs":["8.4"],"rates":[["40"]]}'}]}}]}
    with patch.object(GeminiVisionOCRProvider, "connection_health", side_effect=AssertionError("preflight")):
        with patch.object(GeminiVisionOCRProvider, "_request_with_retry", return_value=Envelope()) as post:
            data=provider.recognize_register(picture,"RATE_CHART")
            assert post.call_count == 1
            assert data.metadata["structured_extraction"]["matrix_cells"][0]["rate"]["value"] == "40"
            payload=post.call_args.args[1]
            assert len(payload["contents"][0]["parts"]) == 2
            assert "responseJsonSchema" in payload["generationConfig"]


def test_batch_calculation_reuses_one_chart_query_and_zero_customer_exists_queries(db):
    session, dairy, uid, engine = db
    farmer=Customer(dairy_id=dairy, code="001", name="Farmer")
    session.add(farmer);session.flush()
    service=RateChartService(session,dairy,uid)
    day=date(2026,11,20);service.save_and_activate(grid(day),None);session.commit()
    service=MilkRateCalculationService(session,dairy)
    service.trust_preloaded_customers([farmer.id])
    count=0
    def before(*_):
        nonlocal count
        count+=1
    event.listen(engine,'before_cursor_execute',before)
    try:
        for _ in range(100):
            result=service.calculate('cow', Decimal('3.5'),Decimal('8.4'),Decimal('5'),day,customer_id=farmer.id)
            assert result['calculation_status']=='CALCULATED'
    finally:
        event.remove(engine,'before_cursor_execute',before)
    assert count == 1  # one effective-chart + joined entries load, then pure arithmetic


def test_recent_ten_and_three_from_same_query(db):
    session,dairy,uid,engine=db
    farmer=Customer(dairy_id=dairy,code='001',name='Farmer');session.add(farmer);session.flush()
    now=date(2026,11,20)
    for back in range(12):
        session.add(V3MilkCollection(dairy_id=dairy, farmer_id=farmer.id, collector_id=uid,
                                    collection_date=now-timedelta(days=back),shift='morning',milk_type='cow',
                                    quantity_litres=Decimal('5.000'),client_request_id=f'test-{back}',version=1,state='RECEIVED'))
    session.commit()
    farmer_id = farmer.id  # expire-on-commit refresh happens before counting SQL
    ctx=SimpleNamespace(dairy=SimpleNamespace(id=dairy))
    statements=[]
    def before(_conn,_cursor,statement,_params,_ctx,_many):
        statements.append(statement)
    event.listen(engine,'before_cursor_execute',before)
    try:
        answer=farmer_recent_window(farmer_id,ctx,on=now,db=session)
    finally:
        event.remove(engine,'before_cursor_execute',before)
    assert len(answer['last_ten_days'])==10
    assert len(answer['last_three_days'])==3
    assert len([s for s in statements if s.lstrip().upper().startswith('SELECT')])==1


def test_rate_http_put_and_get_single_current_chart(db):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database import get_db
    from app.security import get_tenant_context

    session, dairy, uid, _ = db
    ctx = SimpleNamespace(user=SimpleNamespace(id=uid),
                          dairy=SimpleNamespace(id=dairy),
                          membership=SimpleNamespace(role='OWNER'))
    def session_override():
        yield session
    app.dependency_overrides[get_db]=session_override
    app.dependency_overrides[get_tenant_context]=lambda: ctx
    day=date(2026,11,20)
    payload={**grid(day),"expected_active_id":None}
    # TestClient JSON must use real ISO strings, not Decimal or date objects.
    import json
    from fastapi.encoders import jsonable_encoder
    try:
        with TestClient(app) as client:
            first=client.put('/api/rate-charts/current',json=jsonable_encoder(payload))
            assert first.status_code == 200,first.text
            assert first.json()['status']=='ACTIVE'
            id1=first.json()['id']
            current=client.get('/api/rate-charts/current',params={'milk_type':'cow','on':str(day)})
            assert current.status_code==200 and current.json()['chart']['id']==id1
            replacement={**grid(day,'43.00'),"expected_active_id":id1}
            second=client.put('/api/rate-charts/current',json=jsonable_encoder(replacement))
            assert second.status_code==200,second.text
            assert second.json()['id'] != id1
            stale=client.put('/api/rate-charts/current',json=jsonable_encoder(replacement))
            assert stale.status_code==409
    finally:
        app.dependency_overrides.clear()


def test_compact_gemini_feed_uses_one_request_and_preserves_roll(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test-secret")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    monkeypatch.delenv("GEMINI_THINKING_LEVEL", raising=False)
    photo=io.BytesIO();Image.new("RGB",(1600,1200),"white").save(photo,format="JPEG")
    provider=GeminiVisionOCRProvider()
    class Envelope:
        def json(self):
            return {"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":
                '{"rows":[{"roll":"001","product":"Mineral Mix","product_code":null,'
                '"qty":"2","unit":"BAG","date":null,"amount":null}]}'}]}}]}
    with patch.object(GeminiVisionOCRProvider,"connection_health",side_effect=AssertionError("preflight")):
        with patch.object(GeminiVisionOCRProvider,"_request_with_retry",return_value=Envelope()) as post:
            data=provider.recognize_register(photo.getvalue(),"CATTLE_FEED_PURCHASE")
            assert post.call_count == 1
            assert data.metadata['structured_extraction']['extracted_rows'][0]['customer_code']['value']=='001'


def test_milk_compact_roll_is_untrusted_and_keeps_leading_zeros():
    from app.services.gemini_scan_v318 import normalize_result as milk_normalize
    data=milk_normalize({"rows":[{"roll_number":"००१","farmer_name":None,"date":None,
         "shift":None,"milk_type":None,"litres":"5.5","fat":"4.2","snf":"8.5"}]})
    assert data['extracted_rows'][0]['customer_code']['value']=='001'
    assert data['extracted_rows'][0]['row_confidence'] is None
    assert data['extracted_rows'][0]['warnings']
