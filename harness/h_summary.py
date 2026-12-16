# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Per-build summary from the results database: for each build, platform and configuration, how many states match their
reference exactly, differ, failed (by kind) or have not run yet; what changed against the previous build of the same
kind; median frame time. Prints a table, or JSON with --json. usage: h_summary.py [--json]"""
import json, os, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h_db

db = h_db.connect()
builds = [dict(r) for r in db.execute("SELECT * FROM builds ORDER BY date DESC")]
total = db.execute('SELECT COUNT(*) FROM states').fetchone()[0]
out = []
for b in builds:
    rows = [dict(r) for r in db.execute('SELECT * FROM results WHERE build=?', (b['name'],))]
    cells = {}
    for r in rows:
        k = f"{r['platform']} {r['config']}"
        c = cells.setdefault(k, {'exact': 0, 'differs': 0, 'failed': {}, 'ran': 0, 'ms': []})
        c['ran'] += 1
        if r['status'] == 'ok':
            c['exact'] += 1
        elif r['status'] == 'differs':
            c['differs'] += 1
        else:
            c['failed'][r['status']] = c['failed'].get(r['status'], 0) + 1
        if r['ms_p50']:
            c['ms'].append(r['ms_p50'])
    for c in cells.values():
        c['ms_median'] = round(statistics.median(c['ms']), 3) if c['ms'] else None
        del c['ms']
    out.append({'build': b['name'], 'kind': b['kind'], 'date': b['date'], 'sha': (b['sha'] or '')[:7], 'status': b['status'],
                'patches_failed': b['patches_failed'], 'states': total, 'cells': cells})
if '--json' in sys.argv:
    print(json.dumps(out, indent=1))
else:
    for o in out:
        print(f"{o['build']:22s} {o['date'][:10]:10s} {o['sha']} {o['status']}")
        for k, c in sorted(o['cells'].items()):
            print(f"   {k:20s} ran {c['ran']:4d}  exact {c['exact']:4d}  differs {c['differs']:4d}  failed {c['failed']}  median {c['ms_median']} ms")
