# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Golden build only, after p_az_frames.py: when the emulated CPU faults, the JIT stops and retro_run returns instead of
retrying the faulting code forever, the frame script is told (ScriptCrashed), and the fault and unmapped access reports
stop after the first few."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

R = 'src/citra_libretro/'

def edit(path, pairs):
    s = open(R + path).read()
    for a, b in pairs:
        assert s.count(a) == 1, (path, a[:60], s.count(a))
        s = s.replace(a, b)
    open(R + path, 'w').write(s)

edit('environment.h', [('''void ScriptBeginFrame();
''', '''void ScriptBeginFrame();

void ScriptCrashed();
''')])
edit('citra_libretro.cpp', [('''            LibRetro::DisplayMessage(msg.c_str());
        }
    }
}
''', '''            LibRetro::DisplayMessage(msg.c_str());
            if (result == Core::System::ResultStatus::ErrorCoreExceptionRaised) {
                LibRetro::ScriptCrashed();
                break;
            }
        }
    }
}
''')])
C = 'src/core/'
s = open(C + 'arm/exception_handler.cpp').read()
a = '''void LogException(System& system, ExceptionType type) {
    if (g_ignore_exceptions_for_session) {
        return;
    }
'''
assert s.count(a) == 1
s = s.replace(a, a + '''    static unsigned reports = 0;
    if (++reports > 8) {
        system.SetStatus(System::ResultStatus::ErrorCoreExceptionRaised, "exception");
        system.GetRunningCore().PrepareReschedule();
        return;
    }
''')
a = '''    system.SetStatus(System::ResultStatus::ErrorCoreExceptionRaised, report.c_str());
'''
assert s.count(a) == 1
s = s.replace(a, a + '''    system.GetRunningCore().PrepareReschedule();
''')
open(C + 'arm/exception_handler.cpp', 'w').write(s)
s = open(C + 'memory.cpp').read()
a = '''    LOG_ERROR(HW_Memory, "{}", message);
    if (Settings::values.enable_exception_handler) {'''
assert s.count(a) == 1
s = s.replace(a, '''    static unsigned reports = 0;
    if (++reports <= 2000) {
        LOG_ERROR(HW_Memory, "{}", message);
    }
    if (Settings::values.enable_exception_handler) {''')
open(C + 'memory.cpp', 'w').write(s)
print('patched crash')
