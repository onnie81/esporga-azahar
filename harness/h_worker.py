# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""A harness worker on one slot: takes the next queued job (highest priority first) with the queued jobs of every other
build on the same state, platform and configuration, and runs them as one group (h_job.py --group), until the file
<REGRESS_DIR>/_stop exists and nothing is queued. WORKER_CPUS (e.g. 40-52) keeps the worker and its runs on those CPUs;
give each slot its own. WORKER_PLATFORMS (comma separated) limits it to those platforms. The groups' output goes to
<REGRESS_DIR>/_worker.log. usage: h_worker.py <slot>"""
import os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h_db


def expand(spec):
    out = set()
    for part in spec.split(','):
        a, _, b = part.partition('-')
        out.update(range(int(a), int(b or a) + 1))
    return out


slot = sys.argv[1]
spec = os.environ.get('WORKER_CPUS', '')
if spec:
    os.sched_setaffinity(0, expand(spec))
os.environ.setdefault('LP_NUM_THREADS', '8')
only = [p for p in os.environ.get('WORKER_PLATFORMS', '').split(',') if p]
db = h_db.connect()
while True:
    db.execute('BEGIN IMMEDIATE')
    q = "SELECT * FROM jobs WHERE status='queued'" + (f" AND platform IN ({','.join('?' * len(only))})" if only else '')
    row = db.execute(q + ' ORDER BY priority DESC, id LIMIT 1', only).fetchone()
    ids = []
    if row:
        ids = [r['id'] for r in db.execute("SELECT id FROM jobs WHERE status='queued' AND platform=? AND config=? AND test=? "
                                           "AND game=? AND frame=? ORDER BY id",
                                           (row['platform'], row['config'], row['test'], row['game'], row['frame']))]
        db.executemany("UPDATE jobs SET status='running', slot=?, claimed_at=? WHERE id=?",
                       [(slot, time.time(), i) for i in ids])
    db.commit()
    if not row:
        if os.path.exists(os.path.join(h_db.DIR, '_stop')):
            break
        time.sleep(30)
        continue
    r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'h_job.py'),
                        '--group', ','.join(map(str, ids)), slot], capture_output=True, text=True)
    lines = r.stdout.strip().splitlines()
    if r.returncode != 0:
        db.execute(f"UPDATE jobs SET status='error', done_at=? WHERE status='running' AND id IN ({','.join('?' * len(ids))})",
                   (time.time(), *ids))
        db.commit()
        lines.append(f"group {ids[0]} error: {(r.stderr.strip().splitlines() or [''])[-1]}")
    with open(os.path.join(h_db.DIR, '_worker.log'), 'a') as f:
        for line in lines:
            f.write(f"{time.strftime('%H:%M:%S')} slot {slot} {line}\n")
