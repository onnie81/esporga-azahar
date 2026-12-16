# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Harness only, run in the tree: AZAHAR_RENDER_DELAY_US (delay game render thread, us) and AZAHAR_GPU_TIMINGS 0/1
(simulate 3DS GPU timings) set the settings the libretro core has no options for, to match an app setup."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/core_settings.cpp'
s = open(p).read()
anchor = '    ParseInputOptions();\n'
assert s.count(anchor) == 1, 'anchor'
s = s.replace(anchor, anchor + '''    if (const char* d = std::getenv("AZAHAR_RENDER_DELAY_US")) {
        Settings::values.delay_game_render_thread_us = static_cast<u16>(std::strtoul(d, nullptr, 10));
    }
    if (const char* t = std::getenv("AZAHAR_GPU_TIMINGS")) {
        Settings::values.simulate_3ds_gpu_timings = t[0] == '1';
    }
''')
if '#include <cstdlib>' not in s:
    s = '#include <cstdlib>\n' + s
open(p, 'w').write(s)
print('patched app env')
