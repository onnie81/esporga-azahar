# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Harness only, run in the tree: with AZAHAR_WPROF="<hz>:<last frame>" a wall-clock sampler interrupts every thread of
the process <hz> times a second, blocked or not, and records its pc, return address and frame-pointer stack with the
time; the start time of every frame is recorded too. At <last frame> it writes wprof.txt beside AZAHAR_PERF_LOG (or
to AZAHAR_WPROF_OUT), so the threads can be followed through slow frames. Linux and Android only."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/citra_libretro.cpp'
s = open(p).read()
block = r'''
#if defined(__linux__) || defined(__ANDROID__)
#include <atomic>
#include <cerrno>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <dirent.h>
#include <fcntl.h>
#include <map>
#include <set>
#include <string>
#include <thread>
#include <sys/syscall.h>
#include <ucontext.h>
#include <unistd.h>
namespace HarnessWprof {
constexpr int Depth = 24;
struct Sample {
    std::uint64_t t;
    std::uint64_t pc;
    std::uint64_t lr;
    std::uint32_t tid;
    std::uint32_t depth;
    std::uint64_t frames[Depth];
};
constexpr std::size_t Capacity = 1 << 17;
constexpr std::size_t FrameCapacity = 1 << 16;
Sample* samples = nullptr;
std::uint64_t* frame_t = nullptr;
std::atomic<std::size_t> count{0};
std::atomic<std::uint32_t> handled{0};
std::atomic<bool> running{false};
std::atomic_flag probe_busy = ATOMIC_FLAG_INIT;
int probe[2] = {-1, -1};
unsigned long long frame = 0, last = 0;
unsigned hz = 0;
int sig = 0;
std::thread sampler;

std::uint64_t Now() {
    timespec ts{};
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<std::uint64_t>(ts.tv_sec) * 1000000000ull + static_cast<std::uint64_t>(ts.tv_nsec);
}

void Walk(Sample& out, std::uint64_t fp, std::uint64_t sp) {
    if (probe[0] < 0 || probe_busy.test_and_set(std::memory_order_acquire)) {
        return;
    }
    while (out.depth < Depth && fp % 16 == 0 && fp >= sp && fp < sp + (8u << 20)) {
        std::uint64_t record[2];
        if (write(probe[1], reinterpret_cast<const void*>(fp), sizeof(record)) != sizeof(record) ||
            read(probe[0], record, sizeof(record)) != sizeof(record)) {
            break;
        }
        out.frames[out.depth++] = record[1];
        if (record[0] <= fp) {
            break;
        }
        fp = record[0];
    }
    probe_busy.clear(std::memory_order_release);
}

void OnSignal(int, siginfo_t*, void* context) {
    const int saved_errno = errno;
    const std::size_t i = count.fetch_add(1, std::memory_order_relaxed);
    if (i < Capacity) {
        Sample& out = samples[i];
        out.t = Now();
        out.tid = static_cast<std::uint32_t>(syscall(SYS_gettid));
        out.depth = 0;
        const auto* uc = static_cast<const ucontext_t*>(context);
#if defined(__aarch64__)
        out.pc = uc->uc_mcontext.pc;
        out.lr = uc->uc_mcontext.regs[30];
        Walk(out, uc->uc_mcontext.regs[29], uc->uc_mcontext.sp);
#elif defined(__x86_64__)
        out.pc = static_cast<std::uint64_t>(uc->uc_mcontext.gregs[REG_RIP]);
        out.lr = 0;
        Walk(out, static_cast<std::uint64_t>(uc->uc_mcontext.gregs[REG_RBP]),
             static_cast<std::uint64_t>(uc->uc_mcontext.gregs[REG_RSP]));
#endif
    }
    handled.fetch_add(1, std::memory_order_release);
    errno = saved_errno;
}

bool Wanted(int tid) {
    static const std::string list = [] {
        const char* env = std::getenv("AZAHAR_WPROF_THREADS");
        return std::string{env ? env : "GuestCPU,VulkanWorker,VertexWorker,esporga_runner,libesporga_runn"};
    }();
    char name[64] = "";
    const std::string comm = "/proc/self/task/" + std::to_string(tid) + "/comm";
    if (std::FILE* c = std::fopen(comm.c_str(), "r")) {
        if (std::fgets(name, sizeof(name), c)) {
            name[std::strcspn(name, "\n")] = 0;
        }
        std::fclose(c);
    }
    std::size_t begin = 0;
    while (begin <= list.size()) {
        const std::size_t end = std::min(list.find(',', begin), list.size());
        const std::string prefix = list.substr(begin, end - begin);
        if (!prefix.empty() && std::strncmp(name, prefix.c_str(), prefix.size()) == 0) {
            return true;
        }
        begin = end + 1;
    }
    return false;
}

void Loop() {
    const pid_t pid = getpid();
    const auto self = static_cast<int>(syscall(SYS_gettid));
    const std::uint64_t period = 1000000000ull / hz;
    std::uint64_t next = Now();
    std::map<int, bool> wanted;
    unsigned tick = 0;
    while (running.load(std::memory_order_acquire)) {
        next += period;
        if (++tick % 50 == 0) {
            for (auto it = wanted.begin(); it != wanted.end();) {
                it = it->second ? std::next(it) : wanted.erase(it);
            }
        }
        if (DIR* d = opendir("/proc/self/task")) {
            while (dirent* e = readdir(d)) {
                const int tid = std::atoi(e->d_name);
                if (tid <= 0 || tid == self) {
                    continue;
                }
                auto found = wanted.find(tid);
                if (found == wanted.end()) {
                    found = wanted.emplace(tid, Wanted(tid)).first;
                }
                if (!found->second) {
                    continue;
                }
                const auto before = handled.load(std::memory_order_acquire);
                if (syscall(SYS_tgkill, pid, tid, sig) != 0) {
                    continue;
                }
                const std::uint64_t deadline = Now() + 2000000;
                while (handled.load(std::memory_order_acquire) == before && Now() < deadline) {
                }
            }
            closedir(d);
        }
        const std::uint64_t now = Now();
        if (now < next) {
            const std::uint64_t wait = next - now;
            timespec ts{static_cast<time_t>(wait / 1000000000ull), static_cast<long>(wait % 1000000000ull)};
            nanosleep(&ts, nullptr);
        } else {
            next = now;
        }
    }
}

void Start() {
    samples = new Sample[Capacity];
    frame_t = new std::uint64_t[FrameCapacity];
    if (pipe2(probe, O_CLOEXEC | O_NONBLOCK) != 0) {
        probe[0] = probe[1] = -1;
    }
    sig = SIGRTMIN + 7;
    struct sigaction sa {};
    sa.sa_sigaction = OnSignal;
    sa.sa_flags = SA_SIGINFO | SA_RESTART;
    sigemptyset(&sa.sa_mask);
    sigaction(sig, &sa, nullptr);
    running.store(true, std::memory_order_release);
    sampler = std::thread(Loop);
}

void Stop() {
    running.store(false, std::memory_order_release);
    sampler.join();
    std::string path;
    if (const char* out = std::getenv("AZAHAR_WPROF_OUT")) {
        path = out;
    } else if (const char* perf = std::getenv("AZAHAR_PERF_LOG")) {
        path = perf;
        const auto slash = path.rfind('/');
        path = (slash == std::string::npos ? std::string{} : path.substr(0, slash + 1)) + "wprof.txt";
    } else {
        path = "wprof.txt";
    }
    std::FILE* f = std::fopen(path.c_str(), "w");
    if (!f) {
        return;
    }
    const std::size_t n = std::min(count.load(), Capacity);
    std::fprintf(f, "# wprof hz %u frames %llu samples %zu dropped %zu\n", hz, frame,
                 n, count.load() - n);
    for (unsigned long long i = 0; i < frame && i < FrameCapacity; ++i) {
        std::fprintf(f, "F %llu %llu\n", i + 1, static_cast<unsigned long long>(frame_t[i]));
    }
    std::set<std::uint32_t> tids;
    for (std::size_t i = 0; i < n; ++i) {
        const Sample& x = samples[i];
        std::fprintf(f, "W %llu %u %llx %llx", static_cast<unsigned long long>(x.t), x.tid,
                     static_cast<unsigned long long>(x.pc), static_cast<unsigned long long>(x.lr));
        for (std::uint32_t d = 0; d < x.depth; ++d) {
            std::fprintf(f, " %llx", static_cast<unsigned long long>(x.frames[d]));
        }
        std::fputc('\n', f);
        tids.insert(x.tid);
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
        const char* spec = std::getenv("AZAHAR_WPROF");
        return spec && std::sscanf(spec, "%u:%llu", &hz, &last) == 2 && hz > 0 && last > 1;
    }();
    if (!enabled || frame > last) {
        return;
    }
    if (frame == 0) {
        Start();
    }
    if (frame < FrameCapacity) {
        frame_t[frame] = Now();
    }
    ++frame;
    if (frame == last) {
        Stop();
        ++frame;
    }
}
} // namespace HarnessWprof
#else
namespace HarnessWprof {
void Frame() {}
} // namespace HarnessWprof
#endif
'''
anchor = 'void retro_run() {'
assert s.count(anchor) == 1, 'retro_run'
s = s.replace(anchor, block + '\n' + anchor + '\n    HarnessWprof::Frame();')
for inc in ('#include <cstring>', '#include <algorithm>'):
    if inc not in s:
        s = inc + '\n' + s
open(p, 'w').write(s)
print('patched wprof')
