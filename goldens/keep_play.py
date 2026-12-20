# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Keeps the play states a play.py run reached, beside the goldens of their games in a root of their own: the state, its
saves, its keys, and the pictures 10 and 40 frames after the load, played twice at 1x on the device of the goldens. The
pictures are 'exact' when the two plays agree. The input from the golden state to the play state goes in the manifest
as a chain of steps, each loading the state of the step before at frame 30 and keeping the state at frame 330.
usage: keep_play.py --core <so> --runner <bin> --roms <dir> --goldens <dir> <play run dir> <play goldens dir>"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image

LOAD_AT = 30
ENV = {'AZAHAR_FIXED_CLOCK': '1', 'AZAHAR_NO_BAR': '1', 'AZAHAR_MSAA': '0', 'AZAHAR_ASYNC_SHADERS': '0',
       'AZAHAR_FRAGMENT_INTERPRETER': '0', 'AZAHAR_PRESENT_WAIT': '1'}


def shoot(args, rom, state, saves, keys, out, tag):
    h = tempfile.mkdtemp(prefix='keep-play-')
    try:
        os.makedirs(f'{h}/system')
        os.makedirs(f'{h}/saves/Azahar/cheats')
        for s in ('sdmc', 'nand', 'sysdata'):
            if os.path.isdir(f'{saves}/{s}'):
                shutil.copytree(f'{saves}/{s}', f'{h}/saves/Azahar/{s}')
        env = dict(os.environ, **ENV, AZAHAR_RELOAD=f'{LOAD_AT}:{state}', AZAHAR_KEYS=keys or '')
        if args.icd:
            env['VK_ICD_FILENAMES'] = args.icd
        cmd = [args.runner, '--core', args.core, '--rom', rom, '--system', f'{h}/system', '--saves', f'{h}/saves',
               '--frames', str(LOAD_AT + 42), '--shot', f'{LOAD_AT + 10}:{out}/{tag}_10.png',
               '--shot', f'{LOAD_AT + 40}:{out}/{tag}_40.png']
        subprocess.run(cmd, env=env, stdout=open(f'{out}/{tag}.log', 'w'), stderr=subprocess.STDOUT, timeout=900)
    finally:
        shutil.rmtree(h, ignore_errors=True)
    return [np.asarray(Image.open(f'{out}/{tag}_{n}.png').convert('RGB')) for n in (10, 40)]


def keep(args, d):
    res = json.load(open(f'{d}/result.json'))
    if res.get('reached') is False:
        return res['game'], 'not in play'
    slug, f0 = res['game'], res['frame']
    chain = json.load(open(f'{d}/chain.json'))
    frame = f0 + 300 * (res["steps"] - 1)
    golden = json.load(open(os.path.join(args.goldens, slug, 'manifest.json')))
    rom = os.path.join(args.roms, golden['rom'])
    work = f'{d}/keep'
    os.makedirs(work, exist_ok=True)
    a = shoot(args, rom, res['state'], res['saves'], res['keys'], work, 'x1a')
    b = shoot(args, rom, res['state'], res['saves'], res['keys'], work, 'x1b')
    diff = [int((x != y).any(axis=2).sum()) for x, y in zip(a, b)]
    gd = os.path.join(args.dest, slug)
    os.makedirs(f'{gd}/states', exist_ok=True)
    os.makedirs(f'{gd}/pics', exist_ok=True)
    shutil.copy(res['state'], f'{gd}/states/{frame}.state')
    if not os.path.isdir(f'{gd}/states/saves'):
        shutil.copytree(res['saves'], f'{gd}/states/saves')
    for t in ('x1a', 'x1b'):
        for n in (10, 40):
            shutil.copy(f'{work}/{t}_{n}.png', f'{gd}/pics/{frame}_{t}_{n}.png')
    path = f'{gd}/manifest.json'
    man = json.load(open(path)) if os.path.exists(path) else {
        'title': golden['title'], 'rom': golden['rom'],
        'from': f'{os.path.join(args.goldens, slug)}: states/{f0}.state, states/saves',
        'play': 'the state loads at frame 30 as with the goldens; a state with keys is played with AZAHAR_KEYS set to '
                'them (frames counted from the start of the run), which esporga submit does on its own',
        'frame': 'the frame of the state counted from boot along the chain', 'states': [], 'chain': []}
    for k in ('rom_sha256', 'rom_sha1', 'rom_size', 'rom_title_id', 'rom_usize'):
        if k in golden:
            man[k] = golden[k]
    man['states'] = [s for s in man['states'] if s['frame'] != frame] + [{
        'frame': frame, 'from': f'golden {f0}, {res["steps"] - 1} play steps', 'keys': res['keys'],
        'what': chain[-1]['text'] or chain[-1]['input'], 'pictures': 'exact' if not any(diff) else 'differ',
        'differing_pixels': diff, 'state': f'states/{frame}.state',
        'state_sha256': hashlib.sha256(open(res['state'], 'rb').read()).hexdigest()}]
    man['chain'] = [c for c in man['chain'] if c.get('to') != frame] + [{
        'to': frame, 'steps': [{'step': c['step'], 'input': c['input'], 'keys': c['keys'], 'take': c['take']}
                               for c in chain[:-1]]}]
    json.dump(man, open(path, 'w'), indent=1)
    return slug, f'{frame} {"exact" if not any(diff) else "differ"} {diff}'


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('run', help='the work directory of a play.py run')
    p.add_argument('dest', help='root of the play goldens, one directory per game as with the goldens')
    p.add_argument('games', nargs='*', help='only these slugs')
    p.add_argument('--runner', default=os.environ.get('ESPORGA_RUNNER', 'esporga_runner'))
    p.add_argument('--core', default=os.environ.get('ESPORGA_CORE'))
    p.add_argument('--roms', default=os.environ.get('ESPORGA_ROMS'))
    p.add_argument('--goldens', default=os.environ.get('ESPORGA_GOLDENS'))
    p.add_argument('--icd', default=None, help='Vulkan ICD of the goldens device (VK_ICD_FILENAMES)')
    args = p.parse_args()
    for x in sorted(os.listdir(args.run)):
        d = os.path.join(args.run, x)
        if not os.path.exists(f'{d}/result.json'):
            continue
        if args.games and json.load(open(f'{d}/result.json'))['game'] not in args.games:
            continue
        print(*keep(args, d), flush=True)


if __name__ == '__main__':
    main()
