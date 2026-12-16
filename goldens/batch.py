# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Goldens of every game in your ROM folder that has none yet, several games at once. Games with a key file go first.
A game is taken with a lock directory under <goldens>/_locks, so more than one batch can share a goldens folder.
The log of each game is appended to <goldens>/_batch.log.
usage: batch.py [host options] --roms <dir> --goldens <dir> [--hints <dir>] [--jobs N] [--frames N]"""
import argparse
import os
import subprocess
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import host  # noqa: E402
from game import slug_of  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
EXT = ('.cci', '.3ds', '.cxi', '.zcci', '.zcxi', '.3dsx', '.app', '.elf', '.axf')


def queue(roms, root, hint_dir):
    games = []
    for dirpath, _, files in os.walk(roms):
        for f in files:
            if f.lower().endswith(EXT):
                games.append((os.path.splitext(f)[0], os.path.relpath(os.path.join(dirpath, f), roms)))
    has_hint = lambda t: bool(hint_dir) and os.path.exists(os.path.join(hint_dir, slug_of(t) + '.keys'))
    return sorted(games, key=lambda g: (not has_hint(g[0]), g))


def take(root, title):
    slug = slug_of(title)
    if os.path.exists(os.path.join(root, slug, 'status.txt')):
        return False
    try:
        os.mkdir(os.path.join(root, '_locks', slug))
        return True
    except FileExistsError:
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    host.add_arguments(ap)
    ap.add_argument('--roms', default=os.environ.get('ESPORGA_ROMS'), required='ESPORGA_ROMS' not in os.environ)
    ap.add_argument('--goldens', default=os.environ.get('ESPORGA_GOLDENS', 'goldens'))
    ap.add_argument('--hints', default=os.environ.get('ESPORGA_HINTS'))
    ap.add_argument('--jobs', type=int, default=1)
    ap.add_argument('--frames', type=int, default=7200)
    a, rest = ap.parse_known_args()
    os.makedirs(os.path.join(a.goldens, '_locks'), exist_ok=True)
    games = queue(a.roms, a.goldens, a.hints)
    lock = threading.Lock()
    log = open(os.path.join(a.goldens, '_batch.log'), 'a')

    def worker():
        while True:
            with lock:
                nxt = next((g for g in games if take(a.goldens, g[0])), None)
                if nxt:
                    games.remove(nxt)
            if not nxt:
                return
            title, rel = nxt
            cmd = [sys.executable, os.path.join(HERE, 'game.py'), '--runner', a.runner, '--roms', a.roms,
                   '--goldens', a.goldens, '--title', title, '--frames', str(a.frames), '--timeout', str(a.timeout),
                   '--stall', str(a.stall)]
            for flag, value in (('--core', a.core), ('--system', a.system), ('--saves', a.saves), ('--hints', a.hints)):
                if value:
                    cmd += [flag, value]
            out = subprocess.run(cmd + [rel], capture_output=True, text=True)
            with lock:
                log.write(out.stdout + out.stderr)
                log.flush()
                print((out.stdout.strip().splitlines() or [f'failed: {title}'])[-1], flush=True)
            os.rmdir(os.path.join(a.goldens, '_locks', slug_of(title)))

    threads = [threading.Thread(target=worker) for _ in range(a.jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


if __name__ == '__main__':
    main()
