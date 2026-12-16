# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Golden build only, after p_az_frames.py: the frame script also touches the bottom screen and moves the circle pad.
AZAHAR_KEYS items "frame:t<x>/<y>*frames" (pointer, -32767..32767 over the whole output) and "frame:a<x>/<y>*frames"."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

R = 'src/citra_libretro/'
p = R + 'environment.cpp'
s = open(p).read()

def rep(a, b):
    global s
    assert s.count(a) == 1, (a[:60], s.count(a))
    s = s.replace(a, b)

rep('''struct ScriptKey {
    u64 from;
    u64 to;
    unsigned id;
};''', '''struct ScriptKey {
    u64 from;
    u64 to;
    unsigned id;
    int kind = 0;
    int x = 0;
    int y = 0;
};''')
rep('''                unsigned id = 0;
                if (std::sscanf(item.c_str(), "%llu:%u*%llu", &at, &id, &length) >= 2) {
                    keys.push_back({at, at + length, id});
                }''', '''                unsigned id = 0;
                int x = 0, y = 0;
                char kind = 0;
                if (std::sscanf(item.c_str(), "%llu:%c%d/%d*%llu", &at, &kind, &x, &y, &length) >=
                        4 &&
                    (kind == 't' || kind == 'a')) {
                    keys.push_back({at, at + length, 0, kind == 't' ? 1 : 2, x, y});
                } else if (std::sscanf(item.c_str(), "%llu:%u*%llu", &at, &id, &length) >= 2) {
                    keys.push_back({at, at + length, id});
                }''')
rep('''            if (key.id == id && script.frame >= key.from && script.frame < key.to) {
                return 1;
            }
        }
    }
''', '''            if (key.kind == 0 && key.id == id && script.frame >= key.from &&
                script.frame < key.to) {
                return 1;
            }
        }
    }
    if (port == 0 && (device == RETRO_DEVICE_POINTER || device == RETRO_DEVICE_ANALOG)) {
        const Script& script = GetScript();
        for (const ScriptKey& key : script.keys) {
            if (script.frame < key.from || script.frame >= key.to) {
                continue;
            }
            if (device == RETRO_DEVICE_POINTER && key.kind == 1) {
                return id == RETRO_DEVICE_ID_POINTER_PRESSED ? 1
                       : id == RETRO_DEVICE_ID_POINTER_X     ? static_cast<int16_t>(key.x)
                       : id == RETRO_DEVICE_ID_POINTER_Y     ? static_cast<int16_t>(key.y)
                                                             : 0;
            }
            if (device == RETRO_DEVICE_ANALOG && key.kind == 2 &&
                index == RETRO_DEVICE_INDEX_ANALOG_LEFT) {
                return static_cast<int16_t>(id == RETRO_DEVICE_ID_ANALOG_X ? key.x : key.y);
            }
        }
    }
''')
rep('''void ScriptBeginFrame() {
    Script& script = GetScript();
    ++script.frame;''', '''void ScriptBeginFrame() {
    Script& script = GetScript();
    ::Vulkan::SigFrame(script.frame);
    ++script.frame;''')
rep('''#include <vector>
''', '''#include <vector>

namespace Vulkan {
void SigFrame(unsigned long long frame);
}
''')
open(p, 'w').write(s)
print('patched touch')
