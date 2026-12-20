# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Plays games on from golden states that show a menu, a name to enter or a cutscene, until they are in play. Each step
plays up to 17 inputs for 300 frames from the state of the step before, all at once, reads the screens they end on
(screen.py) and keeps the input that got furthest: in play, off the screen it started on, on a screen not seen before.
Keyboards are finished with a letter and OK, questions are answered with the word that goes on, and No when Yes leads
back to a menu or into wireless settings. A game is in play after two steps in a row end in play; the play state is the
state the last of them started from, and the input of that step its keys.
The runs only explore, so they can use any Vulkan device; the CPU one (lavapipe) runs many at once. keep_play.py takes
the pictures of the play states on the device of the goldens.
usage: play.py --core <so> --runner <bin> --roms <dir> --goldens <dir> <list: slug frame> <out dir>"""
import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import threading
import time

import numpy as np
from PIL import Image

import screen

LOAD_AT = 30
LENGTH = 300
END = LOAD_AT + LENGTH
SHOTS = (120, 210, 270, END)
A, START, UP, DOWN, LEFT = 8, 3, 4, 5, 6
ENV = {'AZAHAR_FIXED_CLOCK': '1', 'AZAHAR_NO_BAR': '1', 'AZAHAR_MSAA': '0', 'AZAHAR_ASYNC_SHADERS': '0',
       'AZAHAR_FRAGMENT_INTERPRETER': '0', 'AZAHAR_PRESENT_WAIT': '1', 'LP_NUM_THREADS': '1',
       'MESA_SHADER_CACHE_DISABLE': '1', '__GL_SHADER_DISK_CACHE': '0'}
LOG = threading.Lock()


def say(*a):
    with LOG:
        print(time.strftime('%H:%M:%S'), *a, flush=True)


def press(b, f, n=4):
    return f'{f}:{b}*{n}'


def every(b, f0, f1, step, n=4):
    return ','.join(press(b, f, n) for f in range(f0, f1 + 1, step))


def tap(x, y, f, n=8):
    return f'{f}:t{round(((x + 0.5) / 400 * 2 - 1) * 32767)}/{round(((y + 0.5) / 480 * 2 - 1) * 32767)}*{n}'


def keys(*parts):
    ks = [k for p in parts if p for k in p.split(',') if k]
    return ','.join(sorted(ks, key=lambda k: int(k.split(':')[0])))


def candidates(ws):
    ch = screen.choices(ws)
    bottom = [w for w in ch if w['y'] >= 240 and 40 <= w['x'] <= 360]
    c = [('a', every(A, 40, 320, 30)), ('a once', press(A, 40)), ('start once', press(START, 40)),
         ('start a', keys(press(START, 40), every(A, 100, 320, 30))), ('start a1', keys(press(START, 40), press(A, 80))),
         ('move', keys('40:a0/-32767*280', every(A, 60, 320, 60))), ('hold start', press(START, 40, 120))]
    if screen.keyboard(ws):
        letters = [w for w in ws if w['y'] >= 260 and len(w['text']) == 1 and w['text'].isalpha()]
        oks = [w for w in ch if screen.norm(w['text']).split(' ')[0] in screen.GO_KB]
        lt = tap(letters[0]['x'], letters[0]['y'], 40) if letters else ''
        c.append(('kb ok', keys(lt, tap(oks[0]['x'], oks[0]['y'], 90) if oks else press(START, 90))))
        c.append(('kb start', keys(lt, press(START, 90))))
    for w in bottom[:3]:
        c.append((f"tap {w['text'][:20]}", tap(w['x'], w['y'], 40)))
    for w in screen.others(ws)[:2]:
        c.append((f"tap {w['text'][:20]}", tap(w['x'], w['y'], 40)))
    c += [('down a', keys(press(DOWN, 40), press(A, 70))), ('left a', keys(press(LEFT, 40), press(A, 70))),
          ('up a', keys(press(UP, 40), press(A, 70))), ('touch', ','.join(tap(200, 360, f) for f in range(40, 321, 40))),
          ('touch corner', tap(330, 455, 40))]
    if not screen.words_of(ws):
        c = [x for x in c if x[0] in ('a', 'a once', 'start a', 'start a1', 'move', 'hold start', 'touch', 'touch corner')]
    seen, out = set(), []
    for name, k in c:
        if k not in seen:
            seen.add(k)
            out.append((name, k))
    return out[:17]


def changed(a, b):
    x = np.asarray(Image.open(a).convert('RGB')).astype(int)
    y = np.asarray(Image.open(b).convert('RGB')).astype(int)
    return float((np.abs(x - y).max(axis=2) > 8).mean())


def draws(sig):
    v = []
    for line in open(sig, errors='replace'):
        p = dict(x.split('=', 1) for x in line.split()[1:] if '=' in x)
        if int(p.get('frame', 0)) > 180:
            v.append(int(p.get('draws', 0)))
    return round(sum(v) / len(v), 1) if v else 0


def judge(d, start_png, start_ws, history, ws):
    png = f'{d}/{END}.png'
    kb = screen.keyboard(ws)
    dr = draws(f'{d}/sig.log') if os.path.exists(f'{d}/sig.log') else 0
    motion = changed(f'{d}/270.png', png)
    a, b = screen.words_of(start_ws), screen.words_of(ws)
    moved = changed(start_png, png)
    same_text = (len(a) >= 2 and len(a & b) / len(a | b) >= 0.7) or (bool(a) and a == b)
    same = moved < 0.02 or same_text
    still = moved < 0.005 or same_text
    novelty = min([changed(h, png) for h in history] or [1.0])
    menu = bool(screen.choices(ws)) or len(b) >= 4 or screen.menu_text(ws) or screen.word_count(ws) >= 8
    pause = screen.paused(ws)
    play = not kb and not menu and not pause and not still and dr >= 20 and motion > 0.005
    near = not kb and not menu and not pause and dr >= 20 and len(b) <= 1
    score = (3 if play else 1.5 if near else 0) + min(novelty, 0.3) / 0.3 - (2 if same else 0) - (1.5 if kb else 0) \
        - (1 if menu else 0) - (3 if pause else 0) + min(dr, 150) / 150
    return {'play': play, 'kb': kb, 'draws': dr, 'motion': round(motion, 3), 'novelty': round(novelty, 3), 'same': same,
            'menu': menu, 'pause': pause, 'text': screen.summary(ws)['text'][:120], 'score': round(score, 2)}


class Player:
    def __init__(self, args):
        self.args = args
        self.lanes = threading.Semaphore(args.lanes)
        self.ocr = cf.ProcessPoolExecutor(args.ocr)

    def run(self, d, rom, state, saves, k, shaders):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(f'{d}/st')
        h = os.path.join(self.args.scratch, f'play-{os.getpid()}-{abs(hash(d))}')
        shutil.rmtree(h, ignore_errors=True)
        os.makedirs(f'{h}/system')
        os.makedirs(f'{h}/saves/Azahar/cheats')
        os.makedirs(shaders, exist_ok=True)
        for s in ('sdmc', 'nand', 'sysdata'):
            if os.path.isdir(f'{saves}/{s}'):
                shutil.copytree(f'{saves}/{s}', f'{h}/saves/Azahar/{s}')
            else:
                os.makedirs(f'{h}/saves/Azahar/{s}')
        os.symlink(shaders, f'{h}/saves/Azahar/shaders')
        env = dict(os.environ, **ENV, AZAHAR_RELOAD=f'{LOAD_AT}:{state}', AZAHAR_KEYS=k, AZAHAR_HOLDS=str(END),
                   AZAHAR_STATE_DIR=f'{d}/st', AZAHAR_SIG_LOG=f'{d}/sig.log')
        if self.args.icd:
            env['VK_ICD_FILENAMES'] = self.args.icd
        cmd = [self.args.runner, '--core', self.args.core, '--rom', rom, '--system', f'{h}/system', '--saves',
               f'{h}/saves', '--frames', str(END + 2)]
        for f in SHOTS:
            cmd += ['--shot', f'{f}:{d}/{f}.png']
        with self.lanes:
            try:
                subprocess.run(cmd, env=env, stdout=open(f'{d}/run.log', 'wb'), stderr=subprocess.STDOUT, timeout=600)
            except subprocess.TimeoutExpired:
                pass
        for s in ('sdmc', 'nand', 'sysdata'):
            if os.path.isdir(f'{h}/saves/Azahar/{s}'):
                shutil.copytree(f'{h}/saves/Azahar/{s}', f'{d}/saves/{s}')
        shutil.rmtree(h, ignore_errors=True)
        return os.path.exists(f'{d}/st/{END}.state') and os.path.exists(f'{d}/{END}.png')

    def game(self, slug, frame):
        gd = os.path.join(self.args.goldens, slug)
        od = os.path.join(self.args.out, f'{slug}_{frame}')
        os.makedirs(od, exist_ok=True)
        if os.path.exists(f'{od}/result.json'):
            return
        rom = os.path.join(self.args.roms, json.load(open(f'{gd}/manifest.json'))['rom'])
        state, saves = f'{gd}/states/{frame}.state', f'{gd}/states/saves'
        start_png = f'{gd}/pics/{frame}_x1a_10.png'
        ws = self.ocr.submit(screen.words, start_png).result()
        history, chain, streak = [start_png], [], 0
        if os.path.exists(f'{od}/chain.json'):
            chain = json.load(open(f'{od}/chain.json'))
            for c in chain:
                kept = [p for p in sorted(os.listdir(od)) if p.startswith(f"s{c['step']:02d}_")
                        and os.path.exists(f'{od}/{p}/st/{END}.state')]
                if not kept:
                    chain = chain[:c['step']]
                    break
                d = f'{od}/{kept[0]}'
                state, saves = f'{d}/st/{END}.state', f'{d}/saves'
                history.append(f'{d}/{END}.png')
                streak = streak + 1 if c['play'] else 0
            if chain:
                ws = self.ocr.submit(screen.words, history[-1]).result()
        for n in range(len(chain), self.args.steps):
            cs = candidates(ws)
            with cf.ThreadPoolExecutor(len(cs)) as ex:
                ok = list(ex.map(lambda i: self.run(f'{od}/s{n:02d}_{i}', rom, state, saves, cs[i][1],
                                                    f'{od}/shaders/{i}'), range(len(cs))))
            got = [i for i in range(len(cs)) if ok[i]]
            if not got:
                say(slug, frame, f'step {n}: every run failed')
                break
            wss = dict(zip(got, self.ocr.map(screen.words, [f'{od}/s{n:02d}_{i}/{END}.png' for i in got])))
            js = {i: judge(f'{od}/s{n:02d}_{i}', history[-1], ws, history, wss[i]) for i in got}
            best = max(got, key=lambda i: js[i]['score'])
            b, d = js[best], f'{od}/s{n:02d}_{best}'
            for i in range(len(cs)):
                if i != best:
                    shutil.rmtree(f'{od}/s{n:02d}_{i}/st', ignore_errors=True)
                    shutil.rmtree(f'{od}/s{n:02d}_{i}/saves', ignore_errors=True)
            chain.append({'step': n, 'input': cs[best][0], 'keys': cs[best][1], 'take': END, **b,
                          'tried': {cs[i][0]: js[i]['score'] for i in got}})
            json.dump(chain, open(f'{od}/chain.json', 'w'), indent=1)
            say(slug, frame, f"step {n}: {cs[best][0]:14s} play={b['play']} draws={b['draws']} | {b['text'][:60]}")
            streak = streak + 1 if b['play'] else 0
            if streak >= 2:
                json.dump({'game': slug, 'frame': int(frame), 'steps': n + 1, 'state': state, 'saves': saves,
                           'keys': cs[best][1], 'end': d}, open(f'{od}/result.json', 'w'), indent=1)
                say(slug, frame, f'in play after {n + 1} steps')
                return
            state, saves, ws = f'{d}/st/{END}.state', f'{d}/saves', wss[best]
            history.append(f'{d}/{END}.png')
        json.dump({'game': slug, 'frame': int(frame), 'steps': len(chain), 'state': state, 'saves': saves,
                   'reached': False}, open(f'{od}/result.json', 'w'), indent=1)
        say(slug, frame, 'not in play after the last step')


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('list', help='lines of "<slug> <frame>": golden states to play on from')
    p.add_argument('out', help='work directory; a run stopped part way goes on from where it was')
    p.add_argument('--runner', default=os.environ.get('ESPORGA_RUNNER', 'esporga_runner'))
    p.add_argument('--core', default=os.environ.get('ESPORGA_CORE'), help='a harness core')
    p.add_argument('--roms', default=os.environ.get('ESPORGA_ROMS'))
    p.add_argument('--goldens', default=os.environ.get('ESPORGA_GOLDENS'))
    p.add_argument('--steps', type=int, default=18)
    p.add_argument('--lanes', type=int, default=max(1, (os.cpu_count() or 2) // 2), help='runs at once')
    p.add_argument('--ocr', type=int, default=10, help='screen readers at once')
    p.add_argument('--icd', default='/usr/share/vulkan/icd.d/lvp_icd.json',
                   help='Vulkan ICD for the runs (VK_ICD_FILENAMES); empty for the default device')
    p.add_argument('--scratch', default='/dev/shm' if os.path.isdir('/dev/shm') else None)
    args = p.parse_args()
    args.scratch = args.scratch or args.out
    items = [line.split()[:2] for line in open(args.list) if line.strip()]
    player = Player(args)
    with cf.ThreadPoolExecutor(len(items)) as ex:
        for f in [ex.submit(player.game, g, fr) for g, fr in items]:
            f.result()


if __name__ == '__main__':
    main()
