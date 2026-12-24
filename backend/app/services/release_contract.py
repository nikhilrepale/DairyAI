"""One release bump/check command; no application imports or third-party deps.

Run from repository root:
    python backend/app/services/release_contract.py --set 494
    python backend/app/services/release_contract.py --check
The backend release number is authoritative; cache name, worker, update manager,
and versioned HTML assets are stamped together. Feature-version CSS classes,
request formats and IndexedDB schema names are deliberately not changed.
"""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
ROLE_PAGES = ('index.html', 'ecosystem/collector.html', 'ecosystem/farmer.html')
PAGES = (*ROLE_PAGES, 'ecosystem/entries.html', 'ecosystem/farmers.html',
         'ecosystem/owner.html', 'onboarding/join.html', 'onboarding/staff.html',
         'platform-admin/index.html')
MARKERS = {
    'backend/app/observability.py': rb'(?m)^RELEASE = "(\d+)"',
    'frontend/service-worker.js': rb'(?m)^const RELEASE = "(\d+)";',
    'frontend/pwa-update.js': rb"(?m)^\s*const RELEASE='(\d+)';",
}
CACHE = rb'(?m)^const CACHE_NAME = "dairyai-shell-v(\d+)-safe-update";'
ASSET = rb"(?<=[?&]v=)\d+(?=[\"'&#])"
META = rb'(?<=name="dairyai-release" content="v)\d+(?=-|")'


def exactly_one(data, pattern, path):
    matches = list(re.finditer(pattern, data))
    if len(matches) != 1:
        raise ValueError(f'{path}: expected exactly one release marker, got {len(matches)}')
    return matches[0]


def release_number(root=ROOT):
    path, pattern = next(iter(MARKERS.items()))
    return exactly_one((root / path).read_bytes(), pattern, path).group(1).decode()


def replace_group(data, match, release):
    start, end = match.span(1)
    return data[:start] + release + data[end:]


def plan(root=ROOT, target=None):
    """Construct/validate all files without writing; also used to check drift."""
    current = release_number(root)
    release = str(target if target is not None else current)
    if not re.fullmatch(r'[1-9]\d*', release):
        raise ValueError('Release must be a positive integer')
    wanted = release.encode()
    original = {}
    stamped = {}
    for path, pattern in MARKERS.items():
        data = original[path] = (root / path).read_bytes()
        updated = replace_group(data, exactly_one(data, pattern, path), wanted)
        if path.endswith('service-worker.js'):
            updated = replace_group(updated, exactly_one(updated, CACHE, path), wanted)
        stamped[path] = updated
    for relative in PAGES:
        path = 'frontend/' + relative
        data = original[path] = (root / path).read_bytes()
        if not re.search(ASSET, data):
            raise ValueError(f'{path}: no versioned assets')
        stamped[path] = re.sub(META, wanted, re.sub(ASSET, wanted, data))
        if relative in ROLE_PAGES and b'/pwa-update.js?v=' + wanted not in stamped[path]:
            raise ValueError(f'{path}: missing versioned PWA update manager')
        if relative == 'index.html' and not re.search(META, data):
            raise ValueError(f'{path}: missing release meta tag')
    return release, {path: data for path, data in stamped.items() if data != original[path]}


def assert_release_contract(root=ROOT, expected=None):
    release, changes = plan(root)
    if expected is not None and release != str(expected):
        raise ValueError(f'Backend release {release} differs from expected {expected}')
    if changes:
        raise ValueError(f'Release {release} mismatch: ' + ', '.join(changes))
    return release


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--check', action='store_true', help='fail if any release marker differs')
    group.add_argument('--set', metavar='RELEASE', help='stamp every runtime release marker')
    args = parser.parse_args()
    try:
        if args.set is not None:
            release, changes = plan(ROOT, args.set)
            # Plan validates all required files before modifying any.
            for path, data in changes.items():
                (ROOT / path).write_bytes(data)
            print(f'Stamped release {release}: {len(changes)} files')
        print(f'DairyAI release {assert_release_contract()}: all runtime markers match')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Release check FAILED: {exc}\n')


if __name__ == '__main__':
    main()
