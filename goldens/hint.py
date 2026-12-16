# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Reads a key file, the input to play from boot before the exploration branches, written by hand for games whose
menus the explorer does not get through. One item a line:
    <frame>:<button>[*<frames>]     A B X Y L R ZL ZR START SELECT UP DOWN LEFT RIGHT
    <frame>:touch <x>,<y>[*<frames>] a point of the 320x240 bottom screen
    <frame>:stick up|down|left|right[*<frames>]
    explore on|off                  off: play the keys only, no branching
    frames <n>                      length of the run (default 7200)
"#" starts a comment. Prints the frame script input, one "name value" line each: keys (AZAHAR_KEYS), start (first
hold the explorer may branch at; 0 with explore off), frames, explore.
usage: hint.py <key file> [every (300)] [first hold (600)]"""
import re
import sys

NAMES = {'B': 0, 'Y': 1, 'SELECT': 2, 'START': 3, 'UP': 4, 'DOWN': 5, 'LEFT': 6, 'RIGHT': 7, 'A': 8, 'X': 9, 'L': 10,
         'R': 11, 'ZL': 12, 'ZR': 13}
STICK = {'UP': (0, -32767), 'DOWN': (0, 32767), 'LEFT': (-32767, 0), 'RIGHT': (32767, 0)}
TOP_W, H, BOTTOM_X = 400, 480, 40


class HintError(Exception):
    pass


def pointer(px, py):
    x = (BOTTOM_X + px + 0.5) / TOP_W * 2 - 1
    y = (240 + py + 0.5) / H * 2 - 1
    return round(x * 32767), round(y * 32767)


def read(path, every=300, first=600):
    keys, frames, explore, end = [], 7200, True, 0
    for n, raw in enumerate(open(path), 1):
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        words = line.split()
        if words[0].lower() == 'explore' and len(words) == 2 and words[1].lower() in ('on', 'off'):
            explore = words[1].lower() == 'on'
            continue
        if words[0].lower() == 'frames' and len(words) == 2 and words[1].isdigit():
            frames = int(words[1])
            continue
        m = re.fullmatch(r'(\d+)\s*:\s*(.+?)(?:\s*\*\s*(\d+))?', line)
        if not m:
            raise HintError(f'{path}:{n}: expected <frame>:<button>[*frames], explore on|off or frames <n>: {raw.strip()}')
        at, what, length = int(m[1]), m[2].strip(), int(m[3] or 8)
        u = what.upper()
        if what.isdigit() and int(what) <= 13:
            item = f'{at}:{what}*{length}'
        elif u in NAMES:
            item = f'{at}:{NAMES[u]}*{length}'
        elif re.fullmatch(r'[ta]-?\d+/-?\d+', what):
            item = f'{at}:{what}*{length}'
        elif (t := re.fullmatch(r'touch\s+(\d+)\s*,\s*(\d+)', what, re.I)) and int(t[1]) < 320 and int(t[2]) < 240:
            x, y = pointer(int(t[1]), int(t[2]))
            item = f'{at}:t{x}/{y}*{length}'
        elif (t := re.fullmatch(r'stick\s+(\w+)', what, re.I)) and t[1].upper() in STICK:
            x, y = STICK[t[1].upper()]
            item = f'{at}:a{x}/{y}*{length}'
        else:
            raise HintError(f'{path}:{n}: unknown input "{what}" (A B X Y L R ZL ZR START SELECT UP DOWN LEFT RIGHT, '
                            f'touch <x>,<y> on the bottom screen, stick up|down|left|right, or tX/Y aX/Y)')
        keys.append(item)
        end = max(end, at + length)
    start = 0
    if explore:
        start = first
        while start < end:
            start += every
    return {'keys': ','.join(keys), 'start': start, 'frames': frames, 'explore': explore}


if __name__ == '__main__':
    try:
        h = read(sys.argv[1], *(int(a) for a in sys.argv[2:4]))
    except HintError as e:
        sys.exit(print(e, file=sys.stderr) or 1)
    print('keys', h['keys'])
    print('start', h['start'])
    print('frames', h['frames'])
    print('explore', 'on' if h['explore'] else 'off')
