# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Harness, run in the tree: a save state from another commit loads, as test_savestate.patch did before #3007 moved
the lines after the revision check. Only when the check is still there."""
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
if s.count(a) == 1:
    s = s.replace(a, '''    std::string revision = fmt::format("{:02x}", fmt::join(header.revision, ""));
    if (revision != Common::g_scm_rev) {
        LOG_WARNING(Core,
                    "Save state file created from a different revision (core: {}, savestate: {})",
                    Common::g_scm_rev, revision);
    }
''')
    open(p, 'w').write(s)
    print('p_h_ssrev applied')
else:
    print('p_h_ssrev: no revision check to relax')
