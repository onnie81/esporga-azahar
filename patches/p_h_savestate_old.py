# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Releases before the build version in the save state header: a state from another revision loads, with the warning kept."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/core/savestate.cpp'
s = open(p).read()
a = '''                  Common::g_scm_rev, revision);
        return false;
    }

    std::vector<u8> state(buffer.begin() + sizeof(CSTHeader), buffer.end());'''
assert s.count(a) == 1, 'revision check not found'
s = s.replace(a, '''                  Common::g_scm_rev, revision);
    }

    std::vector<u8> state(buffer.begin() + sizeof(CSTHeader), buffer.end());''')
open(p, 'w').write(s)
print('savestate: other revisions load')
