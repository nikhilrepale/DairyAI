"""Run legacy tests in an isolated, credential-free subprocess, failing closed."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]


def isolated_env(tmp):
    # Deliberately do not inherit DATABASE_URL, external providers, or bootstrap
    # credentials, including when run from a developer's production shell.
    keep = ('PATH', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT',
            'LD_LIBRARY_PATH', 'LANG', 'LC_ALL', 'PLAYWRIGHT_BROWSERS_PATH',
            'CHROMIUM_PATH', 'NODE_PATH')
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(HOME=str(tmp), USERPROFILE=str(tmp), TMP=str(tmp),
               TEMP=str(tmp), TMPDIR=str(tmp), DAIRYAI_ENV='test', DAIRYAI_CI_ISOLATED='1',
               DATABASE_URL='sqlite:///' + (tmp / 'isolated.db').as_posix(),
               JWT_SECRET_KEY='ci-only-not-production-' + 'x'*48,
               REPORT_WORKER_ENABLED='0', DAIRYAI_FCM_INLINE_DISPATCH='0',
               PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(ROOT / 'backend'))
    return env


def assert_junit(path):
    root = ET.parse(path).getroot()
    cases = list(root.iter('testcase'))
    if not cases or any(c.find('skipped') is not None or c.find('failure') is not None or c.find('error') is not None for c in cases):
        raise SystemExit('Missing, skipped or unsuccessful test cases: ' + str(path))
    print(f'{path.name}: {len(cases)} successful test cases')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('suite', choices=('backend', 'browser'))
    p.add_argument('--output', type=Path, default=ROOT / 'ci-results')
    args = p.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='dairyai-ci-') as directory:
        env = isolated_env(Path(directory))
        if args.suite == 'backend':
            # Separate processes avoid app-module/fixture cross-contamination.
            commands = [
                (ROOT / 'backend', [sys.executable, '-m', 'pytest', '-q', 'tests',
                                    '--junitxml', str(out / 'backend.xml')]),
                (ROOT, [sys.executable, '-m', 'pytest', '-q', 'tests',
                        '--junitxml', str(out / 'harness.xml')]),
            ]
        else:
            files = sorted((ROOT / 'frontend/tests').glob('test_*_browser.py'))
            if not files:
                raise SystemExit('No browser tests found')
            commands = [(ROOT, [sys.executable, str(f)]) for f in files]
        status = 0
        for cwd, command in commands:
            code = subprocess.run(command, cwd=cwd, env=env).returncode
            if code:
                status = 1
        if status == 0 and args.suite == "backend":
            for report in (out / "backend.xml", out / "harness.xml"):
                assert_junit(report)
        return status


if __name__ == '__main__':
    raise SystemExit(main())
