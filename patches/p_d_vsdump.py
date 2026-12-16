# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Diagnostic only, run in the tree: logs every distinct vertex program the shader generator sees, once, so that it
can be studied offline: "[vsdump] <key> main <n> bools <hex> ncode <n> nswz <n>", then its code and swizzle data as
"[vsdump] <key> c|s <start> <hex words>", 64 words a line. tools/vsdump.py writes them out as files."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])
p = 'src/video_core/shader/generator/glsl_shader_gen.cpp'
s = open(p).read()
a = '''std::string GenerateVertexShader(const ShaderSetup& setup, const PicaVSConfig& config,
                                 const ExtraVSConfig& extra) {
'''
assert s.count(a) == 1
s = s.replace(a, a + '''    {
        static std::mutex dump_mutex;
        static std::set<u64> dumped;
        const auto& code = setup.GetProgramCode();
        const auto& swz = setup.GetSwizzleData();
        const u64 key = config.state.program_hash * 31 + config.state.swizzle_hash * 7 +
                        (u64{config.state.main_offset} << 32) + config.state.bool_uniforms;
        std::scoped_lock lock{dump_mutex};
        if (dumped.insert(key).second) {
            u32 ncode = static_cast<u32>(code.size());
            while (ncode > 0 && code[ncode - 1] == 0) {
                --ncode;
            }
            u32 nswz = static_cast<u32>(swz.size());
            while (nswz > 0 && swz[nswz - 1] == 0) {
                --nswz;
            }
            LOG_INFO(HW_GPU, "[vsdump] {:016x} main {} bools {:08x} ncode {} nswz {}", key,
                     config.state.main_offset, config.state.bool_uniforms, ncode, nswz);
            const auto dump = [&](char kind, const auto& words, u32 n) {
                for (u32 start = 0; start < n; start += 64) {
                    std::string line;
                    for (u32 i = start; i < std::min(n, start + 64); ++i) {
                        line += fmt::format("{:08x}", words[i]);
                    }
                    LOG_INFO(HW_GPU, "[vsdump] {:016x} {} {} {}", key, kind, start, line);
                }
            };
            dump('c', code, ncode);
            dump('s', swz, nswz);
        }
    }
''')
for inc in ('#include <mutex>\n', '#include <set>\n'):
    if inc not in s:
        s = s.replace('#include <string_view>\n', '#include <string_view>\n' + inc, 1)
if 'common/logging/log.h' not in s:
    s = s.replace('#include <nihstro/shader_bytecode.h>\n', '#include <nihstro/shader_bytecode.h>\n#include "common/logging/log.h"\n', 1)
open(p, 'w').write(s)
print('p_x_vsdump applied')
