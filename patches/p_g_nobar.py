# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Golden build only: with AZAHAR_NO_BAR the stream buffers live in host memory instead of the small device-local
host-visible heap, so more sessions fit on one GPU. Pictures do not depend on it."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/video_core/renderer_vulkan/vk_stream_buffer.cpp'
s = open(p).read()
a = '''    case BufferType::Stream:
        return vk::MemoryPropertyFlagBits::eDeviceLocal | vk::MemoryPropertyFlagBits::eHostVisible |
               vk::MemoryPropertyFlagBits::eHostCoherent;'''
assert s.count(a) == 1
s = s.replace(a, '''    case BufferType::Stream:
        if (std::getenv("AZAHAR_NO_BAR")) {
            return vk::MemoryPropertyFlagBits::eHostVisible | vk::MemoryPropertyFlagBits::eHostCoherent;
        }
        return vk::MemoryPropertyFlagBits::eDeviceLocal | vk::MemoryPropertyFlagBits::eHostVisible |
               vk::MemoryPropertyFlagBits::eHostCoherent;''')
if '#include <cstdlib>' not in s:
    s = s.replace('#include ', '#include <cstdlib>\n#include ', 1)
open(p, 'w').write(s)
print('patched nobar')
