# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Diagnostic only, run in the tree: with AZAHAR_TRACE set, timestamps the handoffs between the guest and the GPU
thread from guest frame 100 to 300 and writes them to trace.txt beside AZAHAR_PERF_LOG: "<ns> <id> <arg>".
1/2 VBlank wait, 3/4 guest frame gate, 5/6 host present, 7/8 host idle wait (arg: items pending), 9/10 retro_run's
RunFrame, 11 guest spin over (arg: 1 if it saw the completion), 12 guest frame done, 13 guest push (arg: items pending)."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

def edit(p, pairs, decl=True):
    s = open(p).read()
    for a, b in pairs:
        assert s.count(a) == 1, (p, a)
        s = s.replace(a, b)
    if decl:
        anchor = 'namespace VideoCore {\n' if 'namespace VideoCore {\n' in s else None
        d = 'namespace VideoCore {\nvoid TraceEvent(u32 id, u32 arg);\nvoid TraceControl(u64 presents);\n}\n'
        last = s.rfind('#include')
        end = s.index('\nnamespace', last) + 1
        s = s[:end] + d + s[end:]
    open(p, 'w').write(s)


p = 'src/video_core/gpu_queue.cpp'
s = open(p).read()
impl = '''
namespace VideoCore {
namespace {
struct TraceEv {
    u64 t;
    u32 id;
    u32 arg;
};
std::atomic<bool> trace_on{false};
TraceEv trace_buf[1 << 17];
std::atomic<u32> trace_n{0};
} // namespace

void TraceEvent(u32 id, u32 arg) {
    if (!trace_on.load(std::memory_order_relaxed)) {
        return;
    }
    const u32 i = trace_n.fetch_add(1, std::memory_order_relaxed);
    if (i < (1u << 17)) {
        trace_buf[i] = {static_cast<u64>(std::chrono::duration_cast<std::chrono::nanoseconds>(
                                             std::chrono::steady_clock::now().time_since_epoch())
                                             .count()),
                        id, arg};
    }
}

struct ThreadStat {
    std::string name;
    unsigned long long run = 0, wait = 0, slices = 0, vol = 0, invol = 0;
    int cpu = -1;
};

std::map<int, ThreadStat> ReadThreads() {
    std::map<int, ThreadStat> out;
    DIR* dir = opendir("/proc/self/task");
    if (!dir) {
        return out;
    }
    while (dirent* e = readdir(dir)) {
        const int tid = std::atoi(e->d_name);
        if (tid <= 0) {
            continue;
        }
        ThreadStat st;
        const std::string base = std::string("/proc/self/task/") + e->d_name;
        if (FILE* f = std::fopen((base + "/comm").c_str(), "r")) {
            char buf[64] = {};
            if (std::fgets(buf, sizeof(buf), f)) {
                st.name = buf;
                while (!st.name.empty() && (st.name.back() == '\\n' || st.name.back() == ' ')) {
                    st.name.pop_back();
                }
            }
            std::fclose(f);
        }
        if (FILE* f = std::fopen((base + "/schedstat").c_str(), "r")) {
            if (std::fscanf(f, "%llu %llu %llu", &st.run, &st.wait, &st.slices) != 3) {
                st.run = st.wait = st.slices = 0;
            }
            std::fclose(f);
        }
        if (FILE* f = std::fopen((base + "/status").c_str(), "r")) {
            char line[256];
            while (std::fgets(line, sizeof(line), f)) {
                std::sscanf(line, "voluntary_ctxt_switches: %llu", &st.vol);
                std::sscanf(line, "nonvoluntary_ctxt_switches: %llu", &st.invol);
            }
            std::fclose(f);
        }
        if (FILE* f = std::fopen((base + "/stat").c_str(), "r")) {
            char buf[1024] = {};
            if (std::fgets(buf, sizeof(buf), f)) {
                const char* r = std::strrchr(buf, ')');
                int field = 2;
                for (const char* q = r; q && *q; ++q) {
                    if (*q == ' ' && ++field == 39) {
                        st.cpu = std::atoi(q + 1);
                        break;
                    }
                }
            }
            std::fclose(f);
        }
        out[tid] = st;
    }
    closedir(dir);
    return out;
}

std::map<int, ThreadStat> threads_at_start;

void TraceControl(u64 presents) {
    static const bool enabled = std::getenv("AZAHAR_TRACE") != nullptr;
    if (!enabled) {
        return;
    }
    if (presents == 100) {
        threads_at_start = ReadThreads();
        trace_on = true;
    } else if (presents == 300) {
        const auto threads_at_end = ReadThreads();
        trace_on = false;
        const char* perf = std::getenv("AZAHAR_PERF_LOG");
        std::string path = perf ? perf : "";
        const auto slash = path.rfind('/');
        path = (slash == std::string::npos ? std::string{} : path.substr(0, slash + 1)) + "trace.txt";
        if (FILE* f = std::fopen(path.c_str(), "w")) {
            const u32 n = std::min<u32>(trace_n.load(), 1u << 17);
            for (u32 i = 0; i < n; ++i) {
                std::fprintf(f, "%llu %u %u\\n", static_cast<unsigned long long>(trace_buf[i].t),
                             trace_buf[i].id, trace_buf[i].arg);
            }
            for (const auto& [tid, e] : threads_at_end) {
                const auto it = threads_at_start.find(tid);
                if (it == threads_at_start.end()) {
                    continue;
                }
                const auto& b = it->second;
                std::fprintf(f, "# %d %s run_us %llu wait_us %llu slices %llu vol %llu invol %llu cpu %d\\n",
                             tid, e.name.c_str(), (e.run - b.run) / 1000, (e.wait - b.wait) / 1000,
                             e.slices - b.slices, e.vol - b.vol, e.invol - b.invol, e.cpu);
            }
            std::fclose(f);
        }
    }
}
} // namespace VideoCore
'''
for inc in ('#include <algorithm>', '#include <atomic>', '#include <cstdio>', '#include <cstring>', '#include <map>', '#include <string>', '#include <dirent.h>'):
    if inc not in s:
        s = s.replace('#include <chrono>\n', '#include <chrono>\n' + inc + '\n', 1)
last = s.rfind('#include')
end = s.index('\n', last) + 1
s = s[:end] + impl + s[end:]
pairs = [
    ('    SpinFor(guest_spin, [&] { return completed.load(std::memory_order_acquire) >= seq; });\n',
     '    SpinFor(guest_spin, [&] { return completed.load(std::memory_order_acquire) >= seq; });\n'
     '    TraceEvent(11, completed.load(std::memory_order_acquire) >= seq ? 1 : 0);\n'),
    ('    pushed.store(seq, std::memory_order_release);\n',
     '    pushed.store(seq, std::memory_order_release);\n    TraceEvent(13, static_cast<u32>(pending.size()));\n'),
    ('        changed.wait(lock, [&] { return !pending.empty() || done(); });\n',
     '        TraceEvent(7, static_cast<u32>(pending.size()));\n'
     '        changed.wait(lock, [&] { return !pending.empty() || done(); });\n'
     '        TraceEvent(8, static_cast<u32>(pending.size()));\n'),
]
for a, b in pairs:
    assert s.count(a) == 1, a
    s = s.replace(a, b)
open(p, 'w').write(s)

edit('src/video_core/gpu.cpp', [
    ('            impl->queue.WaitFor(impl->queued_presents.front());\n',
     '            TraceEvent(1, static_cast<u32>(impl->queued_presents.front()));\n'
     '            impl->queue.WaitFor(impl->queued_presents.front());\n'
     '            TraceEvent(2, 0);\n'),
    ('    EndGuestFrame(impl->system);\n    ++impl->presents;\n',
     '    EndGuestFrame(impl->system);\n    ++impl->presents;\n    TraceControl(impl->presents);\n'),
    ('                renderer->SwapBuffers();\n                host_presents++;\n',
     '                TraceEvent(5, 0);\n                renderer->SwapBuffers();\n                host_presents++;\n'
     '                TraceEvent(6, 0);\n'),
])

edit('src/citra_libretro/citra_libretro.cpp', [
    ('        start.notify_all();\n        const u64 presented = system.GPU().HostPresents();\n',
     '        VideoCore::TraceEvent(9, 0);\n        start.notify_all();\n'
     '        const u64 presented = system.GPU().HostPresents();\n'),
    ('            false);\n        LibRetro::FlushAudio();\n        return idle ? result.load()',
     '            false);\n        VideoCore::TraceEvent(10, 0);\n        LibRetro::FlushAudio();\n'
     '        return idle ? result.load()'),
    ('                start.wait(lock, [&] { return stop || frames_allowed > frames_run; });\n',
     '                VideoCore::TraceEvent(3, 0);\n'
     '                start.wait(lock, [&] { return stop || frames_allowed > frames_run; });\n'
     '                VideoCore::TraceEvent(4, 0);\n'),
    ('            system.GPU().WakeHost();\n',
     '            VideoCore::TraceEvent(12, 0);\n            system.GPU().WakeHost();\n'),
])
print('p_d_gtrace applied')
