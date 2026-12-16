# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Test builds only: AZAHAR_MSAA=<n> sets the anti-aliasing method (1 x2, 2 x4, 3 x8, 4 x16) after the core options are read.
Builds before the anti-aliasing setting are left as they are."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

if 'AntiAliasingMethod' not in open('src/common/settings.h').read():
    print('msaa env: no anti-aliasing setting in this build')
    raise SystemExit(0)
p = 'src/citra_libretro/citra_libretro.cpp'
s = open(p).read()
a = '    LibRetro::ParseCoreOptions();\n'
i = s.index(a) + len(a)
s = s[:i] + '''    if (const char* msaa = std::getenv("AZAHAR_MSAA")) {
        Settings::values.antialiasing = static_cast<Settings::AntiAliasingMethod>(std::atoi(msaa));
    }
''' + s[i:]
open(p, 'w').write(s)
print('msaa env patched')
