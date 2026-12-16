# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Stops the harness workers of this REGRESS_DIR and everything they started (their groups and runs), by PID.
Workers of other directories are left alone. usage: stop_workers.py [--dry]   --dry lists them and stops nothing"""
import os, signal, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h_db


def regress_dir(pid):
    try:
        env = dict(x.split('=', 1) for x in open(f'/proc/{pid}/environ').read().split('\0') if '=' in x)
        cwd = os.readlink(f'/proc/{pid}/cwd')
    except OSError:
        return None
    return os.path.abspath(os.path.join(cwd, env.get('REGRESS_DIR', 'regress')))


ps = subprocess.run(['ps', '-eo', 'pid=,ppid=,args='], capture_output=True, text=True).stdout.splitlines()
kids, args = {}, {}
for line in ps:
    f = line.split(None, 2) + ['']
    pid, ppid = int(f[0]), int(f[1])
    args[pid] = f[2]
    kids.setdefault(ppid, []).append(pid)
roots = [p for p, a in args.items() if 'h_worker.py' in a and regress_dir(p) == h_db.DIR]
tree, stack = [], list(roots)
while stack:
    p = stack.pop()
    if p not in tree:
        tree.append(p)
        stack += kids.get(p, [])
for p in tree:
    if '--dry' in sys.argv:
        print(p, args.get(p, '')[:120])
        continue
    try:
        os.kill(p, signal.SIGKILL)
    except ProcessLookupError:
        pass
print('would stop' if '--dry' in sys.argv else 'stopped', len(tree))
