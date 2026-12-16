# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Golden build only: with deterministic async operations, the emulated delay of file opens and reads no longer subtracts
the host time the operation took, so it does not depend on host load or on what the host file cache holds."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

R = 'src/core/hle/service/fs/'
NOW = 'std::chrono::steady_clock::now() - async_data->pre_timer'
DET = ('(Settings::values.deterministic_async_operations ? std::chrono::steady_clock::duration{} : '
       'std::chrono::steady_clock::now() - async_data->pre_timer)')
for name, count in (('file.cpp', 1), ('fs_user.cpp', 2)):
    s = open(R + name).read()
    assert s.count(NOW) == count, (name, s.count(NOW))
    s = s.replace(NOW, DET)
    if '#include "common/settings.h"' not in s:
        s = s.replace('#include ', '#include "common/settings.h"\n#include ', 1)
    open(R + name, 'w').write(s)
print('patched fsdelay')
