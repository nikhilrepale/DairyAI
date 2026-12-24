"""Immutable build metadata; the live DB revision is checked on each readiness request."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re

from alembic.script import ScriptDirectory
from sqlalchemy import text


@lru_cache(maxsize=4)
def migration_heads(directory: Path) -> tuple[str, ...]:
    # Read the packaged migration graph, rather than maintaining a second,
    # easily forgotten Alembic revision in the version endpoint.
    return tuple(sorted(ScriptDirectory(str(directory)).get_heads()))


def schema_state(engine, directory: Path) -> tuple[tuple[str, ...], tuple[str, ...], bool]:
    expected = actual = ()
    try:
        expected = migration_heads(directory)
        if not expected:
            return expected, actual, False
        with engine.connect() as conn:
            actual = tuple(sorted(conn.execute(text('SELECT version_num FROM alembic_version')).scalars()))
        return expected, actual, actual == expected
    except Exception:
        # Missing migration files, DB outage, unknown or partial revisions
        # must NEVER allow a new shell to activate.
        return expected, actual, False


ROLE_FILES = {
    '/': 'index.html', '/owner/': 'index.html',
    '/collector/': 'ecosystem/collector.html', '/farmer/': 'ecosystem/farmer.html',
    '/owner/manifest.webmanifest': 'manifest.json',
    '/collector/manifest.webmanifest': 'ecosystem/collector-manifest.json',
    '/farmer/manifest.webmanifest': 'ecosystem/farmer-manifest.json',
    '/farmer-manifest.json': 'ecosystem/farmer-manifest.json',
}


@lru_cache(maxsize=4)
def required_shell_paths(root: Path) -> tuple[str, ...]:
    """The worker owns the required-file contract; read it from one place."""
    worker = (root / 'service-worker.js').read_text(encoding='utf-8')
    required = re.search(r'const REQUIRED_SHELL_ASSETS = \[(.*?)\];', worker, re.S)
    return tuple(dict.fromkeys(re.findall(r'"(/[^"]+)"', required.group(1)))) if required else ()


@lru_cache(maxsize=4)
def missing_required_shell_routes(app, root: Path) -> tuple[str, ...]:
    """A packaged file is not necessarily reachable through FastAPI's router.

    Inspect the fully constructed routing table once per process. The HTTP
    regression test additionally checks the response status and content digest.
    """
    from starlette.routing import Match
    try:
        paths = required_shell_paths(root)
    except (OSError, UnicodeError):
        return ('/service-worker.js',)
    missing = []
    for path in paths:
        scope = {'type': 'http', 'method': 'GET', 'path': path, 'root_path': '',
                 'headers': [], 'query_string': b'', 'scheme': 'https'}
        if not any(route.matches(scope)[0] == Match.FULL for route in app.router.routes):
            missing.append(path)
    return tuple(missing)


@lru_cache(maxsize=4)
def build_assets(root: Path, release: str):
    """Static deployment files are immutable for this process; hash them once."""
    hashes = {}
    paths = list(root.iterdir())
    for directory in ('ecosystem', 'icons', 'onboarding', 'platform-admin'):
        paths.extend((root / directory).rglob('*'))
    for path in paths:
        if path.is_file() and path.suffix in ('.html', '.js', '.css', '.json', '.svg', '.png', '.webmanifest'):
            hashes['/' + path.relative_to(root).as_posix()] = sha256(path.read_bytes()).hexdigest()[:12]
    for url, relative in ROLE_FILES.items():
        if '/' + relative in hashes:
            hashes[url] = hashes['/' + relative]
    # A release number in Python is not evidence that all three UI shells
    # were deployed. Fail closed on a mismatched role shell / update manager.
    try:
        marker = '/pwa-update.js?v=' + release + '"'
        role_pages = [(root / ROLE_FILES[url]).read_text(encoding='utf-8')
                      for url in ('/owner/', '/collector/', '/farmer/')]
        shell_ready = all(marker in page and all(v == release for v in
                          re.findall(r"""[?&]v=(\d+)(?=["'&#])""", page))
                          for page in role_pages)
        shell_ready = shell_ready and ("const RELEASE='" + release + "'") in (
            root / 'pwa-update.js').read_text(encoding='utf-8')
        worker = (root / 'service-worker.js').read_text(encoding='utf-8')
        shell_ready = shell_ready and ('const RELEASE = "' + release + '"') in worker
        # Share the worker's required asset contract instead of duplicating
        # its growing list in Python. Missing files cannot signal readiness.
        urls = required_shell_paths(root)
        shell_ready = shell_ready and bool(urls) and all(url in hashes for url in urls)
    except (OSError, UnicodeError):
        shell_ready = False
    return hashes, shell_ready
