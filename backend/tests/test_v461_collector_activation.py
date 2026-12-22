"""Collector install contexts must redeem one verified invitation only once."""
from urllib.parse import parse_qs, urlsplit
from datetime import timedelta
from test_whatsapp_magic_and_collector_password import pilot, api_token
from fastapi.testclient import TestClient
from app.main import app
from app.models import AppInstallHandoff
from app.services import device_sessions as ds


def test_collector_install_survives_separate_contexts_and_only_activates_once(pilot):
    client, Session, ids = pilot
    owner = api_token(client, 'owner@sample.invalid', 'Owner2026')
    headers = {'Authorization': 'Bearer ' + owner}
    result = client.post('/api/v3/owner/collectors', json={
        'name': 'Milk Collector', 'phone': '9567890123',
        'center_id': ids['center'], 'password': 'Milk2026'}, headers=headers)
    assert result.status_code == 201, result.text
    invite = client.post(f'/api/v3/owner/collectors/{result.json()["user_id"]}/invite', headers=headers)
    assert invite.status_code == 200, invite.text
    secret = parse_qs(urlsplit(invite.json()['url']).fragment)['invite'][0]
    base = '/api/auth/install/collector'
    pin = {'pin': '6492', 'confirm_pin': '6492'}
    first = client.post(base + '/prepare', json={'invite': secret})
    assert first.status_code == 200
    assert 1800 < first.json()['expires_in_seconds'] <= 86400
    assert secret not in first.headers['set-cookie']
    assert 'httponly' in first.headers['set-cookie'].lower()
    with TestClient(app, base_url='https://my-temporary.trycloudflare.com') as installed:
        assert installed.post(base + '/info', json={}).status_code == 404
        second = installed.post(base + '/prepare', json={'invite': secret})
        assert second.status_code == 200
        assert client.post(base + '/info', json={}).status_code == 200
        assert installed.post(base + '/info', json={}).status_code == 200
        assert installed.post(base + '/activate', json={**pin, 'confirm_pin': '7294'}).status_code == 422
        assert installed.post(base + '/info', json={}).status_code == 200
        activated = installed.post(base + '/activate', json=pin)
        assert activated.status_code == 200, activated.text
        assert installed.get('/api/v3/me', headers={
            'Authorization': 'Bearer ' + activated.json()['access_token']}).status_code == 200
        assert client.post(base + '/activate', json=pin).status_code == 410
        assert client.post(base + '/prepare', json={'invite': secret}).status_code == 410
        assert installed.post('/api/auth/device-session/collector/logout').status_code == 200
        assert installed.post('/api/auth/device-pin-login', json={'role':'collector','pin':'7294'}).status_code == 401
        assert installed.post('/api/auth/device-pin-login', json={'role':'collector','pin':'6492'}).status_code == 200
    with Session() as db:
        assert db.query(AppInstallHandoff).filter_by(role='collector', consumed_at=None).count() == 0
