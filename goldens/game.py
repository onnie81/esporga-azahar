# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""One game end to end: branching exploration, choice of states, goldens, the keys played again from boot, manifest.
The goldens go to <goldens>/<slug>, slug being the title with anything but letters, digits, dot, dash and
underscore turned into "_". A key file <hints>/<slug>.keys (see hint.py) gives the input to play first.
usage: game.py [host options] --roms <dir> --goldens <dir> <rom> [--title T] [--hints <dir>] [--frames N]"""
import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explore  # noqa: E402
import golden  # noqa: E402
import hint as hints  # noqa: E402
import host  # noqa: E402
import manifest  # noqa: E402
import replay  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def slug_of(title):
    return re.sub(r'[^A-Za-z0-9._-]+', '_', title).strip('_')


def game(h, rom, roms, root, title=None, hint_dir=None, work=None, frames=7200, every=300, probes=3, core=None):
    title = title or os.path.splitext(os.path.basename(rom))[0]
    slug = slug_of(title)
    d = os.path.join(root, slug)
    w = work or os.path.join(root, '_work', slug)
    shutil.rmtree(w, ignore_errors=True)
    shutil.rmtree(d + '.tmp', ignore_errors=True)
    os.makedirs(w)
    os.makedirs(d + '.tmp')
    t0 = time.time()
    hint = os.path.join(hint_dir, slug + '.keys') if hint_dir else None
    if hint and os.path.exists(hint):
        try:
            frames = hints.read(hint, every)['frames']
        except hints.HintError as e:
            os.makedirs(d, exist_ok=True)
            shutil.copy(hint, os.path.join(d, 'hint.keys'))
            open(os.path.join(d, 'status.txt'), 'w').write(f'hint unreadable: {e}\n')
            shutil.rmtree(d + '.tmp')
            return f'hint unreadable: {e}'
        shutil.copy(hint, os.path.join(d + '.tmp', 'hint.keys'))
    else:
        hint = None
    explore.explore(h, rom, w, title, frames, every, probes, hint=hint)
    with open(os.path.join(w, 'select.txt'), 'w') as out:
        subprocess.run([sys.executable, os.path.join(HERE, 'select_states.py'), w], stdout=out, stderr=subprocess.STDOUT)
    if os.path.exists(os.path.join(w, 'selection.json')):
        lines = golden.goldens(h, rom, w, d + '.tmp')
        if any(l.split()[1] in ('exact', 'masked') for l in lines):
            replay.replay(h, rom, w, d + '.tmp', frames, every)
        shutil.copy(os.path.join(w, 'selection.json'), d + '.tmp')
    with open(os.path.join(w, 'sig.log'), 'rb') as src, open(os.path.join(d + '.tmp', 'sig.log'), 'wb') as dst:
        shutil.copyfileobj(src, dst)
    os.makedirs(os.path.join(d + '.tmp', 'explore'), exist_ok=True)
    for p in glob.glob(os.path.join(w, 'pics', '*.png')):
        shutil.copy(p, os.path.join(d + '.tmp', 'explore'))
    for name in ('keys.txt', 'keys.txt.choices'):
        if os.path.exists(os.path.join(w, name)):
            shutil.copy(os.path.join(w, name), d + '.tmp')
    line = manifest.write(title, rom, roms, w, d + '.tmp', int(time.time() - t0), core, frames, every, probes)
    shutil.rmtree(d, ignore_errors=True)
    os.rename(d + '.tmp', d)
    return f'{line} {title}'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    host.add_arguments(ap)
    ap.add_argument('--roms', default=os.environ.get('ESPORGA_ROMS'), help='your ROM folder (env ESPORGA_ROMS)')
    ap.add_argument('--goldens', default=os.environ.get('ESPORGA_GOLDENS', 'goldens'),
                    help='where the goldens go (env ESPORGA_GOLDENS)')
    ap.add_argument('--hints', default=os.environ.get('ESPORGA_HINTS'), help='key files by game slug')
    ap.add_argument('--work', help='work dir (default <goldens>/_work/<slug>)')
    ap.add_argument('--title')
    ap.add_argument('--frames', type=int, default=7200)
    ap.add_argument('--every', type=int, default=300)
    ap.add_argument('--probes', type=int, default=3)
    ap.add_argument('rom')
    a = ap.parse_args()
    rom = a.rom if os.path.isabs(a.rom) or not a.roms else os.path.join(a.roms, a.rom)
    print(game(host.from_args(a), rom, a.roms, a.goldens, a.title, a.hints, a.work, a.frames, a.every, a.probes, a.core),
          flush=True)


if __name__ == '__main__':
    main()
