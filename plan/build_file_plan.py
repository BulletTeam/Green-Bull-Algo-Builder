#!/usr/bin/env python3
"""Builds the frozen FILE_PLAN ledger. Re-run only through a recorded amendment."""
import re, subprocess, csv, json, collections, sys
ROOT = subprocess.run(['git','rev-parse','--show-toplevel'],capture_output=True,text=True).stdout.strip()
BASELINE = '0b339c7'
def sh(*a): return subprocess.run(a,capture_output=True,text=True,cwd=ROOT).stdout
bp = open(f'{ROOT}/MASTER_BLUEPRINT.md').read()
items = {}
sec = {}
for m in re.finditer(r"^- \[( |x|~)\] \*\*(GB-(\d\d)-\d\d)\*\* — (.*)$", bp, re.M):
    items[m.group(2)] = (m.group(1) == 'x', m.group(4).strip())
OPEN = sorted(i for i,(d,_) in items.items() if not d)
# files at the freeze baseline (frozen list) -------------------------------------------------
base_files = sh('git','ls-tree','-r','--name-only',BASELINE).split()
tree = open(f'{ROOT}/EXECUTION_TREE.md').read()
led = {}
for p,ids,st,_,_ in re.findall(r"^\| `([^`]+)` \| ([^|]*)\| ([^|]*)\| ([^|]*)\| ([^|]*)\|", tree, re.M):
    led[p] = (re.findall(r"GB-\d\d-\d\d", ids), st.strip())
agent = json.load(open(f'{ROOT}/plan/agent_items.json'))
NEW = json.load(open(f'{ROOT}/plan/new_files.json'))      # path -> {items, purpose, test}
def kind(p, st):
    if p in ('builder/algo_builder.py','builder/ui.html') or 'generated' in st: return 'generated'
    if p.endswith('__init__.py') or 'package marker' in st: return 'package_marker'
    if 'compatibility alias' in st: return 'compat_alias'
    if re.search(r'(^|/)test_[^/]*$|_ci\.py$|_browser\.py$', p): return 'test'
    return 'source'
owners = collections.defaultdict(set)      # file -> open items
for p,(ids,_) in led.items():
    for i in ids:
        if i in OPEN: owners[p].add(i)
for it,fs in agent.items():
    if it in OPEN:
        for f in fs: owners[f].add(it)
for p,meta in NEW.items():
    for i in meta['items']: owners[p].add(i)
rows = []
for p in sorted(set(base_files)|set(NEW)):
    st = led.get(p,([],'not in baseline ledger'))[1]
    isnew = p in NEW
    k = kind(p, st) if not isnew else ('test' if re.search(r'test_',p) else 'source')
    op = sorted(owners.get(p,[]))
    if isnew: status = 'NOT_STARTED'
    elif op and k not in ('generated','package_marker','compat_alias'): status = 'PARTIAL'
    else: status = 'COMPLETE'
    first = min((int(i[3:5]) for i in op), default=99)
    rows.append(dict(path=p,kind=k,status=status,items=';'.join(op),section=first,new=isnew))
rows.sort(key=lambda r:(r['section'], 0 if r['new'] else 1, r['path']))
n=0
for r in rows:
    if r['status']=='COMPLETE': r['attempt']=''; r['batch']=''
    else:
        n+=1; r['attempt']=f"A{n:03d}"; r['batch']=f"B{(n-1)//10+1:02d}"
c = collections.Counter(r['status'] for r in rows)
out = f'{ROOT}/plan'
with open(f'{out}/FILE_LEDGER.csv','w',newline='') as f:
    w=csv.writer(f); w.writerow(['batch','attempt','path','kind','status','open_items_to_prove','section'])
    for r in rows: w.writerow([r['batch'],r['attempt'],r['path'],r['kind'],r['status'],r['items'],r['section']])
with open(f'{out}/ITEM_FILE_MATRIX.csv','w',newline='') as f:
    w=csv.writer(f); w.writerow(['item','title','files_total','attempts','file_list'])
    for i in OPEN:
        fl=[r for r in rows if i in r['items'].split(';')]
        w.writerow([i,items[i][1],len(fl),' '.join(r['attempt'] for r in fl),' '.join(r['path'] for r in fl)])
summary = dict(baseline=BASELINE, total=len(rows), complete=c['COMPLETE'], partial=c['PARTIAL'], not_started=c['NOT_STARTED'], attempts=n, batches=(n+9)//10, open_items=len(OPEN), done_items=len(items)-len(OPEN), items=len(items))
json.dump(summary, open(f'{out}/FROZEN_COUNTS.json','w'), indent=1)
print(summary)
noowner=[i for i in OPEN if not any(i in r['items'].split(';') for r in rows)]
print('open items without file:',noowner)

# ---- per-file feature checks + docs -------------------------------------------------------
import os
UNIVERSAL = ["every item below proven by a test that FAILS on baseline main and PASSES on the new head",
             "end-to-end path works (UI/API -> logic -> storage -> back), not a stub",
             "missing / stale / failed states are explicit, never silent defaults",
             "no secrets in code/logs; live gates stay closed (fail-closed fixture tests only)",
             "exact-head CI green (pg-runtime-integration, offline-tests, mongo-paper-recovery, android)"]
with open(f'{out}/FILE_CHECKS.md','w') as f:
    f.write("# FILE_CHECKS — per-file feature check (generated; do not hand-edit)\n\n")
    f.write("A file is DONE only when every check under it is proven. Universal clauses:\n")
    for u in UNIVERSAL: f.write(f"- U: {u}\n")
    f.write("\n")
    for r in rows:
        if not r['attempt']: continue
        f.write(f"## {r['attempt']} `{r['path']}` — {r['status']}\n")
        if r['new']: f.write(f"- CREATE: {NEW[r['path']]['purpose']}\n")
        for i in r['items'].split(';'):
            if i: f.write(f"- {i}: {items[i][1]}\n")
        f.write("\n")
prog=f'{out}/PROGRESS.csv'
if not os.path.exists(prog):
    with open(prog,'w',newline='') as f:
        w=csv.writer(f); w.writerow(['attempt','path','done_commit','ci_run','evidence_test'])
        for r in rows:
            if r['attempt']: w.writerow([r['attempt'],r['path'],'','',''])

# ---- self-contained batch briefs (the ONLY thing an implementer reads) -------------------
import shutil, glob
bd=f'{out}/batches'
shutil.rmtree(bd, ignore_errors=True); os.makedirs(bd)
byb=collections.defaultdict(list)
for r in rows:
    if r['batch']: byb[r['batch']].append(r)
for b,rs in sorted(byb.items()):
    with open(f'{bd}/{b}.md','w') as f:
        f.write(f"# Batch {b} - {len(rs)} files (do in this order; finish a file fully, validate, commit, push, then the next)\n\n")
        f.write("Rules: touch only these files + their paired tests + `python builder/make.py` outputs + migration head lists. PARTIAL = read the file, complete every check below in one pass. NEW = create it. Do not read any .md document. Each file needs tests that fail on old main and pass now; explicit missing/stale/failed states; no stubs; live gates closed. Last step: open ONE PR with 10 commits; PR description max 10 lines (file -> test, CI head). Mark nothing done yourself.\n\n")
        for i,r in enumerate(rs,1):
            f.write(f"## {i}. {r['attempt']} `{r['path']}` [{r['status']}]\n")
            if r['new']: f.write(f"- CREATE: {NEW[r['path']]['purpose']}\n")
            for it in r['items'].split(';'):
                if it: f.write(f"- {it}: {items[it][1]}\n")
            f.write("\n")
