"""V3.14: local, mocked Gemini preflight + safe farmer roll routing. Never sends images to Google."""
import io
import json
import sys
from datetime import date
from unittest.mock import Mock

import pytest
from PIL import Image


def image_bytes():
    buf = io.BytesIO()
    Image.new('RGB', (30, 30), 'white').save(buf, 'PNG')
    return buf.getvalue()


def field(value, conf=.98):
    return {'value': value, 'raw_text': str(value) if value is not None else None,
            'confidence': conf, 'bounding_box': None, 'uncertainty_reason': None}


def structured(rows, day='2026-11-14'):
    return {
        'register_type': 'MILK_REGISTER', 'raw_text': 'sample register text',
        'extracted_rows': [{
            'customer_code': field(code), 'customer_name': field(name),
            'quantity_litres': field(qty, confidence),
            'fat_percent': field(4.2, confidence), 'snf_percent': field(8.5, confidence),
            'date': field(day), 'session': field('morning'), 'milk_type': field('cow'),
            'warnings': [], 'row_confidence': confidence, 'field_confidence': {}
        } for code, name, qty, confidence in rows],
        'warnings': [], 'extraction_errors': [],
    }


def test_gemini_single_image_request_and_schema(monkeypatch):
    from app.services.ocr import GeminiVisionOCRProvider
    monkeypatch.setenv('GEMINI_API_KEY', 'fake-private-test-key')
    monkeypatch.setenv('GEMINI_MODEL', 'gemini-2.5-flash')
    monkeypatch.setenv('AI_EXTRACTION_MAX_ATTEMPTS','1')
    monkeypatch.setenv('GEMINI_REGISTER_MODE','legacy')
    p = GeminiVisionOCRProvider()
    calls = []

    def fake_get(url, **kw):
        calls.append(('get', url, kw))
        return Mock(status_code=200, ok=True,
                    json=lambda: {'supportedGenerationMethods': ['generateContent']})

    def fake_post(url, **kw):
        calls.append(('post', url, kw))
        response=Mock(status_code=200, ok=True, content=b"{}")
        response.json.return_value = {'candidates':[{'content':{'parts':[{'text':json.dumps(structured([('001','A',8.5,.98)]))}]}}]}
        return response

    monkeypatch.setattr('app.services.ocr.requests.get', fake_get)
    monkeypatch.setattr('app.services.ocr.requests.post', fake_post)
    result = p.recognize_register(image_bytes(), 'MILK_REGISTER')
    assert result.provider == 'gemini'
    assert [x[0] for x in calls] == ['post']
    schema = calls[0][2]['json']['generationConfig']['responseJsonSchema']
    assert schema['type'] == 'object'
    assert 'customer_code' in schema['properties']['extracted_rows']['items']['properties']
    assert calls[0][2]['json']['generationConfig']['responseMimeType'] == 'application/json'
    assert len(result.metadata['structured_extraction']['extracted_rows']) == 1
    # Each scan uses exactly one image request; no metadata preflight.
    p.recognize_register(image_bytes(), 'MILK_REGISTER')
    assert [x[0] for x in calls] == ['post','post']


def test_gemini_rejected_key_is_not_retried_or_leaked(monkeypatch):
    from app.services.ocr import GeminiVisionOCRProvider, OCRProviderError
    from requests import Response
    monkeypatch.setenv('GEMINI_API_KEY', 'invalid-test-secret')
    monkeypatch.setenv('GEMINI_MODEL', 'bad-model')
    posts=[]
    def fake_get(url, **kw):
        raise AssertionError('No separate metadata request')
    monkeypatch.setattr('app.services.ocr.requests.get',fake_get)
    def fake_post(*a,**kw):
        posts.append(kw)
        r=Response();r.status_code=403;r._content=b'{"error":{"message":"invalid-test-secret"}}'
        return r
    monkeypatch.setattr('app.services.ocr.requests.post',fake_post)
    with pytest.raises(OCRProviderError) as error:
        GeminiVisionOCRProvider().recognize_register(image_bytes(), 'MILK_REGISTER')
    assert len(posts)==1
    assert 'invalid-test-secret' not in str(error.value)


def test_roll_matching_preserves_zeros_and_blocks_name_fallback():
    from app.services.extraction import ExtractionService
    class Farmer:
        def __init__(self, code, name): self.code, self.name=code,name
    people=[Farmer('001','Ganesh'),Farmer('101','Sita')]
    assert ExtractionService._match_roll('००१', people) is people[0]
    assert ExtractionService._match_roll('1',people) is None
    assert ExtractionService._match_roll('999',people) is None
    rows=ExtractionService._rows_from_structured(structured([
        ('001','Ganesh',8.5,.98),('999','Sita',7.2,.98),('101','Sita',2,.55)]),
        'MILK_REGISTER', people)
    assert rows[0]['code']=='001' and rows[0]['validated_confidence']>.9
    assert rows[1]['validated_confidence']<.9
    assert any('roll number not found' in warning for warning in rows[1]['warnings'])
    assert rows[2]['validated_confidence']<.9
    contradictory = ExtractionService._rows_from_structured(
        structured([('001','Sita',7.0,.98)]), 'MILK_REGISTER', people)[0]
    assert any('name conflicts' in w for w in contradictory['warnings'])




def test_owner_confirmed_date_can_fill_missing_image_date():
    from app.services.extraction import ExtractionService
    class Farmer:
        code='001'
        name='A'
    obj=structured([('001','A',5.25,.98)])
    obj['extracted_rows'][0]['date']=field(None)
    rows=ExtractionService._rows_from_structured(obj,'MILK_REGISTER',[Farmer()],
                                                verified_date=date(2026,11,14))
    assert rows[0]['collection_date']==date(2026,11,14)
    assert rows[0]['validated_confidence']>=.9
    assert rows[0]['extracted_fields']['date']['source']=='owner_selected'
    assert not any('date' in x.lower() for x in rows[0]['warnings'])

@pytest.fixture
def pilot(tmp_path,monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///'+str(tmp_path/'test.db'))
    monkeypatch.setenv('JWT_SECRET_KEY','test-'+'q'*60)
    monkeypatch.setenv('AI_PROVIDER','gemini')
    for name in list(sys.modules):
        if name=='app' or name.startswith('app.'):
            del sys.modules[name]
    from app.database import Base, engine, SessionLocal
    from app import models
    from app.main import app, get_ocr_service
    from fastapi.testclient import TestClient
    Base.metadata.create_all(engine)
    class FakeService:
        providers = [type('MockGemini',(),{'name':'gemini'})()]
        def recognize(self,image_bytes,cells,register_type):
            return {'text':'register text','provider':'gemini','words':[],'cells':[],
                    'metadata':{'model':'mock-gemini'},
                    'structured_extraction':structured([('001','Ganesh',8.5,.98),
                        ('999','Ganesh',4,.98),('002','Sita',7.5,.35)])}
    app.dependency_overrides[get_ocr_service]=lambda: FakeService()
    with TestClient(app) as client:
        r=client.post('/api/auth/register',json={
            'dairy_name':'Pilot','dairy_code':'PILOT14','name':'Owner',
            'email':'owner14@example.test','password':'secure-password-14xxxxxxxx'
        })
        assert r.status_code==201,r.text
        headers={'Authorization':'Bearer '+r.json()['access_token']}
        did=r.json()['dairy']['id']
        from app.models import Customer,DairyCenter,CenterFarmer
        with SessionLocal() as db:
            center=DairyCenter(dairy_id=did,code='C1',name='Village')
            db.add(center);db.flush()
            for code in ('001','002'):
                farmer=Customer(dairy_id=did,code=code,name=({'001':'Ganesh','002':'Sita'}[code]),active=True)
                db.add(farmer);db.flush()
                db.add(CenterFarmer(dairy_id=did,center_id=center.id,farmer_id=farmer.id))
            db.commit()
        yield client,headers,SessionLocal,did
    app.dependency_overrides.clear()
    engine.dispose()


def test_auto_queue_only_safe_matched_rows_to_check(pilot):
    client,headers,SessionLocal,did=pilot
    response=client.post('/api/scans?kind=milk&auto_queue_to_check=true&collection_date=2026-11-14&shift=morning',
        files={'file':('register.png',image_bytes(),'image/png')},headers=headers)
    assert response.status_code==200,response.text
    payload=response.json()
    assert payload['provider']=='gemini'
    assert payload['summary']['extracted_rows']==3
    assert payload['summary']['matched_rows']==2
    assert payload['summary']['unmatched_rows']==1
    assert payload['auto_queue']['queued']==1,payload['auto_queue']
    from app.models import V3MilkCollection,ScanRow
    with SessionLocal() as db:
        inserted=db.query(V3MilkCollection).filter_by(dairy_id=did,delivery_state='CHECK').all()
        assert len(inserted)==1
        assert db.query(ScanRow).filter_by(dairy_id=did).count()==3
        assert inserted[0].quantity_litres==8.5
    again=client.get('/api/scans/'+str(payload['batch_id']),headers=headers)
    assert again.status_code==200
    assert again.json()['summary']['queued_to_check']==1


def test_auto_queue_rejects_missing_shift_or_date(pilot):
    client,headers,_,_=pilot
    for q in ('kind=milk&auto_queue_to_check=true','kind=feed&auto_queue_to_check=true&collection_date=2026-11-14&shift=morning'):
        r=client.post('/api/scans?'+q,files={'file':('a.png',image_bytes(),'image/png')},headers=headers)
        assert r.status_code==422,r.text
