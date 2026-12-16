# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Stops the harness workers and everything they started (their groups and runs), by PID."""
import os, signal, subprocess
ps = subprocess.run(['ps', '-eo', 'pid=,ppid=,args='], capture_output=True, text=True).stdout.splitlines()
kids, args = {}, {}
for line in ps:
    f = line.split(None, 2) + ['']
    pid, ppid = int(f[0]), int(f[1])
    args[pid] = f[2]
    kids.setdefault(ppid, []).append(pid)
roots = [p for p, a in args.items() if 'h_worker.py' in a]
tree, stack = [], list(roots)
while stack:
    p = stack.pop()
    if p not in tree:
        tree.append(p)
        stack += kids.get(p, [])
for p in tree:
    try:
        os.kill(p, signal.SIGKILL)
    except ProcessLookupError:
        pass
print('stopped', len(tree))
