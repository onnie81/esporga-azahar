# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Golden build only, after p_az_frames.py: with AZAHAR_FIXED_CLOCK the CPU tick counter also starts at a fixed value."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/citra_libretro.cpp'
s = open(p).read()
a = '''        Settings::values.init_clock = Settings::InitClock::FixedTime;
        Settings::values.deterministic_async_operations = true;
'''
assert s.count(a) == 1, s.count(a)
s = s.replace(a, a + '''        Settings::values.init_ticks_type = Settings::InitTicks::Fixed;
        Settings::values.init_ticks_override = 0;
''')
open(p, 'w').write(s)
print('patched ticks')
