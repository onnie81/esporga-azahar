# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""test_savestate.patch for trees whose LoadStateBuffer changed around the revision check: a state
from another commit of the same build loads, one from another build does not."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/core/savestate.cpp'
s = open(p).read()
a = '''    std::string revision = fmt::format("{:02x}", fmt::join(header.revision, ""));
    if (revision != Common::g_scm_rev) {
        LOG_ERROR(Core,
                  "Save state file created from a different revision (core: {}, savestate: {})",
                  Common::g_scm_rev, revision);
        return false;
    }
'''
b = '''    const std::string revision = fmt::format("{:02x}", fmt::join(header.revision, ""));
    if (revision != Common::g_scm_rev) {
        const std::string build_version =
            header.zero_2 == 0 ? reinterpret_cast<const char*>(header.build_version.data()) : "";
        if (build_version != Common::g_build_version) {
            LOG_ERROR(Core,
                      "Save state file created by a different build (core: {}, savestate: {})",
                      Common::g_build_version, build_version);
            return false;
        }
        LOG_WARNING(Core,
                    "Save state file created from a different revision (core: {}, savestate: {})",
                    Common::g_scm_rev, revision);
    }
'''
assert s.count(a) == 1, s.count(a)
open(p, 'w').write(s.replace(a, b))
print('patched revision check')
