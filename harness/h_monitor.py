# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Watches Azahar upstream (REGRESS_UPSTREAM): every release from 2125.0 on (the first with the libretro core) and,
once a week, the head of master; the new weekly master supersedes the previous one, whose jobs still queued are
dropped. A ref without a harness core is built (build/build_core.sh linux, in the checkout REGRESS_TREE, cloned when
missing), registered in the results database and its jobs queued: releases on every platform and configuration,
master commits on 1x of every platform. Newest first. Then the site is made again.
usage: h_monitor.py [--loop seconds] [--releases N] [--dry]   --dry lists what it would build and changes nothing
       h_monitor.py --add <build> [release|commit]   registers a core already in REGRESS_CORES"""
import json, os, re, sqlite3, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h_db

H = os.path.dirname(os.path.abspath(__file__))
FIRST = (2125, 0)
RELEASE_MATRIX = [('nvidia', 'x1,x2,msaa4'), ('lavapipe', 'x1'), ('turnip-a740', 'x1'), ('panvk-g610', 'x1'), ('turnip-a740-sw', 'x1')]
COMMIT_MATRIX = [('nvidia', 'x1'), ('lavapipe', 'x1'), ('turnip-a740', 'x1'), ('panvk-g610', 'x1'), ('turnip-a740-sw', 'x1')]
WEEK = 7 * 86400
GOLDEN_MATRIX = [('lavapipe', 'x1'), ('turnip-a740', 'x1'), ('panvk-g610', 'x1'), ('turnip-a740-sw', 'x1')]


def say(*words):
    print(time.strftime('%H:%M:%S'), *words, flush=True)


def remote():
    out = subprocess.run(['git', 'ls-remote', h_db.UPSTREAM, 'refs/heads/master', 'refs/tags/*'],
                         capture_output=True, text=True, timeout=120).stdout
    tags, master = [], None
    for line in out.splitlines():
        sha, ref = line.split('\t')
        if ref == 'refs/heads/master':
            master = sha
        m = re.fullmatch(r'refs/tags/(\d+)\.(\d+)(?:\.(\d+))?', ref)
        if m and (int(m[1]), int(m[2])) >= FIRST:
            tags.append(((int(m[1]), int(m[2]), int(m[3] or 0)), ref[10:]))
    return [t for _, t in sorted(tags, reverse=True)], master


def build(ref, name):
    if not os.path.isdir(os.path.join(h_db.TREE, '.git')):
        subprocess.run(['git', 'clone', '-q', '--recursive', h_db.UPSTREAM, h_db.TREE], check=True)
    out = os.path.join(h_db.CORES, name)
    subprocess.run(['bash', os.path.join(h_db.ROOT, 'build', 'build_core.sh'), 'linux', h_db.TREE, out],
                   env=dict(os.environ, REF=ref), capture_output=True, text=True)


def register(db, name, kind):
    path = os.path.join(h_db.CORES, name, 'build.json')
    b = json.load(open(path)) if os.path.exists(path) else {'status': 'build failed'}
    db.execute('INSERT OR REPLACE INTO builds VALUES (?,?,?,?,?,?,?,?,?)',
               (name, b.get('ref'), b.get('sha'), b.get('date'), kind, b.get('status'),
                ' '.join(b.get('patches_failed', [])), b.get('build_seconds'), time.time()))
    db.commit()
    return b


def supersede(db, newest):
    for (old,) in db.execute("SELECT name FROM builds WHERE kind='commit' AND name != ? AND status LIKE 'built%'",
                             (newest,)).fetchall():
        db.execute("UPDATE builds SET status='superseded' WHERE name=?", (old,))
        n = db.execute("UPDATE jobs SET status='superseded' WHERE build=? AND status='queued'", (old,)).rowcount
        say(old, f'superseded by {newest}: {n} queued jobs dropped')
    db.commit()


def enqueue(build, platform, configs, prio):
    if platform not in {p['name'] for p in h_db.platforms()}:
        return None
    return subprocess.run([sys.executable, f'{H}/h_enqueue.py', build, platform, configs, 'all', str(prio)],
                          capture_output=True, text=True).stdout.strip()


def once(releases, dry):
    if dry:
        db = sqlite3.connect(f'file:{h_db.DB}?mode=ro', uri=True) if os.path.exists(h_db.DB) else None
        if db:
            db.row_factory = sqlite3.Row
    else:
        db = h_db.init()
    tags, master = remote()
    todo = []
    last = db.execute("SELECT built_at FROM builds WHERE kind='commit' AND status LIKE 'built%' "
                      "ORDER BY built_at DESC LIMIT 1").fetchone() if db else None
    if master and (not last or time.time() - float(last['built_at'] or 0) >= WEEK):
        todo.append((f'master-{master[:7]}', master, 'commit', COMMIT_MATRIX, 3))
    for t in tags[:releases]:
        todo.append((t, t, 'release', RELEASE_MATRIX, 2))
    for name, ref, kind, matrix, prio in todo:
        if db and db.execute('SELECT 1 FROM builds WHERE name=?', (name,)).fetchone():
            continue
        say('build', name, ref if ref != name else '')
        if dry:
            continue
        build(ref, name)
        b = register(db, name, kind)
        say(name, b.get('status'))
        if kind == 'commit' and b.get('status', '').startswith('built'):
            supersede(db, name)
        if os.path.exists(os.path.join(h_db.CORES, name, 'azahar_libretro.so')):
            for platform, configs in matrix:
                print('  ', enqueue(name, platform, configs, prio), flush=True)
    if dry:
        return
    # the golden core on every platform that is compared with itself, for the states added since
    if os.path.exists(os.path.join(h_db.core_dir('golden'), 'azahar_libretro.so')):
        for platform, configs in GOLDEN_MATRIX:
            out = enqueue('golden', platform, configs, 4)
            if not out.startswith('queued 0 '):
                say(out)
    # states added since a build was queued, and builds queued before the full matrix
    for name, kind in db.execute("SELECT name, kind FROM builds WHERE status LIKE 'built%' AND name != 'golden'").fetchall():
        matrix, prio = (RELEASE_MATRIX, 2) if kind == 'release' else (COMMIT_MATRIX, 3)
        for platform, configs in matrix:
            out = enqueue(name, platform, configs, prio)
            if not out.startswith('queued 0 '):
                say(out)
    r = subprocess.run([sys.executable, os.path.join(h_db.ROOT, 'site', 'h_site.py')], capture_output=True, text=True)
    say(r.stdout.strip() or r.stderr.strip()[-300:])


if __name__ == '__main__':
    if '--add' in sys.argv:
        i = sys.argv.index('--add')
        name, kind = sys.argv[i + 1], (sys.argv[i + 2:] or ['commit'])[0]
        print(name, register(h_db.init(), name, kind).get('status'))
        sys.exit(0)
    loop = int(sys.argv[sys.argv.index('--loop') + 1]) if '--loop' in sys.argv else 0
    releases = int(sys.argv[sys.argv.index('--releases') + 1]) if '--releases' in sys.argv else 99
    while True:
        once(releases, '--dry' in sys.argv)
        if not loop:
            break
        time.sleep(loop)
