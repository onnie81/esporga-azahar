# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""What a 3DS picture (400x480, top screen over bottom) shows: its text with places, whether it holds a
keyboard, and the words a player would press to go on."""
import difflib, re
import numpy as np
from PIL import Image

_ocr = None


def ocr():
    global _ocr
    if _ocr is None:
        import onnxruntime
        onnxruntime.set_default_logger_severity(3)
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
    return _ocr


def words(png):
    im = Image.open(png).convert('RGB')
    res, _ = ocr()(np.asarray(im.resize((im.width * 3, im.height * 3), Image.LANCZOS)))
    out = []
    for box, text, conf in res or []:
        xs = [p[0] / 3 for p in box]; ys = [p[1] / 3 for p in box]
        out.append({'text': text.strip(), 'conf': round(float(conf), 2), 'x': round(sum(xs) / 4), 'y': round(sum(ys) / 4),
                    'w': round(max(xs) - min(xs)), 'h': round(max(ys) - min(ys))})
    return [w for w in out if w['conf'] >= 0.5 and w['text']]


def keyboard(ws):
    keys = [w for w in ws if len(w['text']) == 1 or (len(w['text']) <= 5 and ' ' in w['text'])]
    rows = {round(w['y'] / 12) for w in keys}
    return len(keys) >= 10 and len(rows) >= 3


PAUSE = ['paused', 'pause', 'resume', 'restart']


def paused(ws):
    return any(any(p in norm(w['text']).split() for p in PAUSE) for w in ws)


def like(t, g):
    return bool(re.search(r'\b' + re.escape(g) + r'\b', t)) or (' ' not in t and len(t) >= 4 and
                                                                difflib.SequenceMatcher(None, t, g).ratio() >= 0.8)


GO_KB = ['ok', 'done', 'end', 'enter', 'confirm', 'decide', 'accept', 'finish']
GO = ['new game', 'start', 'begin', 'continue', 'next', 'yes', 'play', 'skip', 'default', 'confirm', 'ok', 'story',
      'adventure', 'campaign', 'career', 'arcade', 'single', '1 player', 'quick', 'go', 'tap', 'touch', 'ready', 'agree',
      'english', 'accept', 'proceed', 'nuevo', 'nueva', 'nouveau', 'nouvelle', 'nuovo', 'neu', 'jugar', 'jouer',
      'continuar', 'continuer', 'aceptar', 'si', 'oui', 'siguiente', 'suivant']
AVOID = ['option', 'setting', 'delete', 'erase', 'credit', 'help', 'manual', 'extra', 'gallery', 'back', 'cancel', 'quit',
         'exit', 'online', 'wireless', 'streetpass', 'download', 'shop', 'record', 'sound', 'title', 'main menu', 'rotate',
         'symbol', 'phone', 'abc', 'tutorial', 'controls', 'how to']
RETREAT = ['main menu', 'quit', 'return to the title', 'return to title', 'overwrite', 'delete', 'erase', 'give up',
           'streetpass', 'spotpass', 'notification', 'share information', 'wireless', 'online', 'internet']
MENU = ['press', 'start', 'begin', 'touch the', 'tap the', 'new game', 'continue', 'load', 'save', 'select', 'streetpass',
        'spotpass', 'notification', 'option', 'settings', 'language', 'profile', 'yes', 'cancel']


def norm(t):
    return re.sub(r'[^a-z0-9 ]+', '', t.lower()).strip()


def choices(ws):
    """Words to press, best first: (word, rank). On a question that leads back (to the main menu, quitting), No goes on."""
    alltext = ' '.join(norm(w['text']) for w in ws)
    retreat = any(r in alltext for r in RETREAT) and re.search(r'\byes\b', alltext) and re.search(r'\bno\b', alltext)
    kb = keyboard(ws)
    out = []
    for w in ws:
        t = norm(w['text'])
        if not t or len(t) == 1 or len(t.split()) > 3:
            continue
        if retreat and t in ('no', 'cancel'):
            out.append((w, 0)); continue
        if retreat and t == 'yes':
            continue
        if kb and any(t == k or t.startswith(k + ' ') for k in GO_KB):
            out.append((w, 1)); continue
        if any(a in t for a in AVOID):
            continue
        for i, g in enumerate(GO):
            if like(t, g):
                out.append((w, 2 + i)); break
    out.sort(key=lambda x: (x[1], -x[0]['y']))
    return [w for w, _ in out]


def menu_text(ws):
    return any(m.replace(' ', '') in norm(w['text']).replace(' ', '') for w in ws for m in MENU)


def words_of(ws):
    return {norm(w['text']) for w in ws if len(norm(w['text'])) > 2}


def word_count(ws):
    return sum(len(norm(w['text']).split()) for w in ws)


def others(ws):
    """Words of the bottom screen that are neither in choices() nor to avoid, top to bottom: buttons with names of their own."""
    picked = {id(w) for w in choices(ws)}
    out = []
    for w in ws:
        t = norm(w['text'])
        if id(w) in picked or w['y'] < 240 or not (40 <= w['x'] <= 360) or len(t) < 2 or len(t.split()) > 3:
            continue
        if any(a in t for a in AVOID) or t in ('no', 'cancel'):
            continue
        out.append(w)
    return sorted(out, key=lambda w: (w['y'], w['x']))


def summary(ws):
    return {'n': len(ws), 'keyboard': keyboard(ws), 'text': ' | '.join(w['text'] for w in ws)[:300]}
