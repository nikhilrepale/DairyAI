"""Invitation entry points stay outside service-worker caches and preserve role identity."""
from fastapi.testclient import TestClient
from app.main import app
from app.observability import RELEASE


def test_private_activation_pages_are_not_cacheable():
    client = TestClient(app)
    for role in ("owner", "collector", "farmer"):
        response = client.get(f"/{role}/activate?invite=1")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert f"/onboarding/pwa-install.js?v={RELEASE}" in response.text
        manifest = client.get(f"/{role}/manifest.webmanifest").json()
        assert manifest["start_url"] == f"/{role}/"
        assert "invite" not in str(manifest)


def test_activation_scripts_have_fresh_aliases():
    client = TestClient(app)
    for path in ("/farmer/activation.js", "/onboarding/staff-activation.js",
                 "/onboarding/pwa-install.js"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert "javascript" in response.headers["content-type"]
