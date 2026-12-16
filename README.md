# esporga-azahar

Harness patches for the Azahar libretro core, a script that builds the patched core, the pipeline that makes the
golden save states and pictures Esporga tests cores against, and the regression harness that tests every Azahar
release and master against them.

The patches change a checkout of [Azahar](https://github.com/azahar-emu/azahar). A core built from it is Azahar and
is licensed under the GPLv3 or later, like Azahar. The scripts in this repository are MIT licensed.

## Contents

| Path | What |
|---|---|
| `patches/` | One script per change to the Azahar tree. See [docs/patches.md](docs/patches.md). |
| `build/build_core.sh` | Builds the patched core for Linux x86_64, Android arm64-v8a or Windows x86_64. |
| `goldens/` | Exploration, choice of states, goldens, key replay and manifest. See [docs/goldens.md](docs/goldens.md). |
| `harness/` | Upstream monitor, job queue, workers and results database. See [docs/harness.md](docs/harness.md). |
| `site/` | Static website of the harness results. |
| `tests/homebrew.sh` | The golden pipeline on a public-domain homebrew. |

## Building a core

```
git clone --recursive https://github.com/azahar-emu/azahar
build/build_core.sh linux azahar out/linux
```

The checkout must have no changes: the patches are applied to it and undone after the build, so give the script a
checkout of its own. The result is `out/linux/azahar_libretro.so` with `build.json` (commit, date, status, build time,
patches applied and failed) and `build.log`.

Extra patches go after the output directory, by name or path:

```
build/build_core.sh linux azahar out/linux p_h_shader_env p_h_app_env p_h_inflight
```

| Platform | Needs |
|---|---|
| `linux` | cmake, a C++20 compiler, Python 3; ninja if present. |
| `android` | `ANDROID_NDK` set to an NDK root (r28 is what the cores are built with). |
| `windows` | mingw-w64 with posix threads (`x86_64-w64-mingw32-g++-posix`). |

`REF` checks out a commit, tag or branch first, fetching it when needed. `BUILD_DIR`, `JOBS`, `KEEP_SYMBOLS` and
`EXTRA_CMAKE` are described at the top of the script. A patch that does not apply to the checkout is listed under
`patches_failed` and the build goes on; older releases lack some of the code the patches change.

## Making goldens

The pipeline runs games in the Esporga runner (the esporga-runner repository) with a core from `build_core.sh`, on
your own game dumps:

```
python3 goldens/game.py --runner esporga_runner --core out/linux/azahar_libretro.so \
    --roms ~/3ds --goldens ~/goldens "Some Game.cci"
python3 goldens/batch.py --runner esporga_runner --core out/linux/azahar_libretro.so \
    --roms ~/3ds --goldens ~/goldens --jobs 4
```

It needs Python 3 with numpy and Pillow, and a Vulkan device. [docs/goldens.md](docs/goldens.md) describes the
method, the key files for games with hard menus, and the golden directory and manifest format.

## Regression harness

```
python3 harness/h_monitor.py --loop 3600
WORKER_CPUS=40-52 python3 harness/h_worker.py 1
```

The monitor builds each new release and master once a week and queues their jobs; workers play the golden states in
the runner and store the results. It needs Python 3 with numpy, Pillow and jinja2. [docs/harness.md](docs/harness.md)
describes the settings, the platforms, the database and how to serve the site.

## Checking it

```
DEVKITPRO=/opt/devkitpro tests/homebrew.sh esporga_runner out/linux/azahar_libretro.so /tmp/homebrew
```

builds the particles example from devkitPro's 3ds-examples and runs the whole golden pipeline on it.
