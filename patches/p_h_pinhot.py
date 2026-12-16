# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Harness only, run in the tree: AZAHAR_PIN_HOT=7 AZAHAR_PIN_REST=3456 put, at frames 1, 30 and 100, the emulation thread
(GuestCPU when the GPU runs on its own thread, else the thread running the core) on the HOT cpus and every other thread
on the REST cpus. Every 30 frames the log gets the cpu and cpu time of the busy threads ("[where] <frame> name:cpu:ticks")."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/environment.cpp'
s = open(p).read()
a = '    ++script.frame;\n'
assert s.count(a) == 1, 'anchor'
s = s.replace(a, a + r'''    {
        static const char* pin_hot = std::getenv("AZAHAR_PIN_HOT");
        static const char* pin_rest = std::getenv("AZAHAR_PIN_REST");
        const bool pin_now = pin_hot && pin_rest && (script.frame == 1 || script.frame == 30 || script.frame == 100);
        if (pin_now || script.frame % 30 == 0) {
            const auto set_of = [](const char* cpus) {
                cpu_set_t set;
                CPU_ZERO(&set);
                for (const char* c = cpus; c && *c; c++) if (*c >= '0' && *c <= '9') CPU_SET(*c - '0', &set);
                return set;
            };
            const cpu_set_t hot = set_of(pin_hot), rest = set_of(pin_rest);
            struct Task { int tid; std::string comm; unsigned long long cpu, ticks; };
            std::vector<Task> tasks;
            if (DIR* d = opendir("/proc/self/task")) {
                while (dirent* e = readdir(d)) {
                    if (e->d_name[0] == '.') continue;
                    const int tid = std::atoi(e->d_name);
                    char path[96], buf[512];
                    std::snprintf(path, sizeof(path), "/proc/self/task/%d/stat", tid);
                    std::FILE* f = std::fopen(path, "r");
                    if (!f) continue;
                    const size_t n = std::fread(buf, 1, sizeof(buf) - 1, f);
                    std::fclose(f);
                    buf[n] = 0;
                    const char* l = std::strchr(buf, '(');
                    const char* r = std::strrchr(buf, ')');
                    if (!l || !r) continue;
                    unsigned long long fields[40] = {};
                    int k = 0;
                    for (char* t = std::strtok(const_cast<char*>(r + 2), " "); t && k < 40; t = std::strtok(nullptr, " ")) fields[k++] = std::strtoull(t, nullptr, 10);
                    tasks.push_back({tid, std::string(l + 1, r), fields[36], fields[11] + fields[12]});
                }
                closedir(d);
            }
            int guest = 0;
            for (const auto& t : tasks) if (t.comm.rfind("GuestCPU", 0) == 0) guest = t.tid;
            const int hot_tid = guest ? guest : static_cast<int>(syscall(SYS_gettid));
            std::string where;
            for (const auto& t : tasks) {
                if (pin_now) sched_setaffinity(t.tid, sizeof(cpu_set_t), t.tid == hot_tid ? &hot : &rest);
                if (t.ticks >= 10) where += " " + t.comm.substr(0, 8) + (t.tid == hot_tid ? "*" : "") + ":" + std::to_string(t.cpu) + ":" + std::to_string(t.ticks);
            }
            if (pin_now) std::fprintf(stderr, "[pin_hot] frame %llu hot %d (%s) rest %s, %zu threads\n", static_cast<unsigned long long>(script.frame), hot_tid, pin_hot, pin_rest, tasks.size());
            std::fprintf(stderr, "[where] %llu%s\n", static_cast<unsigned long long>(script.frame), where.c_str());
        }
    }
''')
s = ('#include <cstdio>\n#include <cstdlib>\n#include <cstring>\n#include <dirent.h>\n#include <sched.h>\n#include <string>\n'
     '#include <vector>\n#include <sys/syscall.h>\n#include <unistd.h>\n') + s
open(p, 'w').write(s)
print('p_h_pinhot applied')
