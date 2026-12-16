# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Writes a game's manifest.json and status.txt from its work dir and golden dir.
usage: manifest.py <title> <rom file> <rom root> <work dir> <golden dir> <seconds> [--core <core>]"""
import argparse
import hashlib
import json
import os
import re
import struct


def file_hash(path, algo):
    h = hashlib.new(algo)
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def rom_ident(path):
    """Title ID and uncompressed size of a CCI or CXI, plain or Z3DS-compressed (that needs the zstandard module),
    or (None, None) for anything else."""
    try:
        with open(path, 'rb') as f:
            head = f.read(32)
            if head[:4] == b'Z3DS':
                import zstandard
                under = head[4:8].decode('ascii', 'replace')
                hs, ms = struct.unpack_from('<HI', head, 10)
                usize = struct.unpack_from('<Q', head, 24)[0]
                f.seek(hs + ms)
                data = zstandard.ZstdDecompressor().stream_reader(f).read(0x200)
            else:
                f.seek(0)
                data = f.read(0x200)
                under = data[0x100:0x104].decode('ascii', 'replace')
                usize = os.path.getsize(path)
        if under not in ('NCSD', 'NCCH'):
            return None, None
        off = 0x118 if under == 'NCCH' else 0x108
        return '%016x' % struct.unpack_from('<Q', data, off)[0], usize
    except Exception:
        return None, None


def rom_fields(rom, root):
    rel = os.path.relpath(os.path.abspath(rom), os.path.abspath(root)) if root else os.path.basename(rom)
    fields = {'rom': rel, 'rom_sha256': file_hash(rom, 'sha256'), 'rom_sha1': file_hash(rom, 'sha1'),
              'rom_size': os.path.getsize(rom)}
    title_id, usize = rom_ident(rom)
    if title_id:
        fields['rom_title_id'] = title_id
        if usize != fields['rom_size']:
            fields['rom_usize'] = usize
    return fields


def core_fields(core):
    info = {}
    build = os.path.join(os.path.dirname(os.path.abspath(core)), 'build.json') if core else ''
    if build and os.path.exists(build):
        b = json.load(open(build))
        info = {k: b[k] for k in ('sha', 'ref', 'date', 'patches_applied') if k in b}
    if core and os.path.exists(core):
        info['sha256'] = file_hash(core, 'sha256')
    return info


def write(title, rom, root, w, d, seconds, core=None, frames=7200, every=300, probes=3):
    sha = lambda p: file_hash(p, 'sha256')
    read = lambda p, default: open(p).read() if os.path.exists(p) else default
    explore = read(os.path.join(w, 'explore.txt'), '').strip()
    sel = json.loads(read(os.path.join(w, 'selection.json'), '{"picks": [], "alternates": [], "candidates": []}'))
    by_frame = {c['frame']: c for c in sel['picks'] + sel.get('alternates', [])}
    tried, states = [], []
    for line in read(os.path.join(w, 'golden.txt'), '').splitlines():
        m = re.match(r'(\d+) (exact|masked|unstable) (\S+) ([0-9.]+)$', line.strip())
        if not m:
            continue
        h, status, diff, fraction = int(m[1]), m[2], m[3], float(m[4])
        tried.append({'frame': h, 'result': status, 'differing_pixels': diff, 'fraction': fraction})
        if status == 'unstable':
            continue
        pics = {}
        for name in sorted(os.listdir(os.path.join(d, 'pics'))):
            mm = re.match(rf'{h}_(\w+)_(\d+)\.png$', name)
            if mm:
                pics[f'{mm[1]}/{mm[2]}'] = sha(os.path.join(d, 'pics', name))
        c = by_frame.get(h, {})
        states.append({'frame': h, 'state': f'states/{h}.state', 'state_sha256': sha(os.path.join(d, 'states', f'{h}.state')),
                       'result': status, 'masked_fraction': fraction, 'score': c.get('score'), 'configs': c.get('configs'),
                       'features': c.get('tokens', []), 'sig': f'sig_{h}.log', 'pictures': pics})
    keys = read(os.path.join(w, 'keys.txt'), '').split()
    keycheck = read(os.path.join(w, 'keycheck.txt'), '').strip() or None
    crashes = [l for l in read(os.path.join(w, 'keys.txt.choices'), '').splitlines() if 'crashed' in l]
    for st in states:
        st['keys'] = sum(1 for k in keys if int(k.split(':')[0]) < st['frame'])
    status = 'ok' if states else ('no usable state' if not sel['picks'] else 'not repeatable')
    manifest = {'title': title, **rom_fields(rom, root), 'core': core_fields(core),
                'explore': {'frames': frames, 'every': every, 'probes': probes, 'window': 40, 'run': explore,
                            'seconds': seconds, 'hint': 'hint.keys' if os.path.exists(os.path.join(d, 'hint.keys')) else None,
                            'method': f'branching: at each hold from 600 to {frames} the state is kept, {probes} input '
                                      'patterns (confirm and random ones) are each played from it up to the next hold, '
                                      'and the one that reached the most new pipeline configurations and features is '
                                      'played; with hint.keys, its keys are played first and the branching starts at '
                                      'the hold after them',
                            'features_covered': len(sel.get('covered', [])), 'configs_covered': sel.get('covered_configs'),
                            'candidates': sel['candidates']},
                'input': {'keys': 'keys.txt', 'choices': 'keys.txt.choices', 'count': len(keys),
                          'play': 'the game starts fresh with AZAHAR_KEYS set to the lines of keys.txt joined by commas, '
                                  f'AZAHAR_EXPLORE="0,120,{frames},0" and AZAHAR_HOLDS at 600, {600 + every}, ... up to '
                                  'the state: each hold is a save and load of the state, as in the exploration; the '
                                  'state of a hold is the golden',
                          'goldens_from_keys': keycheck, 'crashes': crashes},
                'play': 'the game starts fresh, the frame script (AZAHAR_RELOAD) loads the state at frame 30, pictures '
                        'are taken at frames 40 and 70 (named 10 and 40)',
                'configs': {'x1a': 'resolution 1x', 'x1b': 'resolution 1x, played again', 'x2': 'resolution 2x',
                            'msaa4': 'resolution 1x, MSAA x4', 'mask': 'pixels that differ between plays at 1x'},
                'tried': tried, 'states': states, 'status': status}
    json.dump(manifest, open(os.path.join(d, 'manifest.json'), 'w'), indent=1)
    masked = sum(1 for s in states if s['result'] == 'masked')
    line = (f"{status}: {len(states)} states ({masked} masked), {len(tried)} tried, {len(sel.get('covered', []))} "
            f"features, {sel.get('covered_configs')} configurations, {seconds} s"
            + (f', {keycheck}' if keycheck else '') + (', crashed' if crashes else ''))
    open(os.path.join(d, 'status.txt'), 'w').write(line + '\n')
    return line


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('title')
    ap.add_argument('rom')
    ap.add_argument('root')
    ap.add_argument('work')
    ap.add_argument('dest')
    ap.add_argument('seconds', type=int)
    ap.add_argument('--core', default=os.environ.get('ESPORGA_CORE'))
    a = ap.parse_args()
    print(write(a.title, a.rom, a.root, a.work, a.dest, a.seconds, a.core))


if __name__ == '__main__':
    main()
