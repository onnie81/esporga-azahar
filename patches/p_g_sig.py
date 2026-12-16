# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Golden build only: AZAHAR_SIG_LOG gets, for every emulated frame, the PICA pipeline features its draws used."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

R = 'src/video_core/renderer_vulkan/'
p = R + 'vk_rasterizer.cpp'
s = open(p).read()

def rep(a, b):
    global s
    assert s.count(a) == 1, (a[:60], s.count(a))
    s = s.replace(a, b)

rep('''#include "video_core/texture/texture_decode.h"
''', '''#include "video_core/shader/generator/pica_fs_config.h"
#include "video_core/texture/texture_decode.h"

#include <cstdio>
#include <cstdlib>
#include <set>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>
''')

rep('''bool RasterizerVulkan::Draw(bool accelerate, bool is_indexed) {
    MICROPROFILE_SCOPE(Vulkan_Drawing);
''', '''namespace {

struct SigRecorder {
    std::FILE* file{};
    std::unordered_map<u64, std::vector<std::string>> features;
    std::unordered_set<u64> frame_keys;
    std::set<std::string> frame_ops;
    u64 draws{};
    u64 cpu_draws{};

    SigRecorder() {
        if (const char* path = std::getenv("AZAHAR_SIG_LOG")) {
            file = std::fopen(path, "w");
        }
    }
};

SigRecorder& Sig() {
    static SigRecorder recorder;
    return recorder;
}

std::string N(const char* name, u32 value) {
    return std::string{name} + std::to_string(value);
}

u32 OperandCount(Pica::TexturingRegs::TevStageConfig::Operation op) {
    using Op = Pica::TexturingRegs::TevStageConfig::Operation;
    switch (op) {
    case Op::Replace:
        return 1;
    case Op::Lerp:
    case Op::MultiplyThenAdd:
    case Op::AddThenMultiply:
        return 3;
    default:
        return 2;
    }
}

std::vector<std::string> DrawFeatures(const Pica::RegsInternal& regs,
                                      const Pica::Shader::FSConfig& c, bool accelerate) {
    std::vector<std::string> f;
    const auto& om = regs.framebuffer.output_merger;
    f.push_back(accelerate ? "vs:hw" : "vs:cpu");
    if (regs.pipeline.use_gs != Pica::PipelineRegs::UseGS::No) {
        f.push_back(N("gs:mode=", static_cast<u32>(regs.pipeline.gs_config.mode.Value())));
    }
    f.push_back(N("prim:", static_cast<u32>(regs.pipeline.triangle_topology.Value())));
    if (om.alpha_test.enable) {
        f.push_back(N("atest:", static_cast<u32>(om.alpha_test.func.Value())));
    }
    if (c.framebuffer.scissor_test_mode != Pica::RasterizerRegs::ScissorMode::Disabled) {
        f.push_back(N("scissor:", static_cast<u32>(c.framebuffer.scissor_test_mode.Value())));
    }
    if (c.framebuffer.depthmap_enable == Pica::RasterizerRegs::DepthBuffering::WBuffering) {
        f.push_back("wbuffer");
    }
    if (c.framebuffer.shadow_rendering) {
        f.push_back("shadow:render");
    }
    if (om.alphablend_enable) {
        const auto& b = om.alpha_blending;
        f.push_back(N("blend:rgb=", static_cast<u32>(b.blend_equation_rgb.Value()) * 256 +
                                        static_cast<u32>(b.factor_source_rgb.Value()) * 16 +
                                        static_cast<u32>(b.factor_dest_rgb.Value())));
        f.push_back(N("blend:a=", static_cast<u32>(b.blend_equation_a.Value()) * 256 +
                                      static_cast<u32>(b.factor_source_a.Value()) * 16 +
                                      static_cast<u32>(b.factor_dest_a.Value())));
    } else {
        f.push_back(N("logic:", static_cast<u32>(om.logic_op.Value())));
    }
    if (om.depth_test_enable) {
        f.push_back(N("depth:", static_cast<u32>(om.depth_test_func.Value())));
    }
    if (om.depth_write_enable) {
        f.push_back("depth:write");
    }
    if (regs.framebuffer.output_merger.stencil_test.enable) {
        f.push_back(N("stencil:", static_cast<u32>(om.stencil_test.func.Value())));
    }
    const u32 mask = om.red_enable | om.green_enable << 1 | om.blue_enable << 2 |
                     om.alpha_enable << 3;
    if (mask != 15) {
        f.push_back(N("cmask:", mask));
    }
    f.push_back(N("rt:", static_cast<u32>(regs.framebuffer.framebuffer.color_format.Value())));
    if (om.depth_test_enable || om.depth_write_enable) {
        f.push_back(N("ds:", static_cast<u32>(regs.framebuffer.framebuffer.depth_format.Value())));
    }

    const auto textures = regs.texturing.GetTextures();
    for (u32 i = 0; i < textures.size(); i++) {
        if (!textures[i].enabled) {
            continue;
        }
        f.push_back(std::string{"tex"} + std::to_string(i) + ":fmt=" +
                    std::to_string(static_cast<u32>(textures[i].format)));
    }
    if (textures[0].enabled) {
        f.push_back(N("tex0:type=", static_cast<u32>(c.texture.texture0_type.Value())));
    }
    if (textures[2].enabled && c.texture.texture2_use_coord1) {
        f.push_back("tex2:coord1");
    }
    if (c.texture.fog_mode != Pica::TexturingRegs::FogMode::None) {
        f.push_back(N("fog:", static_cast<u32>(c.texture.fog_mode.Value())));
    }

    using Tev = Pica::TexturingRegs::TevStageConfig;
    u32 stages = 0;
    for (const auto& stage : regs.texturing.GetTevStages()) {
        const bool pass = stage.color_op == Tev::Operation::Replace &&
                          stage.alpha_op == Tev::Operation::Replace &&
                          stage.color_source1 == Tev::Source::Previous &&
                          stage.alpha_source1 == Tev::Source::Previous &&
                          stage.color_modifier1 == Tev::ColorModifier::SourceColor &&
                          stage.alpha_modifier1 == Tev::AlphaModifier::SourceAlpha &&
                          stage.color_scale == 0 && stage.alpha_scale == 0;
        if (pass) {
            continue;
        }
        stages++;
        f.push_back(N("tev:cop=", static_cast<u32>(stage.color_op.Value())));
        f.push_back(N("tev:aop=", static_cast<u32>(stage.alpha_op.Value())));
        const std::array color_sources{stage.color_source1.Value(), stage.color_source2.Value(),
                                       stage.color_source3.Value()};
        const std::array alpha_sources{stage.alpha_source1.Value(), stage.alpha_source2.Value(),
                                       stage.alpha_source3.Value()};
        for (u32 k = 0; k < OperandCount(stage.color_op); k++) {
            f.push_back(N("tev:src=", static_cast<u32>(color_sources[k])));
        }
        for (u32 k = 0; k < OperandCount(stage.alpha_op); k++) {
            f.push_back(N("tev:src=", static_cast<u32>(alpha_sources[k])));
        }
        if (stage.color_scale != 0 || stage.alpha_scale != 0) {
            f.push_back("tev:scale");
        }
    }
    f.push_back(N("tev:stages=", stages));
    if (c.texture.combiner_buffer_input != 0) {
        f.push_back("tev:buffer");
    }

    const auto& l = c.lighting;
    if (l.enable) {
        f.push_back(N("light:n=", l.src_num + 1));
        f.push_back(N("light:cfg=", static_cast<u32>(l.config.Value())));
        if (l.bump_mode != Pica::LightingRegs::LightingBumpMode::None) {
            f.push_back(N("light:bump=", static_cast<u32>(l.bump_mode.Value())));
        }
        if (l.clamp_highlights) {
            f.push_back("light:clamp");
        }
        if (l.enable_shadow) {
            f.push_back("light:shadow");
        }
        if (l.enable_primary_alpha || l.enable_secondary_alpha) {
            f.push_back("light:alpha");
        }
        const std::array luts{std::pair{"d0", l.lut_d0}, std::pair{"d1", l.lut_d1},
                              std::pair{"sp", l.lut_sp}, std::pair{"fr", l.lut_fr},
                              std::pair{"rr", l.lut_rr}, std::pair{"rg", l.lut_rg},
                              std::pair{"rb", l.lut_rb}};
        for (const auto& [name, lut] : luts) {
            if (lut.enable) {
                f.push_back(std::string{"light:lut="} + name + "/" +
                            std::to_string(static_cast<u32>(lut.type.Value())));
            }
        }
        for (u32 i = 0; i <= l.src_num && i < l.lights.size(); i++) {
            const auto& light = l.lights[i];
            if (light.directional) {
                f.push_back("light:directional");
            }
            if (!regs.lighting.IsSpotAttenDisabled(light.num)) {
                f.push_back("light:spot");
            }
            if (!regs.lighting.IsDistAttenDisabled(light.num)) {
                f.push_back("light:distance");
            }
            if (light.two_sided_diffuse) {
                f.push_back("light:twosided");
            }
            if (light.geometric_factor_0 || light.geometric_factor_1) {
                f.push_back("light:geometric");
            }
            if (light.shadow_enable) {
                f.push_back("light:shadowed");
            }
        }
    }
    if (c.proctex.enable) {
        f.push_back(N("proctex:cc=", static_cast<u32>(c.proctex.color_combiner.Value())));
        f.push_back(N("proctex:filter=", static_cast<u32>(c.proctex.lut_filter.Value())));
        if (c.proctex.noise_enable) {
            f.push_back("proctex:noise");
        }
    }
    return f;
}

void SigDraw(const Pica::RegsInternal& regs, bool accelerate) {
    SigRecorder& r = Sig();
    if (!r.file) {
        return;
    }
    const Pica::Shader::FSConfig config{regs};
    const auto& om = regs.framebuffer.output_merger;
    const u64 extra = static_cast<u64>(accelerate) |
                      static_cast<u64>(regs.pipeline.use_gs.Value()) << 1 |
                      static_cast<u64>(regs.pipeline.gs_config.mode.Value()) << 3 |
                      static_cast<u64>(regs.pipeline.triangle_topology.Value()) << 6 |
                      static_cast<u64>(om.depth_test_enable) << 8 |
                      static_cast<u64>(om.depth_test_func.Value()) << 9 |
                      static_cast<u64>(om.depth_write_enable) << 12 |
                      static_cast<u64>(om.stencil_test.enable) << 13 |
                      static_cast<u64>(om.stencil_test.func.Value()) << 14 |
                      static_cast<u64>(om.red_enable | om.green_enable << 1 |
                                       om.blue_enable << 2 | om.alpha_enable << 3)
                          << 17 |
                      static_cast<u64>(om.alpha_test.enable) << 21 |
                      static_cast<u64>(regs.framebuffer.framebuffer.color_format.Value()) << 22 |
                      static_cast<u64>(regs.framebuffer.framebuffer.depth_format.Value()) << 25 |
                      static_cast<u64>(regs.texturing.texture0_format.Value()) << 27 |
                      static_cast<u64>(regs.texturing.texture1_format.Value()) << 31 |
                      static_cast<u64>(regs.texturing.texture2_format.Value()) << 35 |
                      static_cast<u64>(regs.texturing.main_config.texture0_enable) << 39 |
                      static_cast<u64>(regs.texturing.main_config.texture1_enable) << 40 |
                      static_cast<u64>(regs.texturing.main_config.texture2_enable) << 41;
    const u64 key = Common::HashCombine(config.Hash(), extra);
    if (!r.features.contains(key)) {
        r.features.emplace(key, DrawFeatures(regs, config, accelerate));
    }
    r.frame_keys.insert(key);
    r.draws++;
    r.cpu_draws += accelerate ? 0 : 1;
}

void SigOp(const char* name) {
    SigRecorder& r = Sig();
    if (r.file) {
        r.frame_ops.insert(name);
    }
}

} // Anonymous namespace

void SigFrame(unsigned long long frame) {
    SigRecorder& r = Sig();
    if (!r.file) {
        return;
    }
    std::set<std::string> all = r.frame_ops;
    for (const u64 key : r.frame_keys) {
        const auto& features = r.features[key];
        all.insert(features.begin(), features.end());
    }
    std::fprintf(r.file, "sig frame=%llu draws=%llu cpu=%llu keys=%zu t=", frame,
                 static_cast<unsigned long long>(r.draws),
                 static_cast<unsigned long long>(r.cpu_draws), r.frame_keys.size());
    bool first = true;
    for (const std::string& feature : all) {
        std::fprintf(r.file, first ? "%s" : ";%s", feature.c_str());
        first = false;
    }
    first = true;
    std::fputs(" k=", r.file);
    for (const u64 key : r.frame_keys) {
        std::fprintf(r.file, first ? "%016llx" : ",%016llx", static_cast<unsigned long long>(key));
        first = false;
    }
    std::fputc('\\n', r.file);
    if (frame % 60 == 0) {
        std::fflush(r.file);
    }
    r.frame_keys.clear();
    r.frame_ops.clear();
    r.draws = 0;
    r.cpu_draws = 0;
}

bool RasterizerVulkan::Draw(bool accelerate, bool is_indexed) {
    MICROPROFILE_SCOPE(Vulkan_Drawing);
    SigDraw(regs, accelerate);
''')
rep('''bool RasterizerVulkan::AccelerateDisplayTransfer(const Pica::DisplayTransferConfig& config) {
''', '''bool RasterizerVulkan::AccelerateDisplayTransfer(const Pica::DisplayTransferConfig& config) {
    SigOp("op:transfer");
''')
rep('''bool RasterizerVulkan::AccelerateTextureCopy(const Pica::DisplayTransferConfig& config) {
''', '''bool RasterizerVulkan::AccelerateTextureCopy(const Pica::DisplayTransferConfig& config) {
    SigOp("op:texcopy");
''')
rep('''bool RasterizerVulkan::AccelerateFill(const Pica::MemoryFillConfig& config) {
''', '''bool RasterizerVulkan::AccelerateFill(const Pica::MemoryFillConfig& config) {
    SigOp("op:fill");
''')
open(p, 'w').write(s)
print('patched sig')
