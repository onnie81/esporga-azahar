# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Harness only, run in the tree: with AZAHAR_PROF="<from>:<to>:<hz>" a CPU-time sampler runs from frame <from> to
frame <to> and writes the interrupted pc and return address of each sample, the memory map and the thread names to
prof.txt beside AZAHAR_PERF_LOG (or to AZAHAR_PROF_OUT). Linux and Android only."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/citra_libretro.cpp'
s = open(p).read()
block = r'''
#if defined(__linux__) || defined(__ANDROID__)
#include <atomic>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <set>
#include <string>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <cerrno>
#include <fcntl.h>
#include <sys/time.h>
#include <ucontext.h>
#include <unistd.h>
namespace HarnessProf {
constexpr int Depth = 16;
struct Sample {
    std::uint64_t pc;
    std::uint64_t lr;
    std::uint32_t tid;
    std::uint32_t depth;
    std::uint64_t frames[Depth];
};
constexpr std::size_t Capacity = 1 << 16;
Sample* samples = nullptr;
std::atomic<std::size_t> count{0};
unsigned long long frame = 0, from = 0, to = 0;
unsigned hz = 0;
long long cpu_start_us = 0;
int probe[2] = {-1, -1};
std::atomic_flag probe_busy = ATOMIC_FLAG_INIT;
struct sigaction previous {};

long long ProcessCpuUs() {
    rusage u{};
    getrusage(RUSAGE_SELF, &u);
    return (u.ru_utime.tv_sec + u.ru_stime.tv_sec) * 1000000LL + u.ru_utime.tv_usec + u.ru_stime.tv_usec;
}

void OnSignal(int, siginfo_t*, void* context) {
    const std::size_t i = count.fetch_add(1, std::memory_order_relaxed);
    if (i >= Capacity) {
        return;
    }
    const int saved_errno = errno;
    const auto* uc = static_cast<const ucontext_t*>(context);
    const auto tid = static_cast<std::uint32_t>(syscall(SYS_gettid));
    Sample& out = samples[i];
    out.tid = tid;
    out.depth = 0;
#if defined(__aarch64__)
    out.pc = uc->uc_mcontext.pc;
    out.lr = uc->uc_mcontext.regs[30];
    const std::uint64_t sp = uc->uc_mcontext.sp;
    std::uint64_t fp = uc->uc_mcontext.regs[29];
    const bool walk = probe[0] >= 0 && !probe_busy.test_and_set(std::memory_order_acquire);
    while (walk && out.depth < Depth && fp % 16 == 0 && fp >= sp && fp < sp + (8u << 20)) {
        std::uint64_t record[2];
        if (write(probe[1], reinterpret_cast<const void*>(fp), sizeof(record)) != sizeof(record) ||
            read(probe[0], record, sizeof(record)) != sizeof(record)) {
            break;
        }
        const std::uint64_t next = record[0];
        out.frames[out.depth++] = record[1];
        if (next <= fp) {
            break;
        }
        fp = next;
    }
    if (walk) {
        probe_busy.clear(std::memory_order_release);
    }
#elif defined(__x86_64__)
    out.pc = static_cast<std::uint64_t>(uc->uc_mcontext.gregs[REG_RIP]);
    out.lr = 0;
#else
    out.pc = 0;
    out.lr = 0;
#endif
    errno = saved_errno;
}

void Start() {
    samples = new Sample[Capacity];
    cpu_start_us = ProcessCpuUs();
    if (pipe2(probe, O_CLOEXEC | O_NONBLOCK) != 0) {
        probe[0] = probe[1] = -1;
    }
    struct sigaction sa {};
    sa.sa_sigaction = OnSignal;
    sa.sa_flags = SA_SIGINFO | SA_RESTART;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGPROF, &sa, &previous);
    itimerval t{};
    t.it_interval.tv_usec = 1000000 / hz;
    t.it_value = t.it_interval;
    setitimer(ITIMER_PROF, &t, nullptr);
}

void Stop() {
    itimerval t{};
    setitimer(ITIMER_PROF, &t, nullptr);
    sigaction(SIGPROF, &previous, nullptr);
    std::string path;
    if (const char* out = std::getenv("AZAHAR_PROF_OUT")) {
        path = out;
    } else if (const char* perf = std::getenv("AZAHAR_PERF_LOG")) {
        path = perf;
        const auto slash = path.rfind('/');
        path = (slash == std::string::npos ? std::string{} : path.substr(0, slash + 1)) + "prof.txt";
    } else {
        path = "prof.txt";
    }
    std::FILE* f = std::fopen(path.c_str(), "w");
    if (!f) {
        return;
    }
    const std::size_t n = std::min(count.load(), Capacity);
    std::fprintf(f, "# hz %u frames %llu %llu samples %zu cpu_us %lld\n", hz, from, to, n, ProcessCpuUs() - cpu_start_us);
    std::set<std::uint32_t> tids;
    for (std::size_t i = 0; i < n; ++i) {
        std::fprintf(f, "S %llx %llx %u", static_cast<unsigned long long>(samples[i].pc),
                     static_cast<unsigned long long>(samples[i].lr), samples[i].tid);
        for (std::uint32_t d = 0; d < samples[i].depth; ++d) {
            std::fprintf(f, " %llx", static_cast<unsigned long long>(samples[i].frames[d]));
        }
        std::fputc('\n', f);
        tids.insert(samples[i].tid);
    }
    for (const auto tid : tids) {
        char name[64] = "?";
        const std::string comm = "/proc/self/task/" + std::to_string(tid) + "/comm";
        if (std::FILE* c = std::fopen(comm.c_str(), "r")) {
            if (std::fgets(name, sizeof(name), c)) {
                name[std::strcspn(name, "\n")] = 0;
            }
            std::fclose(c);
        }
        std::fprintf(f, "T %u %s\n", tid, name);
    }
    if (std::FILE* m = std::fopen("/proc/self/maps", "r")) {
        char line[1024];
        while (std::fgets(line, sizeof(line), m)) {
            std::fprintf(f, "M %s", line);
        }
        std::fclose(m);
    }
    std::fclose(f);
}

void Frame() {
    static const bool enabled = [] {
        const char* spec = std::getenv("AZAHAR_PROF");
        return spec && std::sscanf(spec, "%llu:%llu:%u", &from, &to, &hz) == 3 && hz > 0 && to > from;
    }();
    if (!enabled) {
        return;
    }
    ++frame;
    if (frame == from) {
        Start();
    } else if (frame == to) {
        Stop();
    }
}
} // namespace HarnessProf
#else
namespace HarnessProf {
void Frame() {}
} // namespace HarnessProf
#endif
'''
anchor = 'void retro_run() {'
assert s.count(anchor) == 1, 'retro_run'
s = s.replace(anchor, block + '\n' + anchor + '\n    HarnessProf::Frame();')
for inc in ('#include <cstring>', '#include <algorithm>'):
    if inc not in s:
        s = inc + '\n' + s
open(p, 'w').write(s)
print('patched prof')
