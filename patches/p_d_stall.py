# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Diagnostic only, run in the tree after p_h_wprof: the sampler keeps its last samples in a ring, and with
AZAHAR_WPROF_STALL_MS=<ms> it writes wprof.txt once when no frame has started for that long, so a hang shows where
every thread waits. AZAHAR_WPROF_THREADS=* samples every thread."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/citra_libretro.cpp'
s = open(p).read()


def sub(a, b):
    global s
    assert s.count(a) == 1, a
    s = s.replace(a, b)


sub('''    if (i < Capacity) {
        Sample& out = samples[i];''', '''    {
        Sample& out = samples[i % Capacity];''')
sub('''        return std::string{env ? env : "GuestCPU,VulkanWorker,VertexWorker,esporga_runner,libesporga_runn"};
    }();''', '''        return std::string{env ? env : "GuestCPU,VulkanWorker,VertexWorker,esporga_runner,libesporga_runn"};
    }();
    if (list == "*") {
        return true;
    }''')
sub('void Loop() {', 'void Dump();\n\nvoid Loop() {')
sub('''        const std::uint64_t now = Now();
        if (now < next) {''', '''        static const std::uint64_t stall = [] {
            const char* e = std::getenv("AZAHAR_WPROF_STALL_MS");
            return e ? std::strtoull(e, nullptr, 10) * 1000000ull : 0ull;
        }();
        static bool dumped = false;
        const unsigned long long seen = frame;
        if (stall && !dumped && seen > 0 && seen <= FrameCapacity && Now() - frame_t[seen - 1] > stall) {
            dumped = true;
            Dump();
        }
        const std::uint64_t now = Now();
        if (now < next) {''')
sub('''    sampler.join();
    std::string path;''', '''    sampler.join();
    Dump();
}

void Dump() {
    std::string path;''')
sub('''    for (std::size_t i = 0; i < n; ++i) {
        const Sample& x = samples[i];''', '''    const std::size_t first = count.load() - n;
    for (std::size_t i = first; i < first + n; ++i) {
        const Sample& x = samples[i % Capacity];''')
open(p, 'w').write(s)
print('patched stall dump')
