# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Queues harness jobs: every golden state (status ok) of every game, or the first N games, for a build on platforms and
configurations. Builds listed in <REGRESS_DIR>/blocked_builds.txt cannot load the golden states (an older save state
format): their jobs are queued as blocked.
usage: h_enqueue.py <build> <platforms,...> <configs,...> [games N|all] [priority]"""
import glob, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h_db

build, platforms, configs = sys.argv[1], sys.argv[2].split(','), sys.argv[3].split(',')
limit = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != 'all' else None
priority = int(sys.argv[5]) if len(sys.argv) > 5 else 0
db = h_db.init()
bf = os.path.join(h_db.DIR, 'blocked_builds.txt')
blocked = set(open(bf).read().split()) if os.path.exists(bf) else set()
bj = os.path.join(h_db.core_dir(build), 'build.json')
absent = json.load(open(bj)).get('absent', []) if os.path.exists(bj) else []
if 'msaa' in absent and 'msaa4' in configs:
    configs.remove('msaa4')
    print(f'{build} has no anti-aliasing setting: msaa4 left out')
games = []
for m in sorted(glob.glob(os.path.join(h_db.GOLD, '*', 'manifest.json'))):
    j = json.load(open(m))
    if j.get('status') != 'ok' or not j.get('states'):
        continue
    game = os.path.basename(os.path.dirname(m))
    games.append(game)
    for s in j['states']:
        db.execute('INSERT OR REPLACE INTO states VALUES (?,?,?,?,?)',
                   (game, s['frame'], j['title'], len(s.get('features') or []), s.get('configs')))
games = games[:limit] if limit else games
n = 0
for game in games:
    for (frame,) in db.execute('SELECT frame FROM states WHERE game=?', (game,)).fetchall():
        for p in platforms:
            for c in configs:
                cur = db.execute('INSERT OR IGNORE INTO jobs(build, platform, config, test, game, frame, priority, status) '
                                 'VALUES (?,?,?,?,?,?,?,?)', (build, p, c, 'state', game, frame, priority,
                                                              'blocked' if build in blocked else 'queued'))
                n += cur.rowcount
db.commit()
print(f'queued {n} jobs for {build} on {",".join(platforms)} {",".join(configs)}, {len(games)} games')
