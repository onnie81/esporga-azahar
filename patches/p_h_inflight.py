# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Harness only, run in the tree: AZAHAR_FRAMES_IN_FLIGHT=N makes a present wait for the GPU to finish the frame
presented N frames before, as a frontend with N swapchain images does; without it nothing bounds how far the GPU
falls behind in a run that is not paced. A save state load makes a new scheduler, so the ticks of the old one are
dropped."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/libretro_vk.cpp'
s = open(p).read()
a = '    scheduler.WaitWorker();\n'
assert s.count(a) == 1, s.count(a)
s = s.replace(a, a + '''    {
        static const unsigned in_flight = [] {
            const char* env = std::getenv("AZAHAR_FRAMES_IN_FLIGHT");
            return env ? static_cast<unsigned>(std::strtoul(env, nullptr, 10)) : 0u;
        }();
        static std::deque<u64> presented_ticks;
        static const void* ticks_owner = nullptr;
        if (in_flight != 0) {
            const u64 current = scheduler.CurrentTick();
            if (ticks_owner != &scheduler ||
                (!presented_ticks.empty() && presented_ticks.back() >= current)) {
                presented_ticks.clear();
                ticks_owner = &scheduler;
            }
            presented_ticks.push_back(current - 1);
            while (presented_ticks.size() > in_flight) {
                scheduler.Wait(presented_ticks.front());
                presented_ticks.pop_front();
            }
        }
    }
''')
for inc in ('#include <deque>', '#include <cstdlib>'):
    if inc not in s:
        s = inc + '\n' + s
open(p, 'w').write(s)
print('patched frames in flight')
