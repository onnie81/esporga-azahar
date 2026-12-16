# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Harness only, run in the tree: AZAHAR_SIGNALS "frame:save:slot,frame:load:slot,frame:reset" sends those system
signals at the start of the given frames, as a frontend's menu does."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/citra_libretro.cpp'
s = open(p).read()
block = r'''
namespace HarnessSignals {
void Frame() {
    struct Planned {
        unsigned long long frame;
        Core::System::Signal signal;
        u32 slot;
    };
    static const std::vector<Planned> plan = [] {
        std::vector<Planned> out;
        const char* env = std::getenv("AZAHAR_SIGNALS");
        std::string list = env ? env : "";
        std::size_t begin = 0;
        while (begin < list.size()) {
            const std::size_t end = std::min(list.find(',', begin), list.size());
            const std::string item = list.substr(begin, end - begin);
            unsigned long long frame = 0;
            char what[16] = {};
            unsigned slot = 0;
            if (std::sscanf(item.c_str(), "%llu:%15[a-z]:%u", &frame, what, &slot) >= 2) {
                const std::string w = what;
                const auto signal = w == "save"   ? Core::System::Signal::Save
                                    : w == "load" ? Core::System::Signal::Load
                                                  : Core::System::Signal::Reset;
                out.push_back({frame, signal, slot});
            }
            begin = end + 1;
        }
        return out;
    }();
    static unsigned long long frame = 0;
    ++frame;
    for (const auto& p : plan) {
        if (p.frame == frame) {
            Core::System::GetInstance().SendSignal(p.signal, p.slot);
        }
    }
}
} // namespace HarnessSignals
'''
anchor = 'void retro_run() {'
assert s.count(anchor) == 1
s = s.replace(anchor, block + '\n' + anchor + '\n    HarnessSignals::Frame();')
for inc in ('#include <cstdio>', '#include <cstdlib>', '#include <string>', '#include <vector>', '#include <algorithm>'):
    if inc not in s:
        s = inc + '\n' + s
open(p, 'w').write(s)
print('patched signals')
