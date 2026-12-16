# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Golden build only, after p_g_touch.py, p_g_reload.py and p_g_probe.py: the frame script can explore. With
AZAHAR_EXPLORE="<probes>,<frames>,<until>,<seed>" every hold up to <until> is a checkpoint: the state is kept in
memory, and that many input patterns of <frames> frames, each repeated up to the next hold, are played from it; the one
that reached the most pipeline configurations and features not seen before, then the picture least like the pictures
of the holds (the harness scores it when the hold file says "p<probe>"), is played for real. A pattern that faults the
emulated CPU is never chosen; if the real play faults all the same, the checkpoint is loaded again and the next best
played. Holds, AZAHAR_KEYS and the log count the frames played for real. AZAHAR_EXPLORE_LOG gets the input played for real, one
AZAHAR_KEYS item per line, and <log>.choices what each checkpoint tried. AZAHAR_EXPLORE_FROM=<hold> goes on from the
state of that hold, loaded by AZAHAR_RELOAD, without the patterns named in AZAHAR_EXPLORE_AVOID there; <log>.probe
says what is being played. Before AZAHAR_EXPLORE_START the checkpoints only save and load the state, and AZAHAR_KEYS
alone is played. With 0 probes the keys are replayed with the
same state round trips."""
import os
import sys

if len(sys.argv) > 1:
    os.chdir(sys.argv[1])

p = 'src/citra_libretro/environment.cpp'
s = open(p).read()

def rep(a, b, n=1):
    global s
    assert s.count(a) == n, (a[:60], s.count(a))
    s = s.replace(a, b)

rep('''namespace Vulkan {
void SigFrame(unsigned long long frame);
}
''', '''#include <array>
#include <optional>
#include <random>

namespace Vulkan {
void SigFrame(unsigned long long frame);
void SigProbeBegin();
unsigned SigProbeEnd();
void SigRewind(unsigned long long frame);
}
''')

a = s.index('void ScriptBeginFrame() {')
b = s.index('int16_t CheckInput(unsigned port')
body = s[a:b]
reload_start = body.index('    if (const char* env = std::getenv("AZAHAR_RELOAD")) {')
reload_end = body.index('    if (std::find(script.holds.begin()')
reload = body[reload_start:reload_end]
loaded = '''                const bool ok = retro_unserialize(data.data(), data.size());
'''
assert reload.count(loaded) == 1
reload = reload.replace(loaded, loaded + '''                if (ok && GetExplorer().resume_at != 0) {
                    GetExplorer().logical = GetExplorer().resume_at - 1;
                    ::Vulkan::SigRewind(GetExplorer().resume_at);
                }
''')
hold = body[reload_end:body.rindex('}')]
hold = hold.replace('script.frame', 'frame')

new = '''namespace {

struct Explorer {
    bool on = false;
    unsigned probes = 4;
    u64 probe_frames = 120;
    u64 until = 7200;
    std::mt19937 rng;
    std::string log_path;
    u64 logical = 0;
    u64 checkpoint_at = 0;
    u64 span = 0;
    u64 resume_at = 0;
    u64 start = 0;
    std::string avoid = ",";
    bool probing = false;
    bool crashed = false;
    bool dead = false;
    std::size_t chosen = 0;
    std::size_t probe = 0;
    u64 probe_at = 0;
    std::vector<u8> checkpoint;
    std::vector<ScriptKey> committed;
    std::vector<std::vector<ScriptKey>> bursts;
    std::vector<std::string> names;
    std::vector<long> scores;

    Explorer() {
        const char* env = std::getenv("AZAHAR_EXPLORE");
        if (env == nullptr) {
            return;
        }
        unsigned long long n = 4, f = 120, last = 7200, seed = 1;
        std::sscanf(env, "%llu,%llu,%llu,%llu", &n, &f, &last, &seed);
        on = true;
        probes = static_cast<unsigned>(n);
        probe_frames = std::max<u64>(f, 1);
        until = last;
        rng.seed(static_cast<u32>(seed));
        if (const char* path = std::getenv("AZAHAR_EXPLORE_LOG")) {
            log_path = path;
        }
        if (const char* from = std::getenv("AZAHAR_EXPLORE_FROM")) {
            resume_at = std::strtoull(from, nullptr, 10);
        }
        if (const char* first = std::getenv("AZAHAR_EXPLORE_START")) {
            start = std::strtoull(first, nullptr, 10);
        }
        if (const char* names = std::getenv("AZAHAR_EXPLORE_AVOID")) {
            avoid += std::string(names) + ",";
        }
    }
};

Explorer& GetExplorer() {
    static Explorer explorer;
    return explorer;
}

struct InputView {
    const std::vector<ScriptKey>* keys;
    u64 frame;
};

InputView GetInputView() {
    const Script& script = GetScript();
    const Explorer& ex = GetExplorer();
    if (!ex.on) {
        return {&script.keys, script.frame};
    }
    if (ex.probing) {
        return {&ex.bursts[ex.probe], script.frame - ex.probe_at};
    }
    return {&ex.committed, ex.logical};
}

std::string KeyText(const ScriptKey& key) {
    const std::string at = std::to_string(key.from) + ":";
    const std::string length = "*" + std::to_string(key.to - key.from);
    if (key.kind == 0) {
        return at + std::to_string(key.id) + length;
    }
    return at + (key.kind == 1 ? "t" : "a") + std::to_string(key.x) + "/" + std::to_string(key.y) +
           length;
}

std::vector<ScriptKey> MakeBurst(std::mt19937& rng, unsigned type, u64 length, std::string& name) {
    constexpr unsigned A = 8, B = 0, START = 3, UP = 4, DOWN = 5, LEFT = 6, RIGHT = 7, X = 9, Y = 1;
    constexpr std::array<std::pair<int, int>, 5> touches{
        {{0, 16384}, {0, 26000}, {0, 6500}, {-16000, 16384}, {16000, 16384}}};
    constexpr std::array<std::pair<int, int>, 8> sticks{{{0, -32767},
                                                         {0, 32767},
                                                         {-32767, 0},
                                                         {32767, 0},
                                                         {23000, -23000},
                                                         {-23000, 23000},
                                                         {23000, 23000},
                                                         {-23000, -23000}}};
    constexpr std::array actions{A, B, Y, X};
    const auto press = [](u64 at, unsigned id, u64 frames) { return ScriptKey{at, at + frames, id}; };
    switch (type) {
    case 0:
        name = "confirm";
        return {press(0, A, 6), press(45, A, 6)};
    case 1:
        name = "start";
        return {press(0, START, 6), press(45, A, 6)};
    case 2:
        name = "down";
        return {press(0, DOWN, 6), press(30, A, 6)};
    case 3:
        name = "right";
        return {press(0, RIGHT, 6), press(30, A, 6)};
    case 4:
        name = "up";
        return {press(0, UP, 6), press(30, A, 6)};
    case 5: {
        const auto [x, y] = touches[rng() % touches.size()];
        name = "touch" + std::to_string(x) + "/" + std::to_string(y);
        return {ScriptKey{0, 6, 0, 1, x, y}, press(45, A, 6)};
    }
    case 6: {
        const auto [x, y] = sticks[rng() % sticks.size()];
        name = "move" + std::to_string(x) + "/" + std::to_string(y);
        return {ScriptKey{0, length, 0, 2, x, y}, press(20, actions[rng() % actions.size()], 8),
                press(60, actions[rng() % actions.size()], 8)};
    }
    case 7:
        name = "back";
        return {press(0, B, 6), press(45, A, 6)};
    case 9:
        name = "left";
        return {press(0, A, 6), press(40, LEFT, 6), press(70, A, 6)};
    default:
        name = "wait";
        return {};
    }
}

void Hold(Script& script, u64 frame) {
''' + hold + '''}

void WriteKeys(const Explorer& ex) {
    if (ex.log_path.empty()) {
        return;
    }
    {
        std::ofstream log{ex.log_path + ".tmp"};
        for (const ScriptKey& key : ex.committed) {
            log << KeyText(key) << "\\n";
        }
    }
    std::filesystem::rename(ex.log_path + ".tmp", ex.log_path);
}

void Note(const Explorer& ex, const std::string& line) {
    if (!ex.log_path.empty()) {
        std::ofstream choices{ex.log_path + ".choices", std::ios::app};
        choices << line << "\\n";
    }
}

long AskPicture(const Script& script, std::size_t probe) {
    if (script.hold_file.empty()) {
        return 0;
    }
    const std::string answer = script.hold_file + ".score";
    std::filesystem::remove(answer);
    {
        std::ofstream file{script.hold_file + ".tmp"};
        file << "p" << probe;
    }
    std::filesystem::rename(script.hold_file + ".tmp", script.hold_file);
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(30);
    while (std::filesystem::exists(script.hold_file) &&
           std::chrono::steady_clock::now() < deadline) {
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
    long score = 0;
    std::ifstream file{answer};
    file >> score;
    return score;
}

/// A pattern repeated over a span of frames
std::vector<ScriptKey> Repeat(const std::vector<ScriptKey>& pattern, u64 period, u64 span) {
    std::vector<ScriptKey> keys;
    for (u64 at = 0; at < span; at += period) {
        for (ScriptKey key : pattern) {
            key.from += at;
            key.to = std::min(key.to + at, span);
            if (key.from < key.to) {
                keys.push_back(key);
            }
        }
    }
    return keys;
}

/// What is being played, for a restart after the process dies
void Mark(const Explorer& ex) {
    if (ex.log_path.empty()) {
        return;
    }
    std::ofstream mark{ex.log_path + ".probe", std::ios::trunc};
    mark << ex.logical << " "
         << (ex.probing ? ex.names[ex.probe].substr(0, ex.names[ex.probe].find_first_of("-0123456789"))
                        : std::string("played"))
         << std::endl;
}

void Commit(Script& script, Explorer& ex, std::size_t chosen) {
    ex.chosen = chosen;
    std::vector<ScriptKey> played;
    for (ScriptKey key : ex.bursts[chosen]) {
        key.from += ex.logical;
        key.to += ex.logical;
        played.push_back(key);
    }
    ex.committed.insert(ex.committed.end(), played.begin(), played.end());
    WriteKeys(ex);
    Mark(ex);
    std::string line = std::to_string(ex.logical);
    for (std::size_t i = 0; i < ex.names.size(); i++) {
        line += " " + ex.names[i] + "=" + std::to_string(ex.scores[i]) + (i == chosen ? "*" : "");
    }
    Note(ex, line);
}

/// The best burst not yet excluded, or none when every one faulted
std::optional<std::size_t> Best(Explorer& ex) {
    long best = -1;
    std::vector<std::size_t> top;
    for (std::size_t i = 0; i < ex.scores.size(); i++) {
        if (ex.scores[i] > best) {
            best = ex.scores[i];
            top.clear();
        }
        if (ex.scores[i] == best && best >= 0) {
            top.push_back(i);
        }
    }
    if (top.empty()) {
        return std::nullopt;
    }
    return top[ex.rng() % top.size()];
}

} // namespace

void ScriptCrashed() {
    Explorer& ex = GetExplorer();
    static unsigned reported = 0;
    if (!ex.crashed && reported < 20) {
        reported++;
        std::fprintf(stderr, "[crash] frame %llu%s\\n", static_cast<unsigned long long>(ex.logical),
                     ex.probing ? " probing" : "");
    }
    ex.crashed = true;
}

void ScriptBeginFrame() {
    Script& script = GetScript();
    Explorer& ex = GetExplorer();
    ::Vulkan::SigFrame(ex.on ? ex.logical : script.frame);
    ++script.frame;
''' + reload + '''    if (!ex.on) {
        Hold(script, script.frame);
        return;
    }
    if (!ex.probing) {
        if (ex.crashed && !ex.dead) {
            ex.crashed = false;
            std::optional<std::size_t> next;
            if (ex.checkpoint_at != 0 && ex.chosen < ex.scores.size()) {
                ex.scores[ex.chosen] = -1;
                next = Best(ex);
            }
            if (!next) {
                ex.dead = true;
                Note(ex, std::to_string(ex.logical) + " crashed");
            } else {
                Note(ex, std::to_string(ex.logical) + " crashed, again from " +
                             std::to_string(ex.checkpoint_at));
                retro_unserialize(ex.checkpoint.data(), ex.checkpoint.size());
                ex.logical = ex.checkpoint_at;
                ::Vulkan::SigRewind(ex.logical);
                std::erase_if(ex.committed,
                              [&](const ScriptKey& key) { return key.from >= ex.logical; });
                for (ScriptKey& key : ex.committed) {
                    key.to = std::min(key.to, ex.logical);
                }
                Commit(script, ex, *next);
                return;
            }
        }
        ++ex.logical;
        if (ex.logical == 1) {
            ex.committed = script.keys;
            WriteKeys(ex);
        }
        const bool checkpoint =
            !ex.dead && ex.logical <= ex.until &&
            (ex.logical == ex.resume_at ||
             std::find(script.holds.begin(), script.holds.end(), ex.logical) != script.holds.end());
        Hold(script, ex.logical);
        if (!checkpoint) {
            return;
        }
        const std::size_t size = retro_serialize_size();
        ex.checkpoint.resize(size);
        if (size == 0 || !retro_serialize(ex.checkpoint.data(), size)) {
            return;
        }
        ex.checkpoint_at = ex.logical;
        if (ex.probes == 0 || ex.logical < ex.start) {
            retro_unserialize(ex.checkpoint.data(), ex.checkpoint.size());
            return;
        }
        std::vector<unsigned> types{1, 2, 3, 4, 5, 6, 7, 8, 9};
        std::shuffle(types.begin(), types.end(), ex.rng);
        types.insert(types.begin(), 0);
        if (ex.logical == ex.resume_at) {
            std::erase_if(types, [&](unsigned type) {
                std::string name;
                std::mt19937 scratch;
                MakeBurst(scratch, type, 1, name);
                name = name.substr(0, name.find_first_of("-0123456789"));
                return ex.avoid.find("," + name + ",") != std::string::npos;
            });
        }
        types.resize(std::min<std::size_t>(ex.probes, types.size()));
        ex.bursts.clear();
        ex.names.clear();
        ex.scores.clear();
        u64 next = 0;
        for (const u64 hold : script.holds) {
            if (hold > ex.logical && (next == 0 || hold < next)) {
                next = hold;
            }
        }
        ex.span = next != 0 && next <= ex.until ? next - ex.logical : ex.probe_frames;
        for (const unsigned type : types) {
            std::string name;
            ex.bursts.push_back(
                Repeat(MakeBurst(ex.rng, type, ex.probe_frames, name), ex.probe_frames, ex.span));
            ex.names.push_back(name);
        }
        if (types.empty()) {
            ex.bursts.push_back({});
            ex.names.push_back("wait");
        }
        ex.probe = 0;
        ex.probe_at = script.frame;
        ex.probing = true;
        ex.crashed = false;
        Mark(ex);
        ::Vulkan::SigProbeBegin();
        return;
    }
    if (!ex.crashed && script.frame - ex.probe_at < ex.span) {
        return;
    }
    const long pipeline = static_cast<long>(::Vulkan::SigProbeEnd());
    ex.scores.push_back(ex.crashed ? -1 : pipeline * 10 + AskPicture(script, ex.probe));
    ex.crashed = false;
    retro_unserialize(ex.checkpoint.data(), ex.checkpoint.size());
    if (++ex.probe < ex.bursts.size()) {
        ex.probe_at = script.frame;
        Mark(ex);
        ::Vulkan::SigProbeBegin();
        return;
    }
    ex.probing = false;
    const std::optional<std::size_t> chosen = Best(ex);
    if (!chosen) {
        ex.names.push_back("wait");
        ex.bursts.push_back({});
        ex.scores.push_back(0);
    }
    Commit(script, ex, chosen ? *chosen : ex.bursts.size() - 1);
}

'''
s = s[:a] + new + s[b:]

c = s.index('int16_t CheckInput(unsigned port')
d = s.index('    return input_state_cb(port, device, index, id);', c)
check = s[c:d]
assert check.count('const Script& script = GetScript();') == 2
check = check.replace('const Script& script = GetScript();', 'const InputView view = GetInputView();')
check = check.replace('script.keys', '*view.keys').replace('script.frame', 'view.frame')
assert 'script' not in check
s = s[:c] + check + s[d:]
open(p, 'w').write(s)
print('patched explore')
