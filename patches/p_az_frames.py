# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Frame-comparison build only (applies to upstream libretro files): buttons and holds by emulated frame, fixed clock.
AZAHAR_KEYS "frame:id[*frames],..."  AZAHAR_HOLDS "frame,..." with AZAHAR_HOLD_FILE  AZAHAR_FIXED_CLOCK"""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

R = 'src/citra_libretro/'

def edit(path, pairs):
    s = open(R + path).read()
    for a, b in pairs:
        assert s.count(a) == 1, (path, a[:60], s.count(a))
        s = s.replace(a, b)
    open(R + path, 'w').write(s)

edit('environment.h', [('''/// Returns the current status of a input.
int16_t CheckInput(unsigned port, unsigned device, unsigned index, unsigned id);
''', '''/// Returns the current status of a input.
int16_t CheckInput(unsigned port, unsigned device, unsigned index, unsigned id);

void ScriptBeginFrame();
''')])

edit('environment.cpp', [('''#include <cstring>
''', '''#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>
'''), ('''int16_t CheckInput(unsigned port, unsigned device, unsigned index, unsigned id) {
    return input_state_cb(port, device, index, id);
}
''', '''namespace {
struct ScriptKey {
    u64 from;
    u64 to;
    unsigned id;
};

struct Script {
    std::vector<ScriptKey> keys;
    std::vector<u64> holds;
    std::string hold_file;
    u64 frame = 0;

    Script() {
        if (const char* env = std::getenv("AZAHAR_KEYS")) {
            std::stringstream list{env};
            for (std::string item; std::getline(list, item, ',');) {
                unsigned long long at = 0, length = 8;
                unsigned id = 0;
                if (std::sscanf(item.c_str(), "%llu:%u*%llu", &at, &id, &length) >= 2) {
                    keys.push_back({at, at + length, id});
                }
            }
        }
        if (const char* env = std::getenv("AZAHAR_HOLDS")) {
            std::stringstream list{env};
            for (std::string item; std::getline(list, item, ',');) {
                holds.push_back(std::strtoull(item.c_str(), nullptr, 10));
            }
        }
        if (const char* env = std::getenv("AZAHAR_HOLD_FILE")) {
            hold_file = env;
        }
    }
};

Script& GetScript() {
    static Script script;
    return script;
}
} // namespace

void ScriptBeginFrame() {
    Script& script = GetScript();
    ++script.frame;
    if (script.hold_file.empty() ||
        std::find(script.holds.begin(), script.holds.end(), script.frame) == script.holds.end()) {
        return;
    }
    {
        std::ofstream file{script.hold_file + ".tmp"};
        file << script.frame;
    }
    std::filesystem::rename(script.hold_file + ".tmp", script.hold_file);
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(30);
    while (std::filesystem::exists(script.hold_file) &&
           std::chrono::steady_clock::now() < deadline) {
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
}

int16_t CheckInput(unsigned port, unsigned device, unsigned index, unsigned id) {
    if (port == 0 && device == RETRO_DEVICE_JOYPAD) {
        const Script& script = GetScript();
        for (const ScriptKey& key : script.keys) {
            if (key.id == id && script.frame >= key.from && script.frame < key.to) {
                return 1;
            }
        }
    }
    return input_state_cb(port, device, index, id);
}
''')])

edit('citra_libretro.cpp', [('''    // Check to see if we actually have any config updates to process.
''', '''    LibRetro::ScriptBeginFrame();

    // Check to see if we actually have any config updates to process.
''')])

s = open(R + 'citra_libretro.cpp').read()
a = '    LibRetro::ParseCoreOptions();\n'
i = s.index(a)
s = s[:i] + a + '''    if (std::getenv("AZAHAR_FIXED_CLOCK")) {
        Settings::values.init_clock = Settings::InitClock::FixedTime;
        Settings::values.deterministic_async_operations = true;
    }
''' + s[i + len(a):]
open(R + 'citra_libretro.cpp', 'w').write(s)
print('patched')
