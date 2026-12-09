#!/usr/bin/env python3
"""CI/guard: repo files must be inside the frozen plan; counts must match FROZEN_COUNTS.json."""
import csv, json, subprocess, sys
R = subprocess.run(['git','rev-parse','--show-toplevel'],capture_output=True,text=True).stdout.strip()
fz = json.load(open(f'{R}/plan/FROZEN_COUNTS.json'))
led = list(csv.DictReader(open(f'{R}/plan/FILE_LEDGER.csv')))
planned = {r['path'] for r in led}
tracked = set(subprocess.run(['git','ls-files'],capture_output=True,text=True,cwd=R).stdout.split())
tracked = {t for t in tracked if not t.startswith(('plan/','archive/'))}
errs = []
if len(led) != fz['total']: errs.append(f"ledger rows {len(led)} != frozen {fz['total']}")
extra = sorted(tracked - planned)
if extra: errs.append(f"{len(extra)} tracked files outside the plan (need amendment): {extra[:10]}")
prog = list(csv.DictReader(open(f'{R}/plan/PROGRESS.csv')))
done = [p for p in prog if p['done_commit']]
print(f"plan files {fz['total']} | attempts {fz['attempts']} | done {len(done)} | remaining {fz['attempts']-len(done)}")
sys.exit(1 if errs else 0) if not print('\n'.join(errs)) else None
