# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Harness only, run in the tree: AZAHAR_ASYNC_SHADERS 0/1/2 (stall, skip, interpreter) and AZAHAR_FRAGMENT_INTERPRETER
0/1 set the shader modes of the libretro core, for trees that have the interpreter settings."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/core_settings.cpp'
s = open(p).read()
settings = open('src/common/settings.h').read()
if 'async_shader_interpreter' not in settings:
    print('no interpreter settings, left as is')
    raise SystemExit(0)
anchor = '''    ParseStorageOptions();
    ParseInputOptions();
}'''
assert s.count(anchor) == 1, 'anchor'
s = s.replace(anchor, '''    ParseStorageOptions();
    ParseInputOptions();
    if (const char* m = std::getenv("AZAHAR_ASYNC_SHADERS")) {
        Settings::values.async_shader_compilation = m[0] == '1';
        Settings::values.async_shader_interpreter = m[0] == '2';
    }
    if (const char* f = std::getenv("AZAHAR_FRAGMENT_INTERPRETER")) {
        Settings::values.async_fragment_interpreter = f[0] == '1';
    }
}''')
if '#include <cstdlib>' not in s:
    s = '#include <cstdlib>\n' + s
open(p, 'w').write(s)
print('patched shader env')
