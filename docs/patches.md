# Patches

Each patch is a Python script that edits an Azahar checkout: `python3 patches/<name>.py [<azahar checkout>]` (the
current directory when no checkout is given). A script fails, and changes nothing, when the code it expects is not
there. `build/build_core.sh` applies the first two groups and any extras you name.

## Save states from other builds

| Patch | What it does |
|---|---|
| `test_present.patch` | The present waits for the Vulkan worker, so a frontend that copies the image at once gets the whole frame. |
| `test_savestate.patch` | A save state from another commit of the same build loads, with a warning. |
| `p_ss_revision` | The same for trees whose state loading changed around the revision check. |
| `p_h_ssrev` | The same after the revision check moved (Azahar #3007). |
| `p_h_savestate_old` | The same for releases from before the build version in the state header. |

## Always applied

| Patch | What it does | Environment |
|---|---|---|
| `p_az_frames` | Buttons and holds by emulated frame. Fixed clock and deterministic async operations. | `AZAHAR_KEYS` `frame:button[*frames],...`, `AZAHAR_HOLDS` `frame,...`, `AZAHAR_HOLD_FILE`, `AZAHAR_FIXED_CLOCK` |
| `p_az_script2` | A save state at each hold. | `AZAHAR_STATE_DIR` |
| `p_msaa_env` | Anti-aliasing method after the core options are read: 1 x2, 2 x4, 3 x8, 4 x16. | `AZAHAR_MSAA` |
| `p_g_touch` | Touch and circle pad items in the key list: `frame:t<x>/<y>*frames`, `frame:a<x>/<y>*frames`, -32767..32767. | |
| `p_g_sig` | The PICA pipeline features each frame's draws used, one line a frame. | `AZAHAR_SIG_LOG` |
| `p_g_ticks` | With the fixed clock, the CPU tick counter also starts at a fixed value. | |
| `p_g_reload` | Loads a state file at the given frames. | `AZAHAR_RELOAD` `frame:path,...` |
| `p_g_probe` | Frames played as probes are not logged; ending a probe returns what it reached that was new. | |
| `p_g_explore` | Branching exploration, see [goldens.md](goldens.md). | `AZAHAR_EXPLORE` `probes,frames,until,seed`, `AZAHAR_EXPLORE_LOG`, `AZAHAR_EXPLORE_START`, `AZAHAR_EXPLORE_FROM`, `AZAHAR_EXPLORE_AVOID` |
| `p_g_crash` | When the emulated CPU faults, retro_run returns instead of retrying the faulting code, and the explorer is told. | |
| `p_g_nobar` | Stream buffers in host memory instead of the small device-local host-visible heap. Pictures do not depend on it. | `AZAHAR_NO_BAR` |
| `p_g_fsdelay` | With deterministic async operations, the emulated file delay no longer depends on host time. | |
| `p_h_perf` | The time each retro_run takes, `<frame> <microseconds>` a line. | `AZAHAR_PERF_LOG` |

## Measuring extras

| Patch | What it does | Environment |
|---|---|---|
| `p_h_shader_env` | Shader modes: async 0 stall, 1 skip, 2 interpreter; fragment interpreter on or off. | `AZAHAR_ASYNC_SHADERS`, `AZAHAR_FRAGMENT_INTERPRETER` |
| `p_h_app_env` | Settings the libretro core has no options for: render thread delay, 3DS GPU timings. | `AZAHAR_RENDER_DELAY_US`, `AZAHAR_GPU_TIMINGS` |
| `p_h_inflight` | A present waits for the GPU to finish the frame presented N frames before. | `AZAHAR_FRAMES_IN_FLIGHT` |
| `p_h_signals` | Save, load and reset at the start of given frames. | `AZAHAR_SIGNALS` `frame:save:slot,frame:load:slot,frame:reset` |
| `p_h_pinhot` | The emulation thread on some CPUs, every other thread on others; logs where busy threads ran. | `AZAHAR_PIN_HOT`, `AZAHAR_PIN_REST` |
| `p_h_prof` | CPU-time sampler between two frames, written to `prof.txt`. Linux and Android. | `AZAHAR_PROF` `from:to:hz`, `AZAHAR_PROF_OUT` |
| `p_h_wprof` | Wall-clock sampler of every thread, written to `wprof.txt`. | `AZAHAR_WPROF` `hz:last frame`, `AZAHAR_WPROF_OUT`, `AZAHAR_WPROF_THREADS` |

## Diagnostics

| Patch | What it does | Environment |
|---|---|---|
| `p_d_stall` | After `p_h_wprof`: writes `wprof.txt` once when no frame has started for that long. | `AZAHAR_WPROF_STALL_MS` |
| `p_d_gtrace` | Timestamps of the handoffs between the guest and the GPU thread, frames 100 to 300, and per-thread scheduler counters, in `trace.txt`. For trees with the GPU thread. | `AZAHAR_TRACE` |
| `p_d_spinlog` | Every window of the GPU queue's spin rule in the log: whether the guest spun, the GPU thread's run queue wait and wakes, the window length. For trees with that rule. | `AZAHAR_GPU_STATS` |
| `p_d_vsdump` | Every distinct vertex program, its code, swizzle data, entry point and folded bools, once, in the log. For studying the shader generator offline. | |

`p_h_perf`, `p_h_prof`, `p_h_wprof` and `p_d_gtrace` write beside `AZAHAR_PERF_LOG`.
