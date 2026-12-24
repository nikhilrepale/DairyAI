"""Pure release checks catch accidental old version constants before deployment."""
from pathlib import Path
import shutil
import pytest

from app.services.release_contract import (
    ROOT, MARKERS, PAGES, assert_release_contract, plan, release_number,
)


def test_packaged_release_consistent():
    assert assert_release_contract(ROOT) == release_number(ROOT)


def fixture_copy(tmp_path):
    for path in [*MARKERS, *('frontend/' + page for page in PAGES)]:
        dst = tmp_path / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, dst)


def test_reject_old_worker_and_role_html_then_stamp_every_marker(tmp_path):
    fixture_copy(tmp_path)
    current = release_number(ROOT)
    prior = str(int(current) - 1)
    worker = tmp_path / 'frontend/service-worker.js'
    worker.write_bytes(worker.read_bytes().replace(
        f'const RELEASE = "{current}";'.encode(),
        f'const RELEASE = "{prior}";'.encode()))
    page = tmp_path / 'frontend/ecosystem/collector.html'
    page.write_bytes(page.read_bytes().replace(
        f'/pwa-update.js?v={current}'.encode(),
        f'/pwa-update.js?v={prior}'.encode()))
    with pytest.raises(ValueError) as error:
        assert_release_contract(tmp_path)
    assert 'service-worker.js' in str(error.value)
    assert 'collector.html' in str(error.value)
    future = str(int(current) + 1)
    release, files = plan(tmp_path, future)
    assert release == future and len(files) == len(MARKERS) + len(PAGES)
    for path, data in files.items():
        (tmp_path / path).write_bytes(data)
    assert assert_release_contract(tmp_path, future) == future
    assert f'dairyai-shell-v{future}-safe-update'.encode() in worker.read_bytes()
    assert plan(tmp_path)[1] == {}


def test_missing_role_marker_does_not_write_partial_release(tmp_path):
    fixture_copy(tmp_path)
    page = tmp_path / 'frontend/index.html'
    page.write_bytes(page.read_bytes().replace(b'/pwa-update.js?v=', b'/other.js?v='))
    before = (tmp_path / 'backend/app/observability.py').read_bytes()
    with pytest.raises(ValueError, match='missing versioned PWA update manager'):
        plan(tmp_path, '999')
    assert (tmp_path / 'backend/app/observability.py').read_bytes() == before


def test_manifest_rejects_mixed_role_asset_even_when_worker_and_manager_match(tmp_path):
    from app.services.deployment import build_assets
    fixture_copy(tmp_path)
    current = release_number(ROOT)
    # Minimal required asset list with real role aliases; no live DB is used.
    worker = tmp_path / 'frontend/service-worker.js'
    worker.write_bytes(f'const RELEASE = "{current}";\nconst REQUIRED_SHELL_ASSETS = ["/owner/"];'.encode())
    assert build_assets(tmp_path / 'frontend', current)[1]
    page = tmp_path / 'frontend/ecosystem/collector.html'
    page.write_bytes(page.read_bytes().replace(
        f'collector-fast.js?v={current}'.encode(),
        f'collector-fast.js?v={int(current)-1}'.encode()))
    build_assets.cache_clear()
    assert not build_assets(tmp_path / 'frontend', current)[1]
