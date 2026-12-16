# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Writes the regression website as static files from the harness database: releases, each build against an earlier
one, games, compare. The columns are CELLS and PLATS below. usage: h_site.py [out dir (REGRESS_SITE)]"""
import datetime, glob, json, os, re, shutil, statistics, subprocess, sys
import numpy as np
from PIL import Image
import jinja2
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'harness'))
import h_db

GOLD, RUNS = h_db.GOLD, h_db.RUNS
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else h_db.SITE)
CACHE = os.path.join(h_db.DIR, 'site_cache')
CELLS = [('nvidia', 'x1', 'NVIDIA 1×'), ('nvidia', 'x2', 'NVIDIA 2×'), ('nvidia', 'msaa4', 'NVIDIA 4× MSAA'),
         ('lavapipe', 'x1', 'lavapipe 1×'), ('turnip-a740', 'x1', 'Adreno 740'), ('panvk-g610', 'x1', 'Mali-G610')]
RENDER = {p['name'] for p in h_db.platforms() if p.get('pictures', 1)}
REF_GOLD = {p['name'] for p in h_db.platforms() if p.get('reference') == 'goldens'}
TAG = {'x1': 'x1a', 'x2': 'x2', 'msaa4': 'msaa4'}
PLATS = [('nvidia', 'NVIDIA', 'RTX A5000'), ('lavapipe', 'lavapipe', 'llvmpipe'),
         ('turnip-a740', 'Adreno 740', 'Turnip, nothing drawn'), ('panvk-g610', 'Mali-G610', 'PanVK, nothing drawn')]
PATCHES = 15
FAIL = {'core died': 'crash', 'cpu fault': 'cpu fault', 'load failed': 'load failed', 'hang': 'hang'}
GOOD, BAD, GREY = 'good', 'bad', 'grey'
os.makedirs(CACHE, exist_ok=True)

env = jinja2.Environment(loader=jinja2.FileSystemLoader(f'{HERE}/templates'), autoescape=True)


def day(d):
    return (d or '')[:10]


def when(d):
    try:
        return datetime.datetime.fromisoformat(d).timestamp()
    except Exception:
        return 0


def pct_text(p):
    if p is None:
        return '', GREY
    if abs(p) < 1:
        return ('−' if p < 0 else '+') + f'{abs(p):.1f}%', GREY
    return ('faster ' if p < 0 else 'slower ') + f'{abs(p):.1f}%', GOOD if p < 0 else BAD


def good(code):
    return code in ('exact', 'ran')


def text(code, px):
    if code == 'differs':
        return f'{px:,} px' if px and px > 0 else 'size differs'
    return code


# ---------------------------------------------------------------- data
db = h_db.connect()
allb = [dict(r) for r in db.execute('SELECT * FROM builds')]
states = []
for s in db.execute('SELECT * FROM states ORDER BY game, frame'):
    if os.path.exists(f"{GOLD}/{s['game']}/manifest.json"):
        states.append(dict(s))
SI = {(s['game'], s['frame']): i for i, s in enumerate(states)}
games = {}
for s in states:
    games.setdefault(s['game'], {'slug': s['game'], 'title': s['title'], 'frames': []})['frames'].append(s['frame'])
all_games = sorted(games.values(), key=lambda g: g['title'].lower())
CI = {(p, c): i for i, (p, c, _) in enumerate(CELLS)}

# a timing is shown only when it was measured in repeated rounds between anchor runs: the median over the rounds of
# its time relative to the anchor, scaled to the anchor's usual time on that state
AREF = {}
for p_, c_, g_, f_, ms in db.execute("SELECT platform, config, game, frame, ms_p50 FROM runs WHERE kind='anchor' AND "
                                     "ms_p50 IS NOT NULL AND status IN ('ok','differs')"):
    AREF.setdefault((p_, c_, g_, f_), []).append(ms)
AREF = {k: sorted(v)[len(v) // 2] for k, v in AREF.items()}


def timing(r):
    ref = AREF.get((r['platform'], r['config'], r['game'], r['frame']))
    return r['rel_p50'] * ref if r['rel_p50'] and r['reps'] and r['reps'] >= 3 and ref else None


R = {}
for r in db.execute('SELECT * FROM results'):
    i, k = SI.get((r['game'], r['frame'])), CI.get((r['platform'], r['config']))
    if i is None or k is None:
        continue
    st = r['status']
    code = ('exact' if r['platform'] in RENDER else 'ran') if st == 'ok' else 'differs' if st == 'differs' else FAIL.get(st, st)
    d10, d40 = r['diff10'], r['diff40']
    px = max([d for d in (d10, d40) if d is not None] or [0])
    if code == 'differs' and -1 in (d10, d40):
        px = -1
    R[(r['build'], k, i)] = {'code': code, 'px': px, 'ms': timing(r), 'd10': d10, 'd40': d40, 'rp': r['rp_per_frame'],
                             'warn': r['warnings']}
for i, s in enumerate(states):
    for k, (p, c, _) in enumerate(CELLS):
        if p in REF_GOLD and os.path.exists(f"{GOLD}/{s['game']}/pics/{s['frame']}_{TAG[c]}_40.png"):
            R[('golden', k, i)] = {'code': 'exact', 'px': 0, 'ms': None, 'd10': 0, 'd40': 0, 'rp': None, 'warn': None}
PEND = {}
for b, p, c, n in db.execute("SELECT build, platform, config, COUNT(*) FROM jobs WHERE status IN ('queued','running') GROUP BY 1,2,3"):
    if (p, c) in CI:
        PEND[(b, CI[(p, c)])] = n

builds = []
for b in allb:
    if b['name'] == 'golden':
        continue
    bj = os.path.join(h_db.core_dir(b['name']), 'build.json')
    j = json.load(open(bj)) if os.path.exists(bj) else {}
    b['applied'] = len(j.get('patches_applied', []))
    b['absent'] = j.get('absent', [])
    b['ok'] = b['status'] in ('built', 'built, patches failed')
    b['sha7'] = (b['sha'] or '')[:7]
    b['day'] = day(b['date'])
    builds.append(b)
releases = sorted([b for b in builds if b['kind'] == 'release'], key=lambda b: -when(b['date']))
commits = sorted([b for b in builds if b['kind'] == 'commit'], key=lambda b: -when(b['date']))
master = commits[0] if commits else None
for b in builds:
    b['label'] = 'master' if master and b['name'] == master['name'] else b['name']
BY = {b['name']: b for b in builds}
LABEL = {b['name']: b['label'] for b in builds}
LABEL['golden'] = 'golden'
chron = sorted([b for b in builds if b['ok']], key=lambda b: when(b['date']))
chron_rel = [b for b in chron if b['kind'] == 'release']


def has(b):
    return any(k[0] == b for k in R)


def previous(b):
    if b['kind'] == 'commit':
        return next((r for r in releases if r['ok'] and has(r['name'])), None)
    older = [r for r in releases if when(r['date']) < when(b['date']) and r['ok'] and has(r['name'])]
    return older[0] if older else None


def ms_of(b, i, k=0):
    r = R.get((b, k, i))
    return r['ms'] if r and r['ms'] else None


def ms_median(b, k=0):
    v = [ms_of(b, i, k) for i in range(len(states))]
    v = [x for x in v if x]
    return statistics.median(v) if v else None


def ms_change(a, b, k=0, idx=None):
    v = []
    for i in (idx if idx is not None else range(len(states))):
        x, y = ms_of(a, i, k), ms_of(b, i, k)
        if x and y:
            v.append((y / x - 1) * 100)
    return statistics.median(v) if v else None


def changes(a, b):
    out = []
    for i in range(len(states)):
        for k in range(len(CELLS)):
            ra, rb = R.get((a, k, i)), R.get((b, k, i))
            if not ra or not rb:
                continue
            if good(ra['code']) and not good(rb['code']):
                out.append(('broke', i, k, ra, rb))
            elif not good(ra['code']) and good(rb['code']):
                out.append(('fixed', i, k, ra, rb))
    return out


def counts(b, k):
    rs = [R.get((b, k, i)) for i in range(len(states))]
    rs = [r for r in rs if r]
    return {'ran': len(rs), 'good': sum(good(r['code']) for r in rs),
            'crash': sum(r['code'] in ('crash', 'cpu fault') for r in rs), 'pending': PEND.get((b, k), 0)}


# ---------------------------------------------------------------- pictures
HEATS = os.path.join(CACHE, 'heat.json')
heat_cache = json.load(open(HEATS)) if os.path.exists(HEATS) else {}


def fresh(src, dst):
    return os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src)


def webp(src, rel, width=None):
    dst = os.path.join(OUT, rel)
    if not os.path.exists(src):
        return None
    if not fresh(src, dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            im = Image.open(src).convert('RGB')
        except (OSError, ValueError):
            print('unreadable picture:', src)
            return None
        if width and im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        im.save(dst, 'WEBP', quality=90, method=4)
    return rel


def ref_src(p, c, game, frame, n):
    if p in REF_GOLD:
        return f'{GOLD}/{game}/pics/{frame}_{TAG[c]}_{n}.png'
    return f'{RUNS}/golden/{p}/{c}/pics/{game}_{frame}_{n}.png'


def heat(b, p, c, game, frame, n):
    """Golden, the build's picture and the difference by size; counts of Δ 1–2, 3–8, >8 and the largest Δ."""
    ref, run = ref_src(p, c, game, frame, n), f'{RUNS}/{b}/{p}/{c}/pics/{game}_{frame}_{n}.png'
    rel = f'img/heat/{b}/{p}/{c}/{game}_{frame}_{n}.png'
    dst = os.path.join(OUT, rel)
    if not (os.path.exists(ref) and os.path.exists(run)):
        return None
    key = rel
    if key in heat_cache and fresh(run, dst):
        return heat_cache[key]
    a = np.asarray(Image.open(ref).convert('RGB')).astype(np.int16)
    m = np.asarray(Image.open(run).convert('RGB')).astype(np.int16)
    if a.shape != m.shape:
        return None
    d = np.abs(a - m).max(axis=2)
    mask = f'{GOLD}/{game}/pics/{frame}_mask_{n}.png'
    if p in REF_GOLD and os.path.exists(mask):
        d[np.asarray(Image.open(mask).convert('L')) > 0] = 0
    g = (np.asarray(Image.open(ref).convert('L')) // 3).astype(np.uint8)
    o = np.stack([g, g, g], -1)
    b1, b2, b3 = (d >= 1) & (d <= 2), (d >= 3) & (d <= 8), d > 8
    o[b1], o[b2], o[b3] = (0xFD, 0xE0, 0x47), (0xF9, 0x73, 0x16), (0xDB, 0x27, 0x77)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    Image.fromarray(o).save(dst, optimize=True)
    webp(run, f'img/run/{b}/{p}/{c}/{game}_{frame}_{n}.webp')
    heat_cache[key] = [int(b1.sum()), int(b2.sum()), int(b3.sum()), int(d.max())]
    return heat_cache[key]


# golden pictures of every state, the per-platform references, the build's pictures and differences where they differ
for i, s in enumerate(states):
    for k, (p, c, _) in enumerate(CELLS):
        if p in RENDER:
            for n in (10, 40):
                webp(ref_src(p, c, s['game'], s['frame'], n), f"img/ref/{p}/{c}/{s['game']}_{s['frame']}_{n}.webp")
HEAT = {}
for (b, k, i), r in R.items():
    p, c, _ = CELLS[k]
    if b == 'golden' or r['code'] != 'differs' or p not in RENDER:
        continue
    s = states[i]
    for n in (10, 40):
        if (r[f'd{n}'] or 0) > 0:
            h = heat(b, p, c, s['game'], s['frame'], n)
            if h:
                HEAT[(b, k, i, n)] = h
json.dump(heat_cache, open(HEATS + '.new', 'w'))
os.replace(HEATS + '.new', HEATS)


def pics_of(b, k, i, r):
    p, c, _ = CELLS[k]
    s = states[i]
    n = 40 if (r['d40'] or 0) >= (r['d10'] or 0) else 10
    h = HEAT.get((b, k, i, n))
    if not h:
        return n, None, None
    stem = f"{s['game']}_{s['frame']}_{n}"
    return n, h, {'ref': f'img/ref/{p}/{c}/{stem}.webp', 'run': f'img/run/{b}/{p}/{c}/{stem}.webp',
                  'heat': f'img/heat/{b}/{p}/{c}/{stem}.png'}


# ---------------------------------------------------------------- commits between builds
CM = os.path.join(CACHE, 'commits.json')
commit_cache = json.load(open(CM)) if os.path.exists(CM) else {}


def commits_between(a, b):
    if not a.get('sha') or not b.get('sha'):
        return None
    key = f"{a['sha']}...{b['sha']}"
    if key not in commit_cache:
        repo = h_db.UPSTREAM.rstrip('/').removesuffix('.git').split('github.com/')[-1]
        try:
            r = subprocess.run(['gh', 'api', f"repos/{repo}/compare/{a['sha']}...{b['sha']}", '--jq', '.ahead_by'],
                               capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            return None
        commit_cache[key] = int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None
    return commit_cache[key]


def write(rel, html):
    dst = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst + '.new', 'w') as f:
        f.write(html)
    os.replace(dst + '.new', dst)


common = {'all_games': all_games, 'cells': [{'label': l} for _, _, l in CELLS]}


def page(template, rel, **kw):
    root = '../' * rel.count('/')
    write(rel, env.get_template(template).render(root=root, **common, **kw))


# ---------------------------------------------------------------- releases
def status_cell(b, k, prev):
    p = CELLS[k][0]
    cn = counts(b['name'], k)
    if 'msaa' in b['absent'] and CELLS[k][1] == 'msaa4':
        return {'n': 'n/a', 'cls': GREY, 'd': '', 'd_cls': GREY}
    if cn['pending']:
        return {'n': 'running', 'cls': GREY, 'd': f"{cn['ran']} of {cn['ran'] + cn['pending']}", 'd_cls': GREY}
    if not cn['ran']:
        return {'n': 'not run', 'cls': GREY, 'd': '', 'd_cls': GREY}
    if p in RENDER:
        d = ''
        cls = GREY
        if prev:
            pc = counts(prev['name'], k)
            if pc['ran'] and not pc['pending']:
                dd = cn['good'] - pc['good']
                d, cls = ('▲ ' + str(dd), GOOD) if dd > 0 else ('▼ ' + str(-dd), BAD) if dd < 0 else ('', GREY)
        return {'n': cn['good'], 'cls': 'ink', 'd': d, 'd_cls': cls}
    return {'n': f"{cn['good']} ran", 'cls': 'ink', 'd': f"{cn['crash']} crash" if cn['crash'] else '', 'd_cls': BAD}


rows = []
main_builds = ([master] if master else []) + releases
for b in main_builds:
    prev = previous(b) if b['ok'] else None
    row = {'name': b['label'], 'link': f"r/{b['name']}.html" if b['ok'] and has(b['name']) else None,
           'date': b['day'], 'sha': b['sha7'], 'badge': ''}
    if not b['ok']:
        row.update(badge='build failed', fixed='n/a', broke='n/a', fixed_cls=GREY, broke_cls=GREY, ms='n/a', d='', d_cls=GREY,
                   cells=[{'n': 'n/a', 'cls': GREY, 'd': '', 'd_cls': GREY} for _ in CELLS])
        rows.append(row)
        continue
    if b['applied'] < PATCHES:
        row['badge'] = f"{b['applied']} of {PATCHES} patches"
    ch = changes(prev['name'], b['name']) if prev else None
    fx = sum(1 for c in ch if c[0] == 'fixed') if ch is not None else None
    br = sum(1 for c in ch if c[0] == 'broke') if ch is not None else None
    ms = ms_median(b['name'])
    d, dc = pct_text(ms_change(prev['name'], b['name']) if prev else None)
    row.update(fixed='n/a' if fx is None else ('▲ ' + str(fx) if fx else '0'), fixed_cls=GOOD if fx else GREY,
               broke='n/a' if br is None else ('▼ ' + str(br) if br else '0'), broke_cls=BAD if br else GREY,
               ms=f'{ms:.2f} ms' if ms else 'n/a', d=d, d_cls=dc,
               cells=[status_cell(b, k, prev) for k in range(len(CELLS))])
    rows.append(row)


def line(vals, w=300):
    v = [x for x in vals if x is not None]
    if len(v) < 2:
        return ''
    lo, hi = min(v), max(v)
    hi = hi if hi > lo else lo + 1
    pts = [(i * w / (len(vals) - 1), 58 - (x - lo) / (hi - lo) * 54) for i, x in enumerate(vals) if x is not None]
    return ' '.join(f'{x:.1f},{y:.1f}' for x, y in pts)


spark_builds = [b for b in chron_rel if has(b['name'])] + ([master] if master and has(master['name']) else [])
sparks = []
if len(spark_builds) >= 2:
    ex = [counts(b['name'], 0)['good'] for b in spark_builds]
    ms = [ms_median(b['name']) for b in spark_builds]
    f, l = spark_builds[0]['label'], spark_builds[-1]['label']
    sparks.append({'label': 'Exact, NVIDIA 1×, by release', 'points': line(ex), 'first': f'{f} · {ex[0]}', 'last': f'{l} · {ex[-1]}',
                   'aria': f'Exact matches on NVIDIA 1x by release: {ex[0]} in {f}, {ex[-1]} in {l}'})
    if ms[0] and ms[-1]:
        sparks.append({'label': 'Median frame time, NVIDIA 1×, by release', 'points': line(ms), 'first': f'{f} · {ms[0]:.2f} ms',
                       'last': f'{l} · {ms[-1]:.2f} ms', 'aria': f'Median frame time on NVIDIA 1x by release: {ms[0]:.2f} ms in {f}, {ms[-1]:.2f} ms in {l}'})
mcard = None
if master and has(master['name']):
    cn = counts(master['name'], 0)
    prev = previous(master)
    ch = changes(prev['name'], master['name']) if prev else []
    run = [f"{CELLS[k][2]} running, {counts(master['name'], k)['ran']} of {counts(master['name'], k)['ran'] + counts(master['name'], k)['pending']}"
           for k in range(len(CELLS)) if counts(master['name'], k)['pending']]
    mcard = {'sha': master['sha7'], 'date': master['day'], 'exact': cn['good'], 'of': len(states),
             'line': ' · '.join([f"{sum(1 for c in ch if c[0] == 'fixed')} fixed", f"{sum(1 for c in ch if c[0] == 'broke')} broke"] + run[:1])}
page('index.html', 'index.html', title='Releases', nav='releases', rows=rows, sparks=sparks, master=mcard,
     n_states=len(states), n_games=len(games), since=chron_rel[0]['name'] if chron_rel else None)


HIST = [('faster ≥10%', lambda x: x <= -10), ('faster 5–10%', lambda x: -10 < x <= -5), ('faster 1–5%', lambda x: -5 < x <= -1),
        ('within 1%', lambda x: -1 < x < 1), ('slower 1–5%', lambda x: 1 <= x < 5), ('slower 5–10%', lambda x: 5 <= x < 10),
        ('slower ≥10%', lambda x: x >= 10)]


def since(b, i, k):
    older = [x for x in chron if when(x['date']) <= when(b['date']) and x['kind'] == b['kind'] or x['name'] == b['name']]
    older = [x for x in chron if x['kind'] == 'release' and when(x['date']) < when(b['date'])][::-1]
    first = b
    for x in older:
        r = R.get((x['name'], k, i))
        if not r or good(r['code']):
            break
        first = x
    return first


def game_rows(b, against, upto):
    hist_rel = upto[-6:]
    out = []
    for g in all_games:
        idx = [SI[(g['slug'], f)] for f in g['frames']]
        perf = {}
        for k, (_, _, label) in enumerate(CELLS):
            def gms(name):
                v = [ms_of(name, i, k) for i in idx]
                v = [x for x in v if x]
                return round(statistics.median(v), 3) if v else None
            perf[label] = {'cols': [gms(x['name']) for x in hist_rel], 'spark': [gms(x['name']) for x in upto],
                           'ch': ms_change(against, b['name'], k, idx) if against else None}
        st = []
        for plat, ks in (('NVIDIA', [0, 1, 2]), ('lavapipe', [3]), ('Adreno 740', [4]), ('Mali-G610', [5])):
            rs = [R.get((b['name'], k, i)) for k in ks for i in idx]
            rs = [r for r in rs if r]
            if not rs:
                st.append(['not run', 'grey'])
                continue
            bad = [r for r in rs if not good(r['code'])]
            if not bad:
                st.append([rs[0]['code'], 'ink'])
            else:
                w = max(bad, key=lambda r: (r['code'] != 'differs', r['px']))
                st.append([text(w['code'], w['px']), 'bad'])
        out.append({'t': g['title'], 's': g['slug'], 'n': len(idx), 'perf': perf, 'st': st})
    return out


for b in builds:
    if not b['ok'] or not has(b['name']):
        continue
    prev = previous(b)
    older = [x['name'] for x in chron if when(x['date']) < when(b['date']) and has(x['name'])][::-1]
    opts = older + ['golden']
    upto = [x for x in chron_rel if when(x['date']) <= when(b['date'])]
    if b['kind'] == 'commit':
        upto = upto + [b]
    for against in ([prev['name']] if prev else [None]) + [a for a in opts if not prev or a != prev['name']]:
        rel = f"r/{b['name']}.html" if against == (prev['name'] if prev else None) else f"r/{b['name']}--{against}.html"
        ch = changes(against, b['name']) if against else []
        broke = [c for c in ch if c[0] == 'broke']
        fixed = [c for c in ch if c[0] == 'fixed']
        cr = sum(1 for k in range(len(CELLS)) for i in range(len(states)) if (R.get((b['name'], k, i)) or {}).get('code') in ('crash', 'cpu fault'))
        cra = sum(1 for k in range(len(CELLS)) for i in range(len(states)) if (R.get((against, k, i)) or {}).get('code') in ('crash', 'cpu fault')) if against else None
        hang = sum(1 for k in range(len(CELLS)) for i in range(len(states)) if (R.get((b['name'], k, i)) or {}).get('code') == 'hang')
        lf = sum(1 for k in range(len(CELLS)) for i in range(len(states)) if (R.get((b['name'], k, i)) or {}).get('code') == 'load failed')
        ms = ms_median(b['name'])
        pc = ms_change(against, b['name']) if against else None
        d, dc = pct_text(pc)
        kpis = [{'label': 'Broke, all configs', 'value': f'▼ {len(broke)}' if broke else '0', 'cls': BAD if broke else GREY},
                {'label': 'Fixed, all configs', 'value': f'▲ {len(fixed)}' if fixed else '0', 'cls': GOOD if fixed else GREY},
                {'label': 'Crash', 'value': cr, 'cls': '', 'note': '' if cra is None else 'unchanged' if cra == cr else (f'▲ {cr - cra}' if cr > cra else f'▼ {cra - cr}'),
                 'note_cls': GREY if cra in (None, cr) else BAD if cr > cra else GOOD},
                {'label': 'Hang', 'value': hang, 'cls': ''}, {'label': 'Load failed', 'value': lf, 'cls': ''},
                {'label': 'Frame time, NVIDIA 1×', 'value': f'{ms:.2f}' if ms else 'n/a', 'cls': '', 'note': d, 'note_cls': dc}]
        cases = []
        for _, i, k, ra, rb in sorted(broke, key=lambda c: (CELLS[c[2]][0] not in RENDER, -(c[4]['px'] or 0))):
            s = states[i]
            case = {'title': s['title'], 'slug': s['game'], 'frame': s['frame'], 'label': CELLS[k][2], 'n': None, 'pics': None,
                    'before': text(ra['code'], ra['px'])}
            if rb['code'] == 'differs':
                n, h, pics = pics_of(b['name'], k, i, rb)
                case.update(n=n, pics=pics, what=f"{rb['px']:,} px differ" + (f' · largest Δ {h[3]} of 255' if h else '') if rb['px'] > 0 else 'picture size differs')
            else:
                case['what'] = rb['code']
            cases.append(case)
        plats = []
        for p, name, kind in PLATS:
            cells = []
            for c in ('x1', 'x2', 'msaa4'):
                k = CI.get((p, c))
                if k is None:
                    cells.append({'text': 'not run', 'cls': GREY, 'bad': ''})
                    continue
                sc = status_cell(b, k, None)
                nb = sum(1 for x in broke if x[2] == k)
                if p in RENDER and isinstance(sc['n'], int):
                    cells.append({'text': f"{sc['n']} exact", 'cls': 'ink', 'bad': f'▼ {nb}' if nb else ''})
                else:
                    cells.append({'text': f"{sc['n']}" + (f", {sc['d']}" if sc['n'] == 'running' else ''), 'cls': sc['cls'],
                                  'bad': sc['d'] if sc['n'] != 'running' else ''})
            rp = warn = 'n/a'
            if p == 'turnip-a740':
                v = [R[(b['name'], 4, i)]['rp'] for i in range(len(states)) if (b['name'], 4, i) in R and R[(b['name'], 4, i)]['rp']]
                w = [R[(b['name'], 4, i)]['warn'] for i in range(len(states)) if (b['name'], 4, i) in R and R[(b['name'], 4, i)]['warn'] is not None]
                rp = f'{statistics.mean(v):.1f}' if v else 'n/a'
                warn = f'{sum(w):,}' if w else 'n/a'
            if p == 'panvk-g610':
                warn = 'not collected'
            plats.append({'name': name, 'kind': kind, 'cells': cells, 'rp': rp, 'warn': warn})
        hist, hn, aria = None, 0, ''
        if against:
            v = [(ms_of(b['name'], i) / ms_of(against, i) - 1) * 100 for i in range(len(states)) if ms_of(b['name'], i) and ms_of(against, i)]
            if v:
                cn = [sum(1 for x in v if f(x)) for _, f in HIST]
                mx = max(cn) or 1
                hist = [{'n': n, 'label': HIST[j][0], 'h': round(n / mx * 130), 'fill': '#15803D' if j < 3 else '#9CA3AF' if j == 3 else '#B91C1C'}
                        for j, n in enumerate(cn)]
                hn = len(v)
                aria = f'{hn} states: ' + ', '.join(f'{n} {HIST[j][0]}' for j, n in enumerate(cn))
        failing = []
        for k in range(len(CELLS)):
            for i in range(len(states)):
                r = R.get((b['name'], k, i))
                if r and not good(r['code']):
                    s = states[i]
                    f = since(b, i, k) if b['kind'] == 'release' else b
                    failing.append({'title': s['title'], 'slug': s['game'], 'frame': s['frame'], 'label': CELLS[k][2],
                                    'result': text(r['code'], r['px']), 'since': f['label'],
                                    'since_link': f"../r/{f['name']}.html" if f['name'] != b['name'] else None})
        gd = {'rel': [x['label'] for x in upto[-6:]], 'against': against, 'rows': game_rows(b, against, upto)}
        page('release.html', rel, title=b['label'], nav='releases',
             b={'name': b['label'], 'file': b['name'], 'date': b['day'], 'sha': b['sha7'],
                'harness': 'harness ' + (f"{b['applied']} of {PATCHES}" if b['applied'] < PATCHES else str(b['applied'])) + ' patches' + (', no anti-aliasing setting' if 'msaa' in b['absent'] else '')},
             against=LABEL.get(against, against) if against else None, default_against=prev['name'] if prev else '',
             against_options=[LABEL.get(a, a) for a in opts], kpis=kpis, broke=cases, broke_shown=cases[:30], platforms=plats,
             hist=hist, hist_n=hn, hist_aria=aria, hist_releases=[x['label'] for x in upto[-6:]],
             first_release=upto[0]['label'] if upto else b['label'], games=all_games, failing=failing,
             gdata=json.dumps(gd, separators=(',', ':')).replace('</', '<\\/'))

# ---------------------------------------------------------------- games
hist_builds = ([master] if master else []) + [b for b in releases if b['ok']]
for g in all_games:
    slug = g['slug']
    m = json.load(open(f'{GOLD}/{slug}/manifest.json'))
    idx = [SI[(slug, f)] for f in g['frames']]
    data = {'slug': slug, 'cells': [[p, c, l, p in RENDER] for p, c, l in CELLS],
            'builds': [[b['name'], b['label']] for b in hist_builds if has(b['name'])] + [['golden', 'golden']],
            'chron': [b['name'] for b in chron_rel if has(b['name'])] + ([master['name']] if master and has(master['name']) else []),
            'states': []}
    for i in idx:
        s = states[i]
        st = {'frame': s['frame'], 'r': {}}
        for bn, _ in data['builds']:
            row = {}
            for k in range(len(CELLS)):
                r = R.get((bn, k, i))
                if r:
                    row[k] = [r['code'], r['px'], round(r['ms'], 3) if r['ms'] else None, r['d10'], r['d40'],
                              HEAT.get((bn, k, i, 10)), HEAT.get((bn, k, i, 40))]
            if row:
                st['r'][bn] = row
        data['states'].append(st)
    inp = m.get('input') or {}
    ex = m.get('explore') or {}
    reach = inp.get('goldens_from_keys')
    info = [f"{len(idx)} states"]
    if ex.get('features_covered'):
        info.append(f"{ex['features_covered']} pipeline features")
    if ex.get('configs_covered'):
        info.append(f"{ex['configs_covered']} pipeline configurations")
    if isinstance(reach, str) and reach:
        info.append(f'keys reach {reach} states')
    elif isinstance(reach, (int, float)):
        info.append(f'keys reach {reach} of {len(idx)} states')
    keys = None
    if os.path.exists(f'{GOLD}/{slug}/keys.txt'):
        dst = os.path.join(OUT, f'g/{slug}.keys.txt')
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy(f'{GOLD}/{slug}/keys.txt', dst)
        keys = f'{slug}.keys.txt'
    exp = sorted(glob.glob(f'{GOLD}/{slug}/explore/*.png'), key=lambda p: int((re.findall(r'\d+', os.path.basename(p)) or ['0'])[-1]))
    explore = None
    if exp:
        pics = []
        for p in exp:
            fr = int((re.findall(r'\d+', os.path.basename(p)) or ['0'])[-1])
            src = webp(p, f'img/explore/{slug}/{os.path.basename(p)[:-4]}.webp', 200)
            pics.append({'src': src, 'frame': fr, 'golden': fr in g['frames']})
        page('explore.html', f'g/{slug}-explore.html', title=g['title'], nav='', slug=slug, short=re.sub(r' \(.*$', '', g['title']),
             pics=pics, golden_frames=', '.join(map(str, g['frames'])))
        explore = f'{slug}-explore.html'
    db_ = data['builds'][0] if data['builds'] else ['golden', 'golden']
    page('game.html', f'g/{slug}.html', title=g['title'], nav='', short=re.sub(r' \(.*$', '', g['title']), info=' · '.join(info),
         states=[{'frame': f} for f in g['frames']], default_build=db_[0], default_build_label=db_[1],
         build_labels=[l for _, l in data['builds']], keys=keys, key_count=inp.get('count', ''), explore=explore,
         gamedata=json.dumps(data, separators=(',', ':')).replace('</', '<\\/'))

# ---------------------------------------------------------------- compare
cb = [b for b in ([master] if master else []) + commits[1:] + releases if b['ok'] and has(b['name'])]
cdata = {'builds': [[b['name'], b['label'], b['date']] for b in cb] + [['golden', 'golden', '']],
         'cells': [l for _, _, l in CELLS], 'states': [[s['game'], s['title'], s['frame']] for s in states], 'r': {}, 'commits': {}}
for bn, _, _ in cdata['builds']:
    arr = []
    for i in range(len(states)):
        for k in range(len(CELLS)):
            r = R.get((bn, k, i))
            arr.append([r['code'], r['px'], round(r['ms'], 3) if r['ms'] else None] if r else None)
    cdata['r'][bn] = arr
for a in cb:
    for b in cb:
        if when(a['date']) < when(b['date']):
            n = commits_between(a, b)
            if n is not None:
                cdata['commits'][f"{a['name']}|{b['name']}"] = n
json.dump(commit_cache, open(CM, 'w'))
page('compare.html', 'compare.html', title='Compare', nav='compare', build_labels=[l for _, l, _ in cdata['builds']],
     cdata=json.dumps(cdata, separators=(',', ':')).replace('</', '<\\/'))

for f in ('site.css', 'site.js'):
    shutil.copy(f'{HERE}/static/{f}', os.path.join(OUT, f))
open(os.path.join(OUT, '.nojekyll'), 'w').close()
print(f'site: {len(builds)} builds, {len(all_games)} games, {len(states)} states, {len(R)} results -> {OUT}')
