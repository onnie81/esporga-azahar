# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Diagnostic build only, after p_az_script2.py: AZAHAR_RELOAD "frame:path,..." loads a state file again at those frames."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/environment.cpp'
s = open(p).read()
a = '''    if (std::find(script.holds.begin(), script.holds.end(), script.frame) == script.holds.end()) {
        return;
    }
'''
assert s.count(a) == 1, s.count(a)
s = s.replace(a, '''    if (const char* env = std::getenv("AZAHAR_RELOAD")) {
        std::stringstream list{env};
        for (std::string item; std::getline(list, item, ',');) {
            const auto colon = item.find(':');
            if (colon != std::string::npos &&
                std::strtoull(item.c_str(), nullptr, 10) == script.frame) {
                std::ifstream file{item.substr(colon + 1), std::ios::binary};
                std::vector<char> data{std::istreambuf_iterator<char>(file), {}};
                const bool ok = retro_unserialize(data.data(), data.size());
                std::fprintf(stderr, "[reload] frame %llu %s %s\\n",
                             static_cast<unsigned long long>(script.frame), ok ? "loaded" : "failed",
                             item.c_str());
            }
        }
    }
''' + a)
if '#include <iterator>' not in s:
    s = s.replace('#include <algorithm>\n', '#include <algorithm>\n#include <iterator>\n', 1)
open(p, 'w').write(s)
print('patched reload')
