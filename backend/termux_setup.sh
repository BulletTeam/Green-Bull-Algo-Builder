#!/bin/sh
# Prepare a checked-out development branch. Never starts downloads or changes tokens.
set -eu
cd "$(dirname "$0")/.."
ROOT=$(pwd -P)
export GB_HOME="${GB_HOME:-$HOME/greenbull-data}"
case "${1:-prepare}" in
  prepare)
    command -v pkg >/dev/null || { echo 'Run inside Termux'; exit 1; }
    # Use Termux native lxml, avoiding a PyPI source build on Android.
    pkg install -y python python-pip python-numpy python-pandas python-lxml
    python -c "from lxml import etree"
    python -m pip install -r backend/requirements-data.txt
    python backend/deploy_check.py
    python -m unittest discover -s backend -p 'test_*.py' -v
    python builder/make.py
    python -m py_compile builder/algo_builder.py
    if command -v node >/dev/null; then
      node backend/test_data_center_ui.js
    fi
    echo 'Prepared; run the explicit live preflight before sync.'
    ;;
  boot)
    # Explicit opt-in only; requires the Termux:Boot app and successful probes.
    python backend/deploy_check.py --live
    python - "$ROOT" "$GB_HOME" <<'PY'
import shlex, sys
from pathlib import Path
root, home = map(lambda s: str(Path(s).resolve()), sys.argv[1:])
p = Path.home()/'.termux/boot/greenbull-data-sync'
p.parent.mkdir(parents=True, exist_ok=True)
with p.open('x') as f:
    f.write('#!/data/data/com.termux/files/usr/bin/sh\n'
            'export GB_HOME='+shlex.quote(home)+'\n'
            'cd '+shlex.quote(root+'/backend')+' || exit 1\n'
            'exec python central_sync.py loop >> "$GB_HOME/boot-sync.log" 2>&1\n')
p.chmod(0o700)
print('Boot hook created; enable Termux:Boot and review Android battery settings.')
PY
    ;;
  *) echo 'Usage: sh backend/termux_setup.sh [prepare|boot]'; exit 2 ;;
esac
