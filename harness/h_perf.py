# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Timing of build B against build A from the repeated, anchored runs. Each run's frame time (median or 95th percentile
of its 600 frames) is divided by the anchor's time at that moment. Per state: the ratio of B's median to A's, with a 95%
bootstrap confidence interval; a change is counted when the interval leaves out 1. Per platform and configuration: the
geometric mean of the ratios, with a 95% interval from resampling the states and the runs of each.
With --cold: the cold run of each build (empty shader caches): its 99th percentile frame time from the state load on,
against the cold anchor run of its group; one run each, so no interval: ratios beyond x1.25 either way are listed.
usage: h_perf.py <build A> <build B> [platform] [--p95] [--cold] [--all]"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h_db

N = 4000
args = [a for a in sys.argv[1:] if not a.startswith('--')]
A, B = args[0], args[1]
only = args[2] if len(args) > 2 else None
m = 'p95' if '--p95' in sys.argv else 'p50'
db = h_db.connect()
rng = np.random.default_rng(1)
if '--cold' in sys.argv:
    cold = {}
    for p, c, g, f, b, rel, ms in db.execute(
            "SELECT platform, config, game, frame, build, cold_rel_p99, cold_p99 FROM results WHERE build IN (?,?) "
            "AND cold_rel_p99 > 0", (A, B)):
        if not only or p == only:
            cold.setdefault((p, c), {}).setdefault((g, f), {})[b] = (rel, ms)
    print(f'{B} against {A}: cold run, 99th percentile frame time from the state load on, relative to the cold anchor')
    for (p, c), states in sorted(cold.items()):
        rows = sorted([(v[B][0] / v[A][0], v[A][1], v[B][1], g, f) for (g, f), v in states.items() if A in v and B in v])
        if not rows:
            continue
        gm = float(np.exp(np.mean([np.log(r[0]) for r in rows])))
        worse, better = [r for r in rows if r[0] > 1.25][::-1], [r for r in rows if r[0] < 0.8]
        print(f'\n{p} {c}: {len(rows)} states, geometric mean x{gm:.3f}, {len(worse)} beyond x1.25, {len(better)} below x0.8')
        for title, sel in (('worse', worse), ('better', better)):
            for r in (sel if '--all' in sys.argv else sel[:8]):
                print(f'  {title} x{r[0]:.2f}  {r[1]:.1f} -> {r[2]:.1f} ms  {r[3]} {r[4]}')
    sys.exit(0)
samples = {}
for p, c, g, f, b, rel in db.execute(
        f"SELECT platform, config, game, frame, build, ms_{m} / anchor_{m} FROM runs WHERE kind='build' AND build IN (?,?) "
        f"AND anchor_{m} > 0 AND ms_{m} > 0 AND status IN ('ok','differs')", (A, B)):
    if not only or p == only:
        samples.setdefault((p, c), {}).setdefault((g, f), {}).setdefault(b, []).append(rel)

print(f'{B} against {A}, frame time {m} relative to the anchor {h_db.ANCHOR}; ratio > 1 is slower')
for (p, c), states in sorted(samples.items()):
    rows = []
    for (g, f), by in states.items():
        a, b = np.asarray(by.get(A, [])), np.asarray(by.get(B, []))
        if len(a) < 3 or len(b) < 3:
            continue
        boot = (np.median(rng.choice(b, (N, len(b))), axis=1) / np.median(rng.choice(a, (N, len(a))), axis=1))
        lo, hi = np.percentile(boot, [2.5, 97.5])
        rows.append((float(np.median(b) / np.median(a)), float(lo), float(hi), g, f, len(a), len(b), boot))
    if not rows:
        continue
    logs = np.log(np.stack([r[7] for r in rows]))
    pick = rng.integers(0, len(rows), (N, len(rows)))
    col = rng.integers(0, N, (N, len(rows)))
    gm = np.exp(logs[pick, col].mean(axis=1))
    point = float(np.exp(np.mean([np.log(r[0]) for r in rows])))
    glo, ghi = np.percentile(gm, [2.5, 97.5])
    slower = sorted([r for r in rows if r[1] > 1], key=lambda r: -r[0])
    faster = sorted([r for r in rows if r[2] < 1], key=lambda r: r[0])
    print(f'\n{p} {c}: {len(rows)} states, geometric mean x{point:.3f} [{glo:.3f}, {ghi:.3f}], '
          f'{len(slower)} slower, {len(faster)} faster, {len(rows) - len(slower) - len(faster)} no change')
    for title, sel in (('slower', slower), ('faster', faster)):
        for r in (sel if '--all' in sys.argv else sel[:8]):
            print(f'  {title} x{r[0]:.3f} [{r[1]:.3f}, {r[2]:.3f}]  {r[3]} {r[4]}  ({r[5]} and {r[6]} runs)')
