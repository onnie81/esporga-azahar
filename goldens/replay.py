# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Do the keys of an exploration reach its goldens? keys.txt is played again from boot, with the same state round
trip at each hold as the exploration made (AZAHAR_EXPLORE with 0 probes), and a state written at each hold. Each
golden state as the replay reached it is then played like the golden (fresh start, loaded at frame 30, pictures 10
and 40 frames later) and compared with the golden's 1x pictures. Prints "keys reach the goldens: <ok> of <n>".
usage: replay.py [host options] <rom> <work dir> <golden dir> [--frames N] [--every E]"""
import argparse
import glob
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import host  # noqa: E402
from explore import FIRST_HOLD, LOAD_AT  # noqa: E402


def replay(h, rom, w, d, frames=7200, every=300):
    r = os.path.join(w, 'replay')
    goldens = sorted(int(os.path.basename(p)[:-6]) for p in glob.glob(os.path.join(d, 'states', '*.state')))
    if not goldens:
        return 'keys reach the goldens: 0 of 0'
    last = max(goldens)
    keys = [k.strip() for k in open(os.path.join(w, 'keys.txt')) if k.strip()]
    holds = [x for x in list(range(FIRST_HOLD, frames + 1, every)) + [frames + 60] if x <= last]
    os.makedirs(os.path.join(r, 'states'), exist_ok=True)
    h.run(rom, last + 2, env={'AZAHAR_KEYS': ','.join(keys), 'AZAHAR_HOLDS': ','.join(map(str, holds)),
                              'AZAHAR_EXPLORE': f'0,120,{frames},0', 'AZAHAR_STATE_DIR': os.path.join(r, 'states'),
                              'AZAHAR_SIG_LOG': os.path.join(r, 'sig.log')},
          log=os.path.join(r, 'run.log'), watch=os.path.join(r, 'sig.log'))
    ok = n = 0
    for frame in goldens:
        state = os.path.join(r, 'states', f'{frame}.state')
        if not os.path.exists(state):
            continue
        n += 1
        shots = {LOAD_AT + k: os.path.join(r, f'{frame}_{k}.png') for k in (10, 40)}
        h.run(rom, LOAD_AT + 41, env={'AZAHAR_RELOAD': f'{LOAD_AT}:{state}'}, shots=shots,
              saves_from=os.path.join(w, 'states', 'saves'), log=os.path.join(r, f'check_{frame}.log'))
        same = True
        for k in (10, 40):
            p = os.path.join(r, f'{frame}_{k}.png')
            if not os.path.exists(p):
                same = False
                break
            a = np.asarray(Image.open(os.path.join(d, 'pics', f'{frame}_x1a_{k}.png')).convert('RGB'))
            b = np.asarray(Image.open(p).convert('RGB'))
            same = same and a.shape == b.shape and not (a != b).any()
        ok += same
    line = f'keys reach the goldens: {ok} of {n}'
    open(os.path.join(w, 'keycheck.txt'), 'w').write(line + '\n')
    return line


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    host.add_arguments(ap)
    ap.add_argument('rom')
    ap.add_argument('work')
    ap.add_argument('dest')
    ap.add_argument('--frames', type=int, default=7200)
    ap.add_argument('--every', type=int, default=300)
    a = ap.parse_args()
    print(replay(host.from_args(a), a.rom, a.work, a.dest, a.frames, a.every))


if __name__ == '__main__':
    main()
