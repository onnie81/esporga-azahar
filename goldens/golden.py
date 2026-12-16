# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""The goldens of the states chosen by select_states.py. The game starts fresh and the frame script loads the state
at frame 30; pictures are taken 10 and 40 frames after that. Each state is played at 1x twice (a third time when
they differ), at 2x and with MSAA x4, with the pipeline features of the first 1x play. Pixels that differ between the
1x plays form the state's mask; a state is kept when they are at most 2% of the picture, otherwise the next
alternate is tried. Prints one line per state tried: "<frame> exact|masked|unstable <pixels at 10>,<pixels at 40>
<fraction>".
usage: golden.py [host options] <rom> <work dir> <golden dir>"""
import argparse
import json
import os
import shutil
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import host  # noqa: E402

MAX_FRACTION = 0.02
LOAD_AT = 30
PLAYS = (('x2', 2, 0), ('msaa4', 1, 2))


def play(h, rom, w, state, tag, res, msaa, sig=None):
    """Pictures 10 and 40 frames after loading the state, as arrays by those numbers."""
    shots = {LOAD_AT + n: os.path.join(w, f'run_{tag}_{n}.png') for n in (10, 40)}
    for p in shots.values():
        if os.path.exists(p):
            os.remove(p)
    env = {'AZAHAR_RELOAD': f'{LOAD_AT}:{state}', 'AZAHAR_MSAA': msaa, 'AZAHAR_SIG_LOG': sig}
    h.run(rom, LOAD_AT + 41, env=env, shots=shots, saves_from=os.path.join(w, 'states', 'saves'),
          options={'citra_resolution_factor': res}, log=os.path.join(w, f'golden_{tag}.log'))
    return {n: np.asarray(Image.open(p).convert('RGB')) for n, p in ((f - LOAD_AT, p) for f, p in shots.items())
            if os.path.exists(p)}


def attempt(h, rom, w, d, frame):
    state = os.path.join(w, 'states', f'{frame}.state')
    keep = lambda tag, n: shutil.copy(os.path.join(w, f'run_{tag}_{n}.png'), os.path.join(d, 'pics', f'{frame}_{tag}_{n}.png'))
    a = play(h, rom, w, state, 'x1a', 1, 0, sig=os.path.join(d, f'sig_{frame}.log'))
    for n in (10, 40):
        if n in a:
            shutil.copy(os.path.join(w, f'run_x1a_{n}.png'), os.path.join(w, f'keep_x1a_{n}.png'))
    b = play(h, rom, w, state, 'x1b', 1, 0)
    if set(a) != {10, 40} or set(b) != {10, 40}:
        return 'unstable', 'missing', 1.0
    masks = {n: (a[n] != b[n]).any(axis=2) for n in (10, 40)}
    if any(m.any() for m in masks.values()):
        c = play(h, rom, w, state, 'x1c', 1, 0)
        if set(c) != {10, 40}:
            return 'unstable', 'missing', 1.0
        for n in (10, 40):
            masks[n] |= (a[n] != c[n]).any(axis=2)
    counts = {n: int(m.sum()) for n, m in masks.items()}
    fraction = max(counts[n] / masks[n].size for n in (10, 40))
    status = 'exact' if fraction == 0 else 'masked' if fraction <= MAX_FRACTION else 'unstable'
    diff = f'{counts[10]},{counts[40]}'
    if status == 'unstable':
        return status, diff, fraction
    shutil.copy(state, os.path.join(d, 'states', f'{frame}.state'))
    for n in (10, 40):
        shutil.copy(os.path.join(w, f'keep_x1a_{n}.png'), os.path.join(d, 'pics', f'{frame}_x1a_{n}.png'))
        keep('x1b', n)
        if counts[n]:
            Image.fromarray((masks[n] * 255).astype(np.uint8)).save(os.path.join(d, 'pics', f'{frame}_mask_{n}.png'))
    for tag, res, msaa in PLAYS:
        for n in play(h, rom, w, state, tag, res, msaa):
            keep(tag, n)
    return status, diff, fraction


def goldens(h, rom, w, d):
    sel = json.load(open(os.path.join(w, 'selection.json')))
    os.makedirs(os.path.join(d, 'states'), exist_ok=True)
    os.makedirs(os.path.join(d, 'pics'), exist_ok=True)
    if os.path.isdir(os.path.join(w, 'states', 'saves')):
        shutil.rmtree(os.path.join(d, 'states', 'saves'), ignore_errors=True)
        shutil.copytree(os.path.join(w, 'states', 'saves'), os.path.join(d, 'states', 'saves'))
    alternates = [c['frame'] for c in sel.get('alternates', [])]
    lines = []
    for p in sel['picks']:
        frame = p['frame']
        while True:
            status, diff, fraction = attempt(h, rom, w, d, frame)
            lines.append(f'{frame} {status} {diff} {fraction:.5f}')
            print(lines[-1], flush=True)
            if status != 'unstable' or not alternates:
                break
            frame = alternates.pop(0)
    open(os.path.join(w, 'golden.txt'), 'w').write('\n'.join(lines) + '\n')
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    host.add_arguments(ap)
    ap.add_argument('rom')
    ap.add_argument('work')
    ap.add_argument('dest')
    a = ap.parse_args()
    goldens(host.from_args(a), a.rom, a.work, a.dest)


if __name__ == '__main__':
    main()
