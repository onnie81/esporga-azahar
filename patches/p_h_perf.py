# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Harness only, after p_g_crash.py: with AZAHAR_PERF_LOG the time each frame takes in retro_run, one line per frame:
"<frame> <microseconds>"."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/citra_libretro.cpp'
s = open(p).read()
a = '''    while (!emu_instance->emu_window->HasSubmittedFrame()) {'''
assert s.count(a) == 1
s = s.replace(a, '''    static std::FILE* perf_log = [] {
        const char* path = std::getenv("AZAHAR_PERF_LOG");
        return path ? std::fopen(path, "w") : nullptr;
    }();
    static unsigned long long perf_frame = 0;
    const auto perf_start = std::chrono::steady_clock::now();
    ++perf_frame;
''' + a)
a = '''                LibRetro::ScriptCrashed();
                break;
            }
        }
    }
}
'''
assert s.count(a) == 1
s = s.replace(a, '''                LibRetro::ScriptCrashed();
                break;
            }
        }
    }
    if (perf_log) {
        std::fprintf(perf_log, "%llu %lld\\n", perf_frame,
                     static_cast<long long>(std::chrono::duration_cast<std::chrono::microseconds>(
                                                std::chrono::steady_clock::now() - perf_start)
                                                .count()));
        if (perf_frame % 60 == 0) {
            std::fflush(perf_log);
        }
    }
}
''')
for inc in ('#include <chrono>', '#include <cstdio>', '#include <cstdlib>'):
    if inc not in s:
        s = inc + '\n' + s
open(p, 'w').write(s)
print('patched perf')
