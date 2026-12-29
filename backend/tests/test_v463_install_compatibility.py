"""Browser-first activation and isolated installed-app regression coverage."""
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from fastapi.testclient import TestClient
from app.main import app
from app.models import FarmerInvite
from app.routes import onboarding
from test_v460_farmer_passwordless import make_invite, assert_farmer, BASE, REFRESH
from test_whatsapp_magic_and_collector_password import pilot

ORIGIN = 'https://my-temporary.trycloudflare.com'
TRANSFER = '/api/v3/onboarding/session/install-link'


def test_browser_first_then_install_with_isolated_cookie_storage(pilot):
    browser, Session, ids = pilot
    original = make_invite(Session, ids)
    # Browser install unsupported: directly claim the trusted original invite.
    assert browser.post(BASE+'/prepare', json={'invite': original}).status_code == 200
    result = browser.post(BASE+'/claim', json={'invite': original})
    assert_farmer(browser, result)
    assert browser.post(BASE+'/claim', json={'invite': original}).status_code == 410
    headers = {'Authorization': 'Bearer '+result.json()['access_token']}
    assert browser.post(TRANSFER).status_code == 401
    with TestClient(app, base_url=ORIGIN) as isolated:
        # A JWT alone must not issue a transferable credential.
        assert isolated.post(TRANSFER, headers=headers).status_code == 401
        assert isolated.post(REFRESH).status_code == 401
        first = browser.post(TRANSFER, headers=headers)
        assert first.status_code == 200, first.text
        assert first.headers['cache-control'] == 'no-store'
        assert first.json()['expires_in_seconds'] == 600
        old_transfer = parse_qs(urlsplit(first.json()['url']).fragment)['invite'][0]
        second = browser.post(TRANSFER, headers=headers)
        assert second.status_code == 200, second.text
        link = urlsplit(second.json()['url'])
        assert link.query == 'invite=1'
        token = parse_qs(link.fragment)['invite'][0]
        assert token != original and token != old_transfer
        assert isolated.post(BASE+'/claim', json={'invite': old_transfer}).status_code == 410
        assert_farmer(isolated, isolated.post(BASE+'/claim', json={'invite': token}))
        assert isolated.post(BASE+'/claim', json={'invite': token}).status_code == 410
        device = isolated.cookies.get('dairyai_farmer_device')
        assert device
    # Cold launch without sessionStorage/JWT still opens passwordlessly.
    with TestClient(app, base_url=ORIGIN) as cold:
        cold.cookies.set('dairyai_farmer_device', device, path='/')
        assert_farmer(cold, cold.post(REFRESH))
    assert_farmer(browser, browser.post(REFRESH))
    third = browser.post(TRANSFER, headers=headers)
    assert third.status_code == 200
    expired = parse_qs(urlsplit(third.json()['url']).fragment)['invite'][0]
    with Session() as db:
        row = db.query(FarmerInvite).filter_by(token_hash=onboarding.token_digest(expired)).one()
        row.expires_at = onboarding.now()-timedelta(seconds=1)
        db.commit()
    with TestClient(app, base_url=ORIGIN) as cold:
        assert cold.post(BASE+'/claim', json={'invite': expired}).status_code == 410


def test_role_activation_manifests_are_present_before_javascript(pilot):
    client, _, _ = pilot
    for role in ('owner', 'collector', 'farmer'):
        page = client.get('/'+role+'/activate')
        assert page.status_code == 200
        assert page.headers['cache-control'] == 'no-store'
        assert 'href="/'+role+'/manifest.webmanifest"' in page.text
        assert 'href="/icons/'+role+'-192.png"' in page.text
        for asset in ('/onboarding/pwa-dialog.js', '/onboarding/install-flow.js',
                      '/onboarding/pwa-install.js', '/onboarding/pwa-dialog.css'):
            assert asset+'?v='+client.get('/api/version').json()['release'] in page.text
            response = client.get(asset)
            assert response.status_code == 200
            assert response.headers['cache-control'] == 'no-store'
        manifest = client.get('/'+role+'/manifest.webmanifest').json()
        assert manifest['start_url'] == '/'+role+'/'
        assert manifest['scope'] == '/'+role+'/'


def test_install_diagnostic_does_not_accept_credentials_or_unbounded_labels(pilot):
    client, _, _ = pilot
    data = dict(role='farmer', platform='android', browser='samsung', os_major=10,
        browser_major=22, secure=True, manifest=True, service_worker='failed',
        native_prompt=False, outcome='browser_continue')
    url = '/api/auth/install/diagnostic'
    assert client.post(url, json=data).status_code == 204
    assert client.post(url, json={**data, 'invite': 'private'}).status_code == 422
    assert client.post(url, json={**data, 'browser': 'arbitrary browser string'}).status_code == 422
