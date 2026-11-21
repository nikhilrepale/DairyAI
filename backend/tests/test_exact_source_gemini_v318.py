"""Mocked-network regressions based on the exact user-uploaded backend source."""
from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest
import requests
from PIL import Image

from app.services.gemini_scan_v318 import build_payload, normalize_result
from app.services.ocr import GeminiVisionOCRProvider, OCRProviderFactory, OCRProviderError, OCRService
from app.services.extraction import ExtractionService
from app.services import document_classifier


def photo():
    stream = io.BytesIO()
    Image.new('RGB', (250, 150), '#ffffff').save(stream, 'PNG')
    return stream.getvalue()


def http_response(body, status=200):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    response.url = 'https://generativelanguage.googleapis.com/v1beta/models/test:generateContent'
    return response


def envelope(rows, finish='STOP'):
    return {'candidates': [{'finishReason': finish, 'content': {'parts': [
        {'text': json.dumps({'rows': rows})}
    ]}}]}


def row(code='001', litres='8.5'):
    return {'roll_number': code, 'farmer_name': 'Ganesh', 'date': '2026-11-14',
            'shift': 'morning', 'milk_type': 'cow', 'litres': litres,
            'fat': '4.2', 'snf': '8.5'}


def gemini(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'unit-test-secret')
    monkeypatch.setenv('GEMINI_MODEL', 'gemini-3.8-flash')
    monkeypatch.setenv('AI_EXTRACTION_MAX_ATTEMPTS', '1')
    monkeypatch.delenv('GEMINI_THINKING_LEVEL', raising=False)
    return GeminiVisionOCRProvider()


def test_stale_ollama_config_is_overridden(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setenv('AI_FALLBACK_PROVIDERS', 'ollama')
    monkeypatch.setenv('OCR_PROVIDER', 'gemini')
    monkeypatch.delenv('OCR_FALLBACK_PROVIDERS', raising=False)
    monkeypatch.setenv('GEMINI_API_KEY', 'test')
    assert [p.name for p in OCRProviderFactory.configured_chain()] == ['gemini']
    info = OCRProviderFactory.diagnostics()
    assert info['selected_provider'] == 'gemini'
    assert 'overrides' in info['configuration_warnings'][0]


def test_classifier_uses_explicit_scan_provider(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setenv('OCR_PROVIDER', 'gemini')
    monkeypatch.delenv('OCR_FALLBACK_PROVIDERS', raising=False)
    got = []
    def classifier(provider, prompt, image_data):
        got.append(provider)
        return {'kind': 'MILK_REGISTER', 'confidence': .99}
    monkeypatch.setattr(document_classifier, '_classify_with_provider', classifier)
    assert document_classifier.detect_kind(photo())['kind'] == 'milk'
    assert got == ['gemini']


def test_payload_is_small_and_does_not_depend_on_optional_thinking(monkeypatch):
    monkeypatch.delenv('GEMINI_THINKING_LEVEL', raising=False)
    payload, image_size = build_payload(photo(), 'gemini-3.8-flash')
    assert image_size > 0
    config = payload['generationConfig']
    assert 'thinkingConfig' not in config
    fields = config['responseJsonSchema']['properties']['rows']['items']['properties']
    assert fields['roll_number']['type'] == ['string', 'null']
    assert 'bounding_box' not in str(config['responseJsonSchema'])


def test_model_thinking_is_opt_in(monkeypatch):
    monkeypatch.setenv('GEMINI_THINKING_LEVEL', 'LOW')
    payload, _size = build_payload(photo(), 'gemini-3.8-flash')
    assert payload['generationConfig']['thinkingConfig'] == {'thinkingLevel': 'LOW'}


def test_real_scan_path_posts_gemini_without_model_metadata_get(monkeypatch):
    provider = gemini(monkeypatch)
    calls = []
    def post(url, **kwargs):
        calls.append(url)
        assert ':generateContent' in url
        assert kwargs['headers']['x-goog-api-key'] == 'unit-test-secret'
        return http_response(envelope([row(), row('999')]))
    monkeypatch.setattr('app.services.ocr.requests.get',
                        lambda *_a, **_kw: pytest.fail('Unexpected model preflight GET'))
    monkeypatch.setattr('app.services.ocr.requests.post', post)
    result = OCRService(providers=[provider]).recognize(photo(), [], 'MILK_REGISTER')
    assert result['provider'] == 'gemini'
    rows = result['structured_extraction']['extracted_rows']
    assert len(rows) == 2
    assert rows[0]['customer_code']['value'] == '001'
    assert len(calls) == 1
    assert 'unit-test-secret' not in json.dumps(result)


def test_model_truncation_reports_issue(monkeypatch):
    provider = gemini(monkeypatch)
    monkeypatch.setattr('app.services.ocr.requests.post',
                        lambda *_a, **_kw: http_response(envelope([row()], 'MAX_TOKENS')))
    with pytest.raises(OCRProviderError, match='MAX_TOKENS'):
        provider.recognize_register(photo(), 'MILK_REGISTER')


def test_gemini_http_error_not_hidden(monkeypatch):
    provider = gemini(monkeypatch)
    monkeypatch.setattr('app.services.ocr.requests.post',
                        lambda *_a, **_kw: http_response({'error': {'message': 'Bad JSON schema'}}, 400))
    with pytest.raises(OCRProviderError, match='Bad JSON schema'):
        provider.recognize_register(photo(), 'MILK_REGISTER')


def test_empty_rows_are_rejected(monkeypatch):
    provider = gemini(monkeypatch)
    monkeypatch.setattr('app.services.ocr.requests.post',
                        lambda *_a, **_kw: http_response(envelope([])))
    with pytest.raises(OCRProviderError, match='no readable milk'):
        provider.recognize_register(photo(), 'MILK_REGISTER')


def test_exact_roll_and_human_review():
    structured = normalize_result({'rows': [row('००१'), row('999')]})
    assert structured['extracted_rows'][0]['customer_code']['value'] == '001'
    assert structured['extracted_rows'][0]['row_confidence'] is None
    farmers = [SimpleNamespace(id=1, code='001', name='Ganesh')]
    assert ExtractionService._match_roll('001', farmers) is farmers[0]
    assert ExtractionService._match_roll('999', farmers) is None
    assert ExtractionService._match_roll('1', farmers) is None


def test_health_uses_generation_not_metadata(monkeypatch):
    provider = gemini(monkeypatch)
    monkeypatch.setattr('app.services.ocr.requests.get',
                        lambda *_a, **_kw: pytest.fail('Model metadata request made'))
    monkeypatch.setattr('app.services.ocr.requests.post',
                        lambda *_a, **_kw: http_response({'candidates': [{'content': {}}]}))
    assert provider.connection_health()['connected'] is True


def test_storage_persists_only_registered_roll_match(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.database import Base
    from app.models import Customer, Dairy

    provider = gemini(monkeypatch)
    monkeypatch.setenv('SCAN_IMAGE_STORAGE', 'database')
    monkeypatch.setattr('app.services.ocr.requests.post',
                        lambda *_a, **_kw: http_response(envelope([row(), row('999')])))
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            dairy = Dairy(name='Test dairy', dairy_code='TEST-GEMINI-318')
            session.add(dairy)
            session.flush()
            farmer = Customer(dairy_id=dairy.id, code='001', name='Ganesh', active=True)
            session.add(farmer)
            session.flush()
            batch, provider_name, _layout = ExtractionService(
                session, dairy.id, ocr_service=OCRService(providers=[provider])
            ).scan(photo(), 'test.png', 'milk', 'image/png')
            assert provider_name == 'gemini'
            assert len(batch.rows) == 2
            by_code = {r.extracted_code: r for r in batch.rows}
            assert by_code['001'].customer_id == farmer.id
            assert by_code['999'].customer_id is None
            assert by_code['001'].approved is False
    finally:
        engine.dispose()
