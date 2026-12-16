# Regression harness

The harness follows Azahar upstream. It builds the harness core of each new release and of master once a week, plays
every golden state with each core on each platform in the Esporga runner, compares the pictures with a reference and
times the frames. Results go into an SQLite database, and `site/h_site.py` writes a static website from it.

## Requirements

- Python 3 with numpy, Pillow and jinja2.
- git, and what `build/build_core.sh linux` needs.
- The Esporga runner built for Linux, from the esporga-runner repo.
- Goldens made with `goldens/` (see [goldens.md](goldens.md)), and the ROM folder they were made from.
- Optional: the GitHub CLI `gh`, signed in. The compare page uses it to count the commits between two builds.

## Settings

Everything is set through environment variables. Relative paths are taken from the current directory.

| Variable | Default | What |
|---|---|---|
| `REGRESS_DIR` | `regress` | Holds the database, cores, runs and site unless set below. |
| `REGRESS_DB` | `$REGRESS_DIR/results.db` | The results database. |
| `REGRESS_CORES` | `$REGRESS_DIR/cores` | One directory per build: `azahar_libretro.so` and `build.json`. |
| `REGRESS_RUNS` | `$REGRESS_DIR/runs` | Pictures, differences and logs of each run. |
| `REGRESS_SITE` | `$REGRESS_DIR/site` | Where `h_site.py` writes the website. |
| `REGRESS_TREE` | `$REGRESS_DIR/azahar` | The Azahar checkout the monitor builds in. It is cloned when missing. |
| `REGRESS_UPSTREAM` | `https://github.com/azahar-emu/azahar` | The repository the monitor follows. |
| `REGRESS_PLATFORMS` | `harness/platforms.json` | The platforms. |
| `REGRESS_ANCHOR` | `2127.0.1` | The build every timing is measured against. |
| `REGRESS_GOLDEN_CORE` | `$REGRESS_CORES/golden` | The core the goldens were made with. |
| `REGRESS_SCRATCH` | `/dev/shm` | Per-slot scratch files and shader caches. |
| `H_REPS` | `5` | Warm rounds per group. |
| `ESPORGA_GOLDENS` | `goldens` | The goldens. |
| `ESPORGA_ROMS` | `roms` | Your ROM folder. The manifests name the ROMs relative to it. |
| `ESPORGA_RUNNER` | `esporga_runner` | The runner binary. |

## Cores

Each build is a directory in `REGRESS_CORES` named after the build: the release tag, or `master-<sha>` for master.
Two builds are special:

- `golden` is the core the goldens were made with. On platforms that have no goldens of their own, its pictures are
  the reference.
- The anchor (`REGRESS_ANCHOR`) is a fixed build that runs next to every timed group. Frame times are given as a ratio
  to it, so a slower or busier host does not show up as a regression. The default is a release the monitor builds
  anyway; any core that loads the golden states works.

A core built by hand goes in the same place: `build/build_core.sh linux azahar regress/cores/mybuild`.

## The monitor

```
python3 harness/h_monitor.py --dry
python3 harness/h_monitor.py --loop 3600
```

`--dry` prints the builds it would make and changes nothing. Each pass:

1. Lists the tags and master of `REGRESS_UPSTREAM` with `git ls-remote`.
2. Builds every release from 2125.0 on (the first with the libretro core) that is not in the database yet, newest
   first. `--releases N` limits it to the newest N.
3. Builds master as `master-<sha>` when the last master build is a week old or more. The new master supersedes the
   previous one: its jobs still queued are marked `superseded`.
4. Queues jobs, one per golden state, platform and configuration:
   - releases: `x1`, `x2` and `msaa4` on `nvidia`, `x1` on the other platforms, priority 2;
   - master: `x1` on every platform, priority 3;
   - the golden core: `x1` on every platform whose reference is the golden core, priority 4.
   States added since a build was queued are queued too. Platforms not in `platforms.json` are skipped. The lists are
   at the top of `h_monitor.py`.
5. Writes the site again.

Builds whose save state format cannot load the golden states go in `$REGRESS_DIR/blocked_builds.txt`, one name a
line. Their jobs are queued as `blocked`.

To queue jobs by hand: `python3 harness/h_enqueue.py <build> <platforms> <configs> [games N|all] [priority]`, for
example `h_enqueue.py mybuild nvidia,lavapipe x1`. A core built by hand is added to `builds`, and so to the site,
with `h_monitor.py --add mybuild [release|commit]`.

## Platforms

`harness/platforms.json` lists the platforms. Fields:

| Field | What |
|---|---|
| `name`, `kind`, `gpu`, `driver` | Shown on the site. |
| `pictures` | 0 when the driver draws nothing (a no-op DRM shim). Then only the trace and warnings are kept. |
| `reference` | `goldens` compares with the golden pictures and masks; `golden-core` with the golden core's pictures on the same platform. |
| `timed` | false for platforms too slow to time. They play the state once, without the anchor. |
| `limit` | Seconds before a run counts as a hang. |
| `env` | Environment of the runner. `$VARS` are expanded; `{trace}` is the trace file of the run. |
| `warnings` | A pattern counted in the run log. |

The Mesa platforms in the file point at your own Mesa builds through `$MESA_BUILD`, `$MESA_PAN_BUILD` and
`$MESA_SW_BUILD`.

## Workers and jobs

```
WORKER_CPUS=40-52 python3 harness/h_worker.py 1
```

A worker takes the queued job with the highest priority, together with the queued jobs of every other build on the
same state, platform and configuration, and runs them as one group with `h_job.py --group`. Give each worker its own
slot number and its own CPUs (`WORKER_CPUS`); `WORKER_PLATFORMS` limits a worker to some platforms. Output goes to
`$REGRESS_DIR/_worker.log`.

Each run starts the game fresh, loads the state at frame 30, takes pictures at frames 40 and 70 and, on timed
platforms, times the frames up to 670. A timed group runs:

1. the anchor and then each build once with empty shader caches (the cold round; the golden core first);
2. `H_REPS` warm rounds, each build from its own shader caches, in a new random order, with an anchor run before each
   round and after the last.

The first run of each build records the result and keeps its pictures. The warm runs give the build's median frame
time and its ratio to the anchor, with a 95% bootstrap interval.

`python3 harness/h_job.py <job id> <slot>` runs one job once, without the anchor.

To stop: create `$REGRESS_DIR/_stop` and the workers exit when the queue is empty, or run
`python3 harness/stop_workers.py` to stop them and their runs now. It stops only the workers of the same
`REGRESS_DIR`; `--dry` lists them.

## Database

| Table | What |
|---|---|
| `builds` | One row per build: ref, commit, date, kind (`release` or `commit`), build status, patches that failed. |
| `platforms` | The platforms, copied from `platforms.json`. |
| `states` | The golden states: game, frame, title, number of PICA features, configurations. |
| `jobs` | One row per build, platform, configuration and state. Status `queued`, `running`, `done`, `error`, `blocked` or `superseded`. |
| `results` | The result of each job: status, pixels that differ 10 and 40 frames after the load, frame times, ratio to the anchor with its interval, cold frame times, render passes per frame, warnings. |
| `runs` | Every timed run of every group, the anchor's included. |

A result's status is `ok`, `differs`, `no rom`, `load failed`, `core died`, `cpu fault` or `hang`.

`python3 harness/h_summary.py [--json]` prints a summary per build. `python3 harness/h_perf.py <A> <B> [platform]`
compares the timing of two builds.

## The site

```
python3 site/h_site.py
```

writes the site to `REGRESS_SITE`: an index of releases, a page per build against the one before, a page per game and a
compare page. The monitor runs it after each pass. The columns are `CELLS` and `PLATS` at the top of `site/h_site.py`.

Serve it on 127.0.0.1 only and reach it through a Cloudflare tunnel. Do not open ports 80 or 443 on the host.

```
python3 -m http.server 8080 --bind 127.0.0.1 --directory regress/site
cloudflared tunnel run regress
```

with the tunnel's ingress pointing at the local server:

```
ingress:
  - hostname: regress.example.org
    service: http://127.0.0.1:8080
  - service: http_status:404
```
