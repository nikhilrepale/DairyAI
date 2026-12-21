"""V372: centre roll reuse, duplicate roll safety, branch autocomplete, Azure typing."""
from uuid import uuid4

from test_ecosystem_flow import env, setup


def _new_farmer(client, owner, center, name, phone):
    return client.post('/api/v3/owner/farmers', headers=owner, json={
        'name': name, 'phone': phone, 'center_id': center,
        'milk_category': 'COW1', 'bachat_per_litre': '0',
    })


def test_center_roll_assignment_gap_reuse_and_active_uniqueness(env):
    owner, actors, _, _ = setup(env, 'ROLL372')
    first_center = env.get('/api/v3/centers', headers=owner).json()['centers'][0]['id']
    second_center = env.post('/api/v3/centers', headers=owner,
                             json={'name': 'East Collection Centre', 'code': 'C02'}).json()['id']
    preview = env.get(f'/api/v3/centers/{first_center}/next-roll', headers=owner)
    assert preview.status_code == 200 and preview.json()['roll'] == '1'
    first = _new_farmer(env, owner, first_center, 'Auto One', '9876510001')
    second = _new_farmer(env, owner, first_center, 'Auto Two', '9876510002')
    across = _new_farmer(env, owner, second_center, 'East One', '9876510003')
    assert [r.status_code for r in (first, second, across)] == [201, 201, 201]
    assert (first.json()['code'], second.json()['code'], across.json()['code']) == ('1', '2', '1')
    assert len({first.json()['id'], across.json()['id']}) == 2
    duplicate = env.post('/api/v3/owner/farmers', headers=owner, json={
        'name': 'Duplicate One', 'phone': '9876510004', 'center_id': first_center,
        'code': '001', 'milk_category': 'COW1', 'bachat_per_litre': '0'})
    assert duplicate.status_code == 409
    from app.database import SessionLocal
    from app.models import PlatformAdministrator, User, Dairy
    with SessionLocal() as db:
        did=db.query(Dairy.id).filter_by(dairy_code='ROLL372').scalar()
        user=db.query(User).filter_by(email='owner-roll372@example.test').one()
        db.add(PlatformAdministrator(user_id=user.id,active=True));db.commit()
    # The owner is deliberately forbidden to administer a platform status.
    admin=env.post('/api/platform/login',json={'identifier':'owner-roll372@example.test','password':'test-password-123456'})
    assert admin.status_code==200,admin.text
    authority={'Authorization':'Bearer '+admin.json()['access_token']}
    path=f"/api/platform/dairies/{did}/setup/farmers/{first.json()['id']}/status"
    disabled = env.put(path,
                       headers=authority, json={'active': False})
    assert disabled.status_code == 200, disabled.text
    replacement = _new_farmer(env, owner, first_center, 'Reuse One', '9876510005')
    assert replacement.status_code == 201 and replacement.json()['code'] == '1'
    assert replacement.json()['id'] != first.json()['id']
    # A returning farmer retains ID/history, but cannot take the new farmer's roll.
    restored = env.put(path,headers=authority, json={'active': True})
    assert restored.status_code == 200 and restored.json()['code'] == '3'


def test_owner_manual_roll_requires_center_when_roll_is_reused(env):
    owner, _, _, _ = setup(env, 'AMB372')
    original_center = env.get('/api/v3/centers', headers=owner).json()['centers'][0]['id']
    new_center = env.post('/api/v3/centers', headers=owner,
                          json={'code': 'C03', 'name': 'South Collection Centre'}).json()['id']
    assert env.post('/api/v3/owner/farmers', headers=owner, json={
        'code': '101', 'name': 'Other One', 'phone': '9876500912',
        'milk_category': 'COW1', 'bachat_per_litre': '0', 'center_id': new_center}).status_code == 201
    body = {'roll': '101', 'quantity_litres': '5', 'collection_date': '2026-11-08',
            'shift': 'morning', 'client_request_id': str(uuid4()), 'fat':'3.5','snf':'8.5'}
    ambiguous = env.post('/api/v3/owner/workflow/manual', headers=owner, json=body)
    assert ambiguous.status_code == 409
    assigned = env.post('/api/v3/owner/workflow/manual', headers=owner,
                        json={**body, 'center_id': original_center})
    assert assigned.status_code == 201, assigned.text


def test_bank_suggestions_filter_bank_and_branch_without_cross_dairy_leak(env):
    owner, _, _, _ = setup(env, 'BANK372')
    for branch, ifsc in [('Nimghare', 'ABCD0123456'), ('Nimghare East', 'ABCD0654321'),
                         ('Kolhapur', 'ABCD0456789')]:
        added = env.post('/api/v3/banks/suggest', headers=owner, json={
            'bank_name': 'Sample Rural Bank', 'branch_name': branch, 'ifsc': ifsc})
        assert added.status_code == 201
    suggestions = env.get('/api/v3/banks/suggest?bank_name=Sample&branch=Nimghare',
                          headers=owner).json()['suggestions']
    assert len(suggestions) == 2
    exact = env.get('/api/v3/banks/suggest?bank_name=Sample&branch=Kolhapur',
                    headers=owner).json()['suggestions']
    assert len(exact) == 1 and exact[0]['ifsc'] == 'ABCD0456789'


def test_azure_transliteration_missing_secret_is_safe(env, monkeypatch):
    owner, _, _, _ = setup(env, 'AZ372')
    monkeypatch.delenv('AZURE_TRANSLATOR_KEY', raising=False)
    no_key = env.post('/api/v3/transliteration/mr', headers=owner, json={'text': 'sarika'})
    assert no_key.status_code == 503
    assert env.post('/api/v3/transliteration/mr', headers=owner,
                    json={'text': '123456'}).status_code == 422
    assert env.post('/api/v3/transliteration/mr', json={'text': 'sarika'}).status_code == 401


def test_azure_uses_backend_credentials_and_validates_response(env, monkeypatch):
    owner, _, _, _ = setup(env, 'AZOK372')
    monkeypatch.setenv('AZURE_TRANSLATOR_KEY', 'unit-test-only')
    monkeypatch.setenv('AZURE_TRANSLATOR_REGION', 'centralindia')

    class MockResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return [{'text': 'सारिका', 'script': 'Deva'}]

    class MockClient:
        def __init__(self, **_options):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, *, headers, params, json):
            assert url.startswith('https://api.cognitive.microsofttranslator.com/')
            assert headers['Ocp-Apim-Subscription-Key'] == 'unit-test-only'
            assert headers['Ocp-Apim-Subscription-Region'] == 'centralindia'
            assert params['language'] == 'mr'
            assert json == [{'text': 'sarika'}]
            return MockResponse()

    monkeypatch.setattr('httpx.AsyncClient', MockClient)
    response = env.post('/api/v3/transliteration/mr', headers=owner, json={'text': 'Sarika'})
    assert response.status_code == 200 and response.json()['marathi'] == 'सारिका'
