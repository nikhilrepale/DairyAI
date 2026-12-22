"""All three installable apps keep their identities and serve separate icons."""
import hashlib
import struct

from fastapi.testclient import TestClient
from app.main import app
from app.observability import RELEASE


def test_role_manifests_and_icons():
    client = TestClient(app)
    hashes = set()
    ids = {"owner": "/", "collector": "/ecosystem/collector.html",
           "farmer": "/ecosystem/farmer.html"}
    for role, manifest_id in ids.items():
        response = client.get(f"/{role}/manifest.webmanifest")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/manifest+json")
        assert response.headers["cache-control"] == "no-cache"
        manifest = response.json()
        assert manifest["id"] == manifest_id
        assert manifest["scope"] == manifest["start_url"] == f"/{role}/"
        for size, icon in zip((192, 512), manifest["icons"], strict=True):
            assert icon["src"] == f"/icons/{role}-{size}.png"
            assert icon["sizes"] == f"{size}x{size}"
            assert "any" in icon["purpose"].split()
            if size == 512:
                assert "maskable" in icon["purpose"].split()
            asset = client.get(icon["src"])
            assert asset.status_code == 200
            assert asset.headers["content-type"] == "image/png"
            assert asset.content.startswith(b"\x89PNG\r\n\x1a\n")
            assert struct.unpack(">II", asset.content[16:24]) == (size, size)
            hashes.add(hashlib.sha256(asset.content).hexdigest())
        html = client.get(f"/{role}/")
        assert html.status_code == 200
        assert f'/icons/{role}-192.png' in html.text
        assert f'/ecosystem/branding.css?v={RELEASE}' in html.text
    assert len(hashes) == 6


def test_shared_assets_and_legacy_push_icons():
    client = TestClient(app)
    for name in ("brand.svg", "ui.svg", "icon-192.png", "icon-512.png"):
        response = client.get(f"/icons/{name}")
        assert response.status_code == 200
        mime = "image/svg+xml" if name.endswith(".svg") else "image/png"
        assert response.headers["content-type"] == mime
        assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get("/icons/not-an-icon.svg").status_code == 404
    assert client.get("/ecosystem/branding.css").status_code == 200
