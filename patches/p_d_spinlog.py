# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Diagnostic only, run in the tree, for trees where the GPU queue stops the guest's spin by the GPU thread's run queue
wait: with AZAHAR_GPU_STATS set, logs every window: whether the guest spun, the GPU thread's run queue wait and wakes
in it, and the window's length, as "[spinwin] spin <0|1> window_us <n> wait_us <n> wakes <n> backoff <n>"."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])
p = 'src/video_core/gpu_queue.cpp'
s = open(p).read()
a = '''        if (spinning) {
            const auto waited = std::chrono::nanoseconds{wait - window_wait};
            const s64 woken = std::max<s64>(runs - window_runs, 1);
'''
assert s.count(a) == 1, 'anchor'
s = s.replace(a, '''        if (measure) {
            const auto window_us = std::chrono::duration_cast<std::chrono::microseconds>(now - window_start).count();
            LOG_INFO(HW_GPU, "[spinwin] spin {} window_us {} wait_us {} wakes {} backoff {}", spinning ? 1 : 0,
                     window_us, (wait - window_wait) / 1000, runs - window_runs, backoff);
        }
        if (spinning) {
            const auto waited = std::chrono::nanoseconds{wait - window_wait};
            const s64 woken = std::max<s64>(runs - window_runs, 1);
''')
if '#include "common/logging/log.h"' not in s:
    s = s.replace('#include "common/assert.h"\n', '#include "common/assert.h"\n#include "common/logging/log.h"\n', 1)
open(p, 'w').write(s)
print('p_d_spinlog applied')
