# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Plays a game from boot and branches: at every hold the core keeps the state, tries input patterns from it up to
the next hold, and plays the one that reached the most pipeline configurations and features not seen before
(AZAHAR_EXPLORE, patch p_g_explore). Writes into the work dir a save state at every hold (states/), the pipeline
features of every frame (sig.log), the input played (keys.txt) and what each checkpoint tried (keys.txt.choices),
then a picture of each state, 10 frames after it is loaded (pics/). When the core dies, the game starts again from
the state of the last checkpoint, without the pattern it died playing, up to three times.
usage: explore.py [host options] <rom> <work dir> [--title T] [--frames N] [--every E] [--probes P] [--hint file]"""
import argparse
import glob
import os
import shutil
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hint as hints  # noqa: E402
import host  # noqa: E402

FIRST_HOLD, LOAD_AT = 600, 30


def boot_keys(first):
    """A every 60 frames from 240 and START at 390 and 510, up to the first checkpoint."""
    items = [f'{f}:8*6' for f in range(240, first - 30, 60)] + [f'{f}:3*6' for f in (390, 510) if f < first - 30]
    return ','.join(sorted(items, key=lambda i: int(i.split(':')[0])))


def holds(after, frames, every):
    return [h for h in range(FIRST_HOLD, frames + 1, every) if h > after] + [frames + 60]


def frames_needed(at, frames, every, probes, start):
    checkpoints = len([h for h in range(max(FIRST_HOLD, start, at), frames + 1, every)])
    played = LOAD_AT * (at > 0) + frames + 60 - at
    return int((played + probes * every * checkpoints) * 1.25) + 120


def render(h, rom, w):
    """A picture of each state of the work dir, 10 frames after it is loaded, in one run."""
    states = sorted(int(os.path.basename(p)[:-6]) for p in glob.glob(os.path.join(w, 'states', '*.state')))
    if not states:
        return
    span = 41
    reload, shots = [], {}
    for i, s in enumerate(states):
        reload.append(f'{LOAD_AT + span * i}:{os.path.join(w, "states", f"{s}.state")}')
        shots[LOAD_AT + span * i + 10] = os.path.join(w, 'pics', f'{s}.png')
    h.run(rom, LOAD_AT + span * len(states) + 1, env={'AZAHAR_RELOAD': ','.join(reload)}, shots=shots,
          saves_from=os.path.join(w, 'states', 'saves'), log=os.path.join(w, 'render.log'))


def explore(h, rom, w, title, frames=7200, every=300, probes=3, probe_frames=120, hint=None):
    keys, start = boot_keys(FIRST_HOLD), 0
    if hint:
        hh = hints.read(hint, every, FIRST_HOLD)
        keys, frames, start = hh['keys'], hh['frames'], hh['start']
        if not hh['explore']:
            probes = 0
    for pattern in ('pics', 'states', 'try*', 'sig*.log', 'keys.txt*', 'explore*.log', 'render.log'):
        for p in glob.glob(os.path.join(w, pattern)):
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    os.makedirs(os.path.join(w, 'pics'))
    os.makedirs(os.path.join(w, 'states'))
    seed = zlib.crc32(title.encode())
    at, avoid, restarts = 0, [], 0
    for attempt in range(1, 5):
        trial = os.path.join(w, f'try{attempt}')
        os.makedirs(trial)
        env = {'AZAHAR_EXPLORE': f'{probes},{probe_frames},{frames},{seed + attempt}',
               'AZAHAR_EXPLORE_LOG': os.path.join(w, 'keys.txt'), 'AZAHAR_STATE_DIR': trial,
               'AZAHAR_SIG_LOG': os.path.join(w, f'sig{attempt}.log'),
               'AZAHAR_HOLDS': ','.join(map(str, holds(at, frames, every))),
               'AZAHAR_EXPLORE_START': start or None}
        if at == 0:
            env['AZAHAR_KEYS'] = keys
            saves_from = None
        else:
            played = [k.strip() for k in open(os.path.join(w, 'keys.txt')) if k.strip()]
            env['AZAHAR_KEYS'] = ','.join(k for k in played if int(k.split(':')[0]) < at)
            env.update({'AZAHAR_RELOAD': f'{LOAD_AT}:{os.path.join(w, "states", f"{at}.state")}',
                        'AZAHAR_EXPLORE_FROM': at, 'AZAHAR_EXPLORE_AVOID': ','.join(avoid) or None})
            saves_from = os.path.join(w, 'states', 'saves')
        result = h.run(rom, frames_needed(at, frames, every, probes, start), env=env,
                       saves_from=saves_from, saves_to=os.path.join(trial, 'saves'),
                       log=os.path.join(w, f'explore{attempt}.log'), watch=env['AZAHAR_SIG_LOG'])
        for p in glob.glob(os.path.join(trial, '*.state')):
            shutil.copy(p, os.path.join(w, 'states'))
        shutil.rmtree(os.path.join(w, 'states', 'saves'), ignore_errors=True)
        shutil.copytree(os.path.join(trial, 'saves'), os.path.join(w, 'states', 'saves'))
        if result != 'died':
            break
        done = [int(os.path.basename(p)[:-6]) for p in glob.glob(os.path.join(w, 'states', '*.state'))]
        done = [d for d in done if d <= frames]
        if not done:
            break
        c = max(done)
        if c != at:
            avoid = []
        try:
            pf, pn = open(os.path.join(w, 'keys.txt.probe')).read().split()[:2]
        except (OSError, ValueError):
            pf, pn = None, None
        if pf == str(c) and pn and pn != 'played':
            avoid.append(pn)
        at = c
        restarts += 1
    with open(os.path.join(w, 'sig.log'), 'w') as out:
        for p in sorted(glob.glob(os.path.join(w, 'sig[0-9]*.log'))):
            out.write(open(p, errors='ignore').read())
    render(h, rom, w)
    states = len(glob.glob(os.path.join(w, 'states', '*.state')))
    line = f'explored {frames} frames: {states} states, result {result}'
    if restarts:
        line += f', {restarts} restarts'
    if hint:
        line += f', keys from {os.path.basename(hint)}, branching from {start or FIRST_HOLD}'
    open(os.path.join(w, 'explore.txt'), 'w').write(line + '\n')
    return line


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    host.add_arguments(ap)
    ap.add_argument('rom')
    ap.add_argument('work')
    ap.add_argument('--title')
    ap.add_argument('--frames', type=int, default=7200)
    ap.add_argument('--every', type=int, default=300)
    ap.add_argument('--probes', type=int, default=3)
    ap.add_argument('--probe-frames', type=int, default=120)
    ap.add_argument('--hint')
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    title = a.title or os.path.splitext(os.path.basename(a.rom))[0]
    print(explore(host.from_args(a), a.rom, a.work, title, a.frames, a.every, a.probes, a.probe_frames, a.hint))


if __name__ == '__main__':
    main()
