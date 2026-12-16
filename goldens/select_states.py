# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Chooses 1-3 save states of an exploration run that together cover the most of the PICA pipeline.
A state at frame h is judged by the features of frames h to h+40, the frames a test plays from it, and by the
pipeline configurations (distinct fragment configurations and fixed state) those frames draw with. Pictures that are
flat and frames that hardly draw are left out. Features are weighted by how much of the pipeline they exercise; each
configuration not covered yet counts half a point. Up to three alternates follow, for states that do not repeat.
usage: select_states.py <work dir>   writes <work dir>/selection.json"""
import json, os, re, sys
import numpy as np
from PIL import Image

W = sys.argv[1]
WINDOW, MAX_PICKS, KEY_WEIGHT, ALTERNATES = 40, 3, 0.5, 3
RARE = ('gs:', 'wbuffer', 'shadow:', 'light:shadow', 'light:bump=', 'light:lut=', 'proctex', 'fog:', 'stencil:',
        'tev:buffer', 'vs:cpu', 'op:texcopy', 'cmask:')
COMMON = ('light:', 'tex', 'blend:', 'atest:', 'tev:cop=', 'tev:aop=', 'tev:src=', 'scissor:', 'depth:')


def weight(t):
    if t == 'logic:3' or t == 'tex0:type=0':
        return 1
    if t.startswith('logic:') or t.startswith('tex0:type='):
        return 3
    if t.startswith(RARE):
        return 3
    if t.startswith(COMMON):
        return 2
    return 1


frames = {}
for line in open(os.path.join(W, 'sig.log'), errors='ignore'):
    r = re.match(r'rewind frame=(\d+)$', line.rstrip('\n'))
    if r:
        frames = {f: v for f, v in frames.items() if f < int(r[1])}
        continue
    m = re.match(r'sig frame=(\d+) draws=(\d+) cpu=(\d+) keys=(\d+) t=(\S*)(?: k=(\S*))?$', line.rstrip('\n'))
    if m:
        frames[int(m[1])] = (int(m[2]), set(t for t in m[5].split(';') if t), set(k for k in (m[6] or '').split(',') if k))

candidates = []
for name in os.listdir(os.path.join(W, 'states')):
    if not name.endswith('.state'):
        continue
    h = int(name[:-6])
    window = [frames[f] for f in range(h, h + WINDOW + 1) if f in frames]
    reason = None
    if len(window) < WINDOW // 2:
        reason = 'no features logged'
    draws = sum(d for d, _, _ in window) / max(len(window), 1)
    tokens = set().union(*(t for _, t, _ in window)) if window else set()
    keys = set().union(*(k for _, _, k in window)) if window else set()
    pic = os.path.join(W, 'pics', f'{h}.png')
    flat = None
    if os.path.exists(pic):
        g = np.asarray(Image.open(pic).convert('L')).astype(float)
        flat = float(g.std())
    if reason is None and draws < 1:
        reason = f'{draws:.0f} draws per frame'
    if reason is None and (flat is None or flat < 6):
        reason = 'flat picture' if flat is not None else 'no picture'
    candidates.append({'frame': h, 'draws': round(draws, 1), 'picture_std': None if flat is None else round(flat, 1),
                       'tokens': sorted(tokens), 'keys': sorted(keys), 'configs': len(keys),
                       'score': sum(weight(t) for t in tokens) + KEY_WEIGHT * len(keys), 'excluded': reason})

usable = [c for c in candidates if not c['excluded']]
picks, covered, covered_keys = [], set(), set()
gain = lambda c: sum(weight(t) for t in set(c['tokens']) - covered) + KEY_WEIGHT * len(set(c['keys']) - covered_keys)
while usable and len(picks) < MAX_PICKS:
    best = max(usable, key=lambda c: (gain(c), c['frame']))
    g = gain(best)
    if picks and g < max(4, 0.1 * picks[0]["score"]):
        break
    picks.append(dict(best, gain=g, new_tokens=sorted(set(best['tokens']) - covered)))
    covered |= set(best['tokens'])
    covered_keys |= set(best['keys'])
    usable.remove(best)
alternates = sorted(usable, key=lambda c: (gain(c), c['frame']), reverse=True)[:ALTERNATES]

out = {'picks': [{k: p[k] for k in ('frame', 'score', 'gain', 'draws', 'configs', 'new_tokens', 'tokens')} for p in picks],
       'alternates': [{k: c[k] for k in ('frame', 'score', 'draws', 'configs', 'tokens')} for c in alternates],
       'covered': sorted(covered),
       'covered_configs': len(covered_keys),
       'candidates': [{k: c[k] for k in ('frame', 'score', 'draws', 'configs', 'picture_std', 'excluded')} for c in sorted(candidates, key=lambda c: c['frame'])]}
json.dump(out, open(os.path.join(W, 'selection.json'), 'w'), indent=1)
print('picks', [(p['frame'], p['score'], p['gain']) for p in picks], 'features covered', len(covered), 'configs', len(covered_keys),
      'of candidates', len(candidates), 'usable', len([c for c in candidates if not c['excluded']]))
