# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""One harness job: a golden state of one game played by one core on one platform and configuration, in the Esporga
runner. The game starts fresh, the state is loaded at frame 30, pictures are taken at 40 and 70 and compared with the
platform's reference, then 600 more frames are timed. On platforms without pictures (no-op DRM shims) nothing is drawn:
the driver's trace and warnings instead. usage: h_job.py <job id> <slot> | h_job.py --group <id,...> <slot>"""
import json, os, random, re, shutil, sys, tempfile, time, zlib
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'goldens'))
import h_db
from host import Host

GOLD, RUNS = h_db.GOLD, h_db.RUNS
CONFIGS = {'x1': ('1', '0', 'x1a'), 'x2': ('2', '0', 'x2'), 'msaa4': ('1', '2', 'msaa4')}
LOAD_AT, PERF_END = 30, 670
core_dir = h_db.core_dir


def platform_of(name):
    return next(p for p in h_db.platforms() if p['name'] == name)


def scratch(slot):
    """Everything a run writes while it is timed stays in memory when it can: a slow disk must not show in the frame
    times. REGRESS_SCRATCH, else /dev/shm, else the temporary directory."""
    base = os.environ.get('REGRESS_SCRATCH') or ('/dev/shm' if os.path.isdir('/dev/shm') else tempfile.gettempdir())
    d = os.path.join(base, f'h_{slot}')
    os.makedirs(d, exist_ok=True)
    return d


def ref_pic(pl, config, game, frame, n):
    if pl.get('reference') == 'goldens':
        return f'{GOLD}/{game}/pics/{frame}_{CONFIGS[config][2]}_{n}.png'
    return f"{RUNS}/golden/{pl['name']}/{config}/pics/{game}_{frame}_{n}.png"


def perf(path):
    t = {}
    if os.path.exists(path):
        for line in open(path):
            p = line.split()
            if len(p) == 2:
                t[int(p[0])] = int(p[1]) / 1000
    window = [t[f] for f in range(LOAD_AT + 41, PERF_END + 1) if f in t]
    load = [t[f] for f in range(LOAD_AT + 1, LOAD_AT + 41) if f in t]
    if not window:
        return {}
    w = np.array(window)
    c = np.array(load + window)
    return {'ms_mean': float(w.mean()), 'ms_p50': float(np.percentile(w, 50)), 'ms_p95': float(np.percentile(w, 95)),
            'ms_p99': float(np.percentile(w, 99)), 'ms_load_max': float(max(load)) if load else None, 'frames': len(window),
            'cold_p50': float(np.percentile(c, 50)), 'cold_p95': float(np.percentile(c, 95)),
            'cold_p99': float(np.percentile(c, 99)), 'cold_max': float(c.max())}


def trace_summary(path, frames):
    rp = gmem = 0
    if os.path.exists(path):
        for line in open(path, errors='ignore'):
            if ': end_render_pass' in line:
                rp += 1
                if 'tiledRender=true' in line or 'tiledRender=1' in line:
                    gmem += 1
    return {'rp_per_frame': rp / frames if frames else None, 'gmem_share': gmem / rp if rp else None}


def measure(db, build, platform, config, game, frame, slot, work, cache=None):
    """Plays one state with one build's core; the pictures and the comparison stay in work."""
    pl = platform_of(platform)
    man = json.load(open(f'{GOLD}/{game}/manifest.json'))
    os.makedirs(f'{work}/pics', exist_ok=True)
    os.makedirs(f'{work}/logs', exist_ok=True)
    scr = scratch(slot)
    perf_log, trace, log = f'{scr}/perf.log', f'{scr}/trace.txt', f'{scr}/run.log'
    for f in (perf_log, trace, log):
        if os.path.exists(f):
            os.remove(f)
    res, msaa, _ = CONFIGS[config]
    env = {k: os.path.expandvars(v).replace('{trace}', trace) for k, v in pl.get('env', {}).items()}
    env.update(AZAHAR_RELOAD=f'{LOAD_AT}:{GOLD}/{game}/states/{frame}.state', AZAHAR_PRESENT_WAIT='1', AZAHAR_MSAA=msaa,
               AZAHAR_PERF_LOG=perf_log)
    holds = [LOAD_AT + 10, LOAD_AT + 40] + ([PERF_END] if pl.get('timed', True) else [])
    shots = {n: f'{scr}/shot_{n}.png' for n in holds}
    for p in shots.values():
        if os.path.exists(p):
            os.remove(p)
    rom = os.path.join(h_db.ROMS, man['rom'])
    r = {'status': 'ok', 'detail': '', 'diff10': None, 'diff40': None}
    t0 = time.time()
    host = Host(h_db.RUNNER, os.path.join(core_dir(build), 'azahar_libretro.so'), scratch=scr)
    if not os.path.exists(rom):
        r.update(status='no rom', detail=f"{man['rom']} is not in the ROM folder")
    else:
        result = host.run(rom, max(holds), env=env, shots=shots, saves_from=f'{GOLD}/{game}/states/saves',
                          options={'citra_resolution_factor': res}, log=log, cache=cache, timeout=pl.get('limit', 180))
    seconds = time.time() - t0
    text = open(log, errors='ignore').read() if os.path.exists(log) else ''
    if text:
        shutil.copy(log, f'{work}/logs/{game}_{frame}.log')
    if os.path.exists(perf_log):
        shutil.copy(perf_log, f'{work}/logs/{game}_{frame}.perf')
    got = {n: p for n, p in shots.items() if os.path.exists(p)}
    rc = host.returncode
    if r['status'] != 'ok':
        pass
    elif '[reload] frame 30 failed' in text:
        r.update(status='load failed', detail='the state did not load')
    elif result == 'died' and rc not in (0, 6):
        r.update(status='core died', detail=(re.search(r'Unhandled (\w+)', text) or [None, f'exit {rc}'])[1])
    elif re.search(r'Exception Type|\[crash\]', text):
        r.update(status='cpu fault', detail='the emulated CPU faulted')
    elif len(got) < len(holds):
        r.update(status='hang', detail=f'{len(got)} of {len(holds)} pictures' + (', timed out' if result == 'timeout' else ''))
    if pl.get('pictures') and r['status'] == 'ok':
        for n, hold in ((10, LOAD_AT + 10), (40, LOAD_AT + 40)):
            mine = f'{work}/pics/{game}_{frame}_{n}.png'
            shutil.copy(got[hold], mine)
            ref = ref_pic(pl, config, game, frame, n)
            if build == 'golden' or not os.path.exists(ref):
                continue
            a = np.asarray(Image.open(ref).convert('RGB')).astype(np.int16)
            b = np.asarray(Image.open(mine).convert('RGB')).astype(np.int16)
            if a.shape != b.shape:
                r[f'diff{n}'] = -1
                continue
            m = (a != b).any(axis=2)
            mask = f'{GOLD}/{game}/pics/{frame}_mask_{n}.png'
            if pl.get('reference') == 'goldens' and os.path.exists(mask):
                m &= ~(np.asarray(Image.open(mask).convert('L')) > 0)
            r[f'diff{n}'] = int(m.sum())
            if m.any():
                d = np.zeros_like(a, dtype=np.uint8)
                d[m] = (255, 0, 255)
                Image.fromarray(np.where(m[..., None], d, (b // 3).astype(np.uint8))).save(f'{work}/pics/{game}_{frame}_{n}_diff.png')
        if r['diff10'] or r['diff40']:
            r.update(status='differs', detail=f"{r['diff10']} and {r['diff40']} pixels differ")
    for p in got.values():
        os.remove(p)
    p = perf(perf_log)
    traced = any('{trace}' in v for v in pl.get('env', {}).values())
    tr = trace_summary(trace, p.get('frames') or 0) if traced else {}
    warnings = len(re.findall(pl['warnings'], text, re.M)) if pl.get('warnings') else None
    return r, p, tr, warnings, seconds


def cpus():
    c = sorted(os.sched_getaffinity(0))
    runs, i = [], 0
    while i < len(c):
        j = i
        while j + 1 < len(c) and c[j + 1] == c[j] + 1:
            j += 1
        runs.append(f'{c[i]}-{c[j]}' if j > i else str(c[i]))
        i = j + 1
    return ','.join(runs)


def record_run(db, grp, seq, kind, build, key, r, p, t0, t1):
    cold = kind in ('cold', 'anchor_cold', 'warmup')
    q = (lambda k: p.get('cold_' + k)) if cold else (lambda k: p.get('ms_' + k))
    db.execute('INSERT OR REPLACE INTO runs (grp, seq, kind, build, platform, config, game, frame, status, ms_mean, ms_p50, '
               'ms_p95, ms_p99, ms_max, frames, t0, t1, host_load, cpus) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
               (grp, seq, kind, build, *key, r['status'], p.get('ms_mean'), q('p50'), q('p95'), q('p99'),
                p.get('cold_max'), p.get('frames'), t0, t1, os.getloadavg()[0], cpus()))
    db.commit()


def run_job(db, j, slot, grp=None, seq=None, first=True, cache=None):
    """The first run records the result and keeps the pictures; later runs only time."""
    build, platform, config, game, frame = j['build'], j['platform'], j['config'], j['game'], j['frame']
    work = f'{RUNS}/{build}/{platform}/{config}' if first else f'{RUNS}/_reps/{platform}/{config}'
    t0 = time.time()
    r, p, tr, warnings, seconds = measure(db, build, platform, config, game, frame, slot, work, cache)
    if grp:
        kind = 'cold' if cache and cache[0] == 'cold' else 'build'
        record_run(db, grp, seq, kind, build, (platform, config, game, frame), r, p, t0, time.time())
    if first:
        db.execute('INSERT OR REPLACE INTO results (build, platform, config, test, game, frame, status, detail, diff10, '
                   'diff40, ms_mean, ms_p50, ms_p95, ms_p99, ms_load_max, frames, rp_per_frame, gmem_share, warnings, '
                   'host_load, seconds, at, cpus) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (build, platform, config, j['test'], game, frame, r['status'], r['detail'], r['diff10'], r['diff40'],
                    p.get('ms_mean'), p.get('ms_p50'), p.get('ms_p95'), p.get('ms_p99'), p.get('ms_load_max'),
                    p.get('frames'), tr.get('rp_per_frame'), tr.get('gmem_share'), warnings, os.getloadavg()[0], seconds,
                    time.time(), cpus()))
        db.execute("UPDATE jobs SET status='done', done_at=? WHERE id=?", (time.time(), j['id']))
        db.commit()
    print(f"{'' if first else 'repeat '}{build} {platform} {config} {game} {frame}: {r['status']} {r['detail']} "
          f"{'%.2f ms' % p['ms_p50'] if p else 'no timing'} {seconds:.0f} s", flush=True)
    return r['status'] in ('ok', 'differs') and bool(p), p


def run_anchor(db, grp, seq, platform, config, game, frame, slot, kind='anchor', cache=None):
    t0 = time.time()
    r, p, _, _, seconds = measure(db, h_db.ANCHOR, platform, config, game, frame, slot, f'{RUNS}/_anchor/{platform}/{config}',
                                  cache)
    record_run(db, grp, seq, kind, h_db.ANCHOR, (platform, config, game, frame), r, p, t0, time.time())
    ok = r['status'] in ('ok', 'differs') and bool(p)
    print(f"{kind} {h_db.ANCHOR} {platform} {config} {game} {frame}: {r['status']} "
          f"{'%.2f ms' % p['ms_p50'] if ok else 'no timing'} {seconds:.0f} s", flush=True)
    return ok, p


def warm(paths):
    """Reads the files a run will read (ROM, cores, state, saves) into the page cache, so that no run of the group
    waits on the disk for them and the first run is not colder than the rest."""
    total, t0 = 0, time.time()
    for root in paths:
        files = [root] if os.path.isfile(root) else [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs]
        for f in files:
            try:
                with open(f, 'rb', buffering=0) as fh:
                    while chunk := fh.read(8 << 20):
                        total += len(chunk)
            except OSError:
                pass
    print(f'warmed {total >> 20} MB in {time.time() - t0:.0f} s', flush=True)


def median_ci(values, rng, n=10000):
    """Median and its 95% percentile-bootstrap confidence interval."""
    v = np.asarray(values, dtype=float)
    med = float(np.median(v))
    if len(v) < 3:
        return med, None, None
    boots = np.median(rng.choice(v, size=(n, len(v)), replace=True), axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return med, float(lo), float(hi)


def ratio_ci(b, a, rng, n=10000):
    """Ratio of the medians of b and a, and its 95% bootstrap interval (both resampled)."""
    b, a = np.asarray(b, dtype=float), np.asarray(a, dtype=float)
    point = float(np.median(b) / np.median(a))
    if len(b) < 3 or len(a) < 3:
        return point, None, None
    boots = np.median(rng.choice(b, (n, len(b))), axis=1) / np.median(rng.choice(a, (n, len(a))), axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return point, float(lo), float(hi)


def summarize(db, grp, jobs, key, failed):
    """Per build: the median over its runs of the frame time median and 95th percentile, and both relative to the
    median of the anchor runs of the group, with 95% bootstrap intervals."""
    rows = db.execute('SELECT kind, build, status, ms_p50, ms_p95 FROM runs WHERE grp=? ORDER BY seq', (grp,)).fetchall()
    good = [r for r in rows if r['status'] in ('ok', 'differs') and r['ms_p50'] and r['ms_p95']]
    a50 = [r['ms_p50'] for r in good if r['kind'] == 'anchor']
    a95 = [r['ms_p95'] for r in good if r['kind'] == 'anchor']
    rng = np.random.default_rng(zlib.crc32(grp.encode()))
    if not a50:
        print(f'group {grp}: no anchor run timed', flush=True)
        return
    am, alo, ahi = median_ci(a50, rng)
    a95m = float(np.median(a95))
    aspread = (ahi - alo) / am if alo is not None else None
    for j in jobs:
        b50 = [r['ms_p50'] for r in good if r['kind'] == 'build' and r['build'] == j['build']]
        b95 = [r['ms_p95'] for r in good if r['kind'] == 'build' and r['build'] == j['build']]
        if not b50:
            continue
        m50, lo50, hi50 = median_ci(b50, rng)
        m95 = float(np.median(b95))
        r50, rlo50, rhi50 = ratio_ci(b50, a50, rng)
        r95, rlo95, rhi95 = ratio_ci(b95, a95, rng)
        note = f'{failed[j["id"]]} of {h_db.REPS - 1} repeats did not time' if failed[j['id']] else None
        db.execute('UPDATE results SET ms_p50=?, ms_p95=?, grp=?, anchor_p50=?, anchor_spread=?, repeat_spread=?, reps=?, '
                   'rel_p50=?, rel_p50_lo=?, rel_p50_hi=?, rel_p95=?, rel_p95_lo=?, rel_p95_hi=?, '
                   "detail=CASE WHEN ? IS NULL THEN detail WHEN detail='' THEN ? ELSE detail || '; ' || ? END "
                   'WHERE build=? AND platform=? AND config=? AND test=? AND game=? AND frame=?',
                   (m50, m95, grp, am, aspread, (hi50 - lo50) / m50 if lo50 is not None else None, len(b50), r50, rlo50,
                    rhi50, r95, rlo95, rhi95, note, note, note, j['build'], *key[:2], j['test'], *key[2:]))
        db.execute("UPDATE runs SET anchor_p50=?, anchor_p95=? WHERE grp=? AND kind='build' AND build=?",
                   (am, a95m, grp, j['build']))
        cold = db.execute("SELECT ms_p50, ms_p95, ms_p99, ms_max FROM runs WHERE grp=? AND kind='cold' AND build=? "
                          "AND status IN ('ok','differs')", (grp, j['build'])).fetchone()
        acold = db.execute("SELECT ms_p99 FROM runs WHERE grp=? AND kind='anchor_cold' AND status IN ('ok','differs')",
                           (grp,)).fetchone()
        if cold:
            db.execute('UPDATE results SET cold_p50=?, cold_p95=?, cold_p99=?, cold_max=?, cold_rel_p99=? WHERE build=? AND '
                       'platform=? AND config=? AND test=? AND game=? AND frame=?',
                       (*cold, cold[2] / acold[0] if acold and acold[0] else None, j['build'], *key[:2], j['test'], *key[2:]))
        ci = lambda lo, hi: f'[{lo:.3f}, {hi:.3f}]' if lo is not None else '[-]'
        print(f"  {j['build']}: {len(b50)} warm runs, median {m50:.2f} ms p95 {m95:.2f} ms; against the anchor "
              f"p50 x{r50:.3f} {ci(rlo50, rhi50)}, p95 x{r95:.3f} {ci(rlo95, rhi95)}"
              f"{'; cold p99 %.2f ms max %.2f ms' % (cold[2], cold[3]) if cold else ''}", flush=True)
    db.commit()
    print(f"group {grp}: {len(jobs)} builds, x{h_db.REPS}, anchor {len(a50)} runs median {am:.2f} ms "
          f"{('[%.2f, %.2f]' % (alo, ahi)) if alo is not None else ''} p95 {a95m:.2f} ms", flush=True)


def main():
    db = h_db.connect()
    if sys.argv[1] != '--group':
        run_job(db, dict(db.execute('SELECT * FROM jobs WHERE id=?', (int(sys.argv[1]),)).fetchone()), sys.argv[2])
        return
    # every build of one state on the same CPUs. A cold round first: the anchor, then the builds (the golden core
    # first, as the reference of the pictures), each with empty shader caches, the driver's and Azahar's; each run
    # records its pictures and leaves its caches. Then REPS warm rounds, each run starting from its own build's caches:
    # an anchor run, the builds in a new random order; an anchor run after the last. Builds that did not time in the
    # cold round are not repeated.
    ids, slot = [int(x) for x in sys.argv[2].split(',')], sys.argv[3]
    jobs = [dict(db.execute('SELECT * FROM jobs WHERE id=?', (i,)).fetchone()) for i in ids]
    random.shuffle(jobs)
    jobs.sort(key=lambda j: j['build'] != 'golden')
    j0 = jobs[0]
    key = (j0['platform'], j0['config'], j0['game'], j0['frame'])
    timed = platform_of(j0['platform']).get('timed', True) and any(j['build'] != 'golden' for j in jobs)
    grp = f"{time.strftime('%Y%m%d-%H%M%S')}-s{slot}-{ids[0]}"
    seq = iter(range(10 ** 6))
    failed = {j['id']: 0 for j in jobs}
    if not timed:
        for j in jobs:
            run_job(db, j, slot)
        return
    if len(sys.argv) > 4 and sys.argv[4] == '--summarize':
        summarize(db, sys.argv[5], jobs, key, failed)
        return
    rom = os.path.join(h_db.ROMS, json.load(open(f'{GOLD}/{key[2]}/manifest.json'))['rom'])
    warm([rom, f'{GOLD}/{key[2]}/states/{key[3]}.state', f'{GOLD}/{key[2]}/states/saves', h_db.RUNNER] +
         [f'{core_dir(b)}/azahar_libretro.so' for b in {j['build'] for j in jobs} | {h_db.ANCHOR}])
    tpl = f'{scratch(slot)}/caches'
    shutil.rmtree(tpl, ignore_errors=True)
    marker = f'{scratch(slot)}/.warm'
    if not os.path.exists(marker):
        # once per boot and slot, a run that is not counted: libraries and drivers are in memory before timing
        run_anchor(db, grp, next(seq), *key, slot, kind='warmup', cache=('cold', f'{tpl}/_warmup'))
        open(marker, 'w').close()
    run_anchor(db, grp, next(seq), *key, slot, kind='anchor_cold', cache=('cold', f'{tpl}/{h_db.ANCHOR}'))
    repeat = []
    for j in jobs:
        ok, _ = run_job(db, j, slot, grp, next(seq), True, ('cold', f"{tpl}/{j['build']}"))
        if ok and os.path.isdir(f"{tpl}/{j['build']}"):
            repeat.append(j)
    for _ in range(h_db.REPS if repeat else 0):
        run_anchor(db, grp, next(seq), *key, slot, cache=('warm', f'{tpl}/{h_db.ANCHOR}'))
        order = repeat[:]
        random.shuffle(order)
        for j in order:
            ok, _ = run_job(db, j, slot, grp, next(seq), False, ('warm', f"{tpl}/{j['build']}"))
            if not ok:
                failed[j['id']] += 1
    if repeat:
        run_anchor(db, grp, next(seq), *key, slot, cache=('warm', f'{tpl}/{h_db.ANCHOR}'))
    shutil.rmtree(tpl, ignore_errors=True)
    summarize(db, grp, jobs, key, failed)


if __name__ == '__main__':
    main()
