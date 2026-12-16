# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Measuring build only: a save state written at each hold frame when AZAHAR_STATE_DIR is set."""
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

rep('''    std::string hold_file;
    u64 frame = 0;
''', '''    std::string hold_file;
    std::string state_dir;
    u64 frame = 0;
''')
rep('''        if (const char* env = std::getenv("AZAHAR_HOLD_FILE")) {
            hold_file = env;
        }
''', '''        if (const char* env = std::getenv("AZAHAR_HOLD_FILE")) {
            hold_file = env;
        }
        if (const char* env = std::getenv("AZAHAR_STATE_DIR")) {
            state_dir = env;
        }
''')
rep('''    if (script.hold_file.empty() ||
        std::find(script.holds.begin(), script.holds.end(), script.frame) == script.holds.end()) {
        return;
    }
''', '''    if (std::find(script.holds.begin(), script.holds.end(), script.frame) == script.holds.end()) {
        return;
    }
    if (!script.state_dir.empty()) {
        const std::size_t size = retro_serialize_size();
        std::vector<u8> state(size);
        if (size != 0 && retro_serialize(state.data(), size)) {
            std::ofstream file{script.state_dir + "/" + std::to_string(script.frame) + ".state",
                               std::ios::binary};
            file.write(reinterpret_cast<const char*>(state.data()),
                       static_cast<std::streamsize>(size));
        }
    }
    if (script.hold_file.empty()) {
        return;
    }
''')
open(p, 'w').write(s)
print('patched')
