"""Restore ONLY absent historical Alembic revision files, never modify existing files or the database.
Usage (from unzipped recovery directory): python restore_missing_migrations.py C:\\path\\to\\project\\backend
"""
from __future__ import annotations
import re
import sys
from pathlib import Path

RE_REV = re.compile(r"(?m)^\s*revision(?:\s*:[^=\n]+)?\s*=\s*['\"]([a-z0-9]+)['\"]")

def find_rev(data: bytes) -> str | None:
    found = RE_REV.search(data.decode('utf-8-sig'))
    return found.group(1) if found else None

def main() -> int:
    if len(sys.argv) > 2:
        print('Usage: python restore_missing_migrations.py [backend directory]')
        return 2
    backend = Path(sys.argv[1] if len(sys.argv) == 2 else '.').resolve()
    dest = backend / 'migrations' / 'versions'
    if not (backend / 'alembic.ini').is_file() or not dest.is_dir():
        print('ERROR: supply the directory containing alembic.ini and migrations/versions; no changes made')
        return 2
    existing = {}
    for p in dest.glob('*.py'):
        rev = find_rev(p.read_bytes())
        if rev:
            existing.setdefault(rev, []).append(p)
    source = Path(__file__).resolve().parent / 'versions'
    planned = []
    for p in sorted(source.glob('*.py')):
        original = p.read_bytes()
        rev = find_rev(original)
        if not rev:
            print('ERROR: source lacks revision ID:', p.name)
            return 2
        if rev in existing:
            print('Present:', rev, ', '.join(x.name for x in existing[rev]), '(preserved)')
            continue
        target = dest / p.name
        if target.exists():
            print('ERROR: destination filename exists with unrecognized revision:', target)
            print('No new files copied. Resolve conflict manually.')
            return 2
        planned.append((p,target,rev))
    print('BACKEND:',backend)
    for p,target,rev in planned:
        target.write_bytes(p.read_bytes())
        print('RESTORED:',rev,target.name)
    print('Restored',len(planned),'missing historical revision(s).')
    print('No database operations performed. Next: python -m alembic heads; python -m alembic current')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
