"""Discover test suites, use the Node built-in runner, propagate failure."""
import os
from pathlib import Path
import subprocess
root=Path(__file__).resolve().parents[2]
files=sorted([*root.glob('tests/*.test.cjs'), *root.glob('frontend/tests/*.cjs'),
              *root.glob('frontend/tests/*.js')])
if not files:
    raise SystemExit('No frontend tests found')
env=dict(os.environ, NODE_PATH=str(root/'scripts/ci/node_modules'))
raise SystemExit(subprocess.run(['node','--test',*[str(p) for p in files]],cwd=root,env=env).returncode)
