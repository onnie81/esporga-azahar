# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Golden build only, after p_g_sig.py: probes for the explorer. Frames played between SigProbeBegin and SigProbeEnd
are not logged; SigProbeEnd returns how many pipeline configurations, plus twice the features, they reached that the
logged frames had not."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/video_core/renderer_vulkan/vk_rasterizer.cpp'
s = open(p).read()

def rep(a, b):
    global s
    assert s.count(a) == 1, (a[:60], s.count(a))
    s = s.replace(a, b)

rep('''    u64 draws{};
    u64 cpu_draws{};

    SigRecorder() {''', '''    u64 draws{};
    u64 cpu_draws{};
    bool probing{};
    std::unordered_set<u64> seen_keys;
    std::set<std::string> seen_features;
    std::unordered_set<u64> probe_keys;
    std::set<std::string> probe_features;

    SigRecorder() {''')
rep('''    std::set<std::string> all = r.frame_ops;
    for (const u64 key : r.frame_keys) {
        const auto& features = r.features[key];
        all.insert(features.begin(), features.end());
    }
''', '''    std::set<std::string> all = r.frame_ops;
    for (const u64 key : r.frame_keys) {
        const auto& features = r.features[key];
        all.insert(features.begin(), features.end());
    }
    if (r.probing) {
        r.probe_keys.insert(r.frame_keys.begin(), r.frame_keys.end());
        r.probe_features.insert(all.begin(), all.end());
        r.frame_keys.clear();
        r.frame_ops.clear();
        r.draws = 0;
        r.cpu_draws = 0;
        return;
    }
    r.seen_keys.insert(r.frame_keys.begin(), r.frame_keys.end());
    r.seen_features.insert(all.begin(), all.end());
''')
rep('''bool RasterizerVulkan::Draw(bool accelerate, bool is_indexed) {
    MICROPROFILE_SCOPE(Vulkan_Drawing);
    SigDraw(regs, accelerate);''', '''void SigProbeBegin() {
    SigRecorder& r = Sig();
    r.probing = true;
    r.probe_keys.clear();
    r.probe_features.clear();
    r.frame_keys.clear();
    r.frame_ops.clear();
}

unsigned SigProbeEnd() {
    SigRecorder& r = Sig();
    unsigned novelty = 0;
    for (const u64 key : r.probe_keys) {
        novelty += r.seen_keys.contains(key) ? 0 : 1;
    }
    for (const std::string& feature : r.probe_features) {
        novelty += r.seen_features.contains(feature) ? 0 : 2;
    }
    r.probing = false;
    r.frame_keys.clear();
    r.frame_ops.clear();
    r.draws = 0;
    r.cpu_draws = 0;
    return novelty;
}

void SigRewind(unsigned long long frame) {
    SigRecorder& r = Sig();
    r.frame_keys.clear();
    r.frame_ops.clear();
    r.draws = 0;
    r.cpu_draws = 0;
    if (r.file) {
        std::fprintf(r.file, "rewind frame=%llu\\n", frame);
        std::fflush(r.file);
    }
}

bool RasterizerVulkan::Draw(bool accelerate, bool is_indexed) {
    MICROPROFILE_SCOPE(Vulkan_Drawing);
    SigDraw(regs, accelerate);''')
open(p, 'w').write(s)
print('patched probe')
