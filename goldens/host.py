# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""Runs a harness core in the headless Esporga runner: one game from boot for a number of frames, with the frame
script set through the environment, pictures at given frames and the save files carried in and out."""
import os
import shutil
import subprocess
import tempfile
import time

SAVE_DIRS = ('sdmc', 'nand', 'sysdata')


class Host:
    def __init__(self, runner, core, system=None, saves=None, timeout=3600, stall=120, env=None, scratch=None):
        self.runner = runner
        self.core = core
        self.system = system
        self.saves = saves
        self.timeout = timeout
        self.stall = stall
        self.env = dict(env or {})
        self.scratch = scratch
        self.returncode = None

    def run(self, rom, frames, env=None, shots=None, saves_from=None, saves_to=None, options=None, log=None,
            watch=None, cache=None, timeout=None):
        """Plays <frames> frames. shots maps a frame to a PNG path: the picture shown when that frame starts.
        saves_from holds sdmc, nand and sysdata to start with (default: the host's); saves_to gets them after the run.
        watch is a file the run writes as it goes; when it stays unchanged for the stall time the run is stopped.
        cache is ('cold', dir): Azahar's and the driver's shader caches start empty and are kept in dir after the
        run, or ('warm', dir): they start as dir holds them. Without it the driver keeps its own cache.
        Returns 'ok', 'died', 'stalled' or 'timeout'; returncode is the runner's exit code, negative for a signal."""
        home = tempfile.mkdtemp(prefix='esporga-run-', dir=self.scratch)
        self.returncode = None
        try:
            system = self.system or os.path.join(home, 'system')
            os.makedirs(system, exist_ok=True)
            saves = os.path.join(home, 'saves', 'Azahar')
            os.makedirs(os.path.join(saves, 'cheats'))
            source = saves_from or self.saves
            for d in SAVE_DIRS:
                if source and os.path.isdir(os.path.join(source, d)):
                    shutil.copytree(os.path.join(source, d), os.path.join(saves, d), symlinks=True)
            cmd = [self.runner, '--core', self.core, '--rom', rom, '--system', system,
                   '--saves', os.path.join(home, 'saves'), '--frames', str(frames)]
            for k, v in (options or {}).items():
                cmd += ['--option', f'{k}={v}']
            for f, path in sorted((shots or {}).items()):
                os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
                cmd += ['--shot', f'{f}:{path}']
            full = dict(os.environ, AZAHAR_FIXED_CLOCK='1', AZAHAR_NO_BAR='1')
            full.update(self.env)
            full.update({k: str(v) for k, v in (env or {}).items() if v is not None})
            for k in [k for k, v in (env or {}).items() if v is None]:
                full.pop(k, None)
            drv = os.path.join(home, 'drvcache')
            if cache:
                mode, cdir = cache
                if mode == 'warm' and os.path.isdir(os.path.join(cdir, 'drvcache')):
                    shutil.copytree(os.path.join(cdir, 'drvcache'), drv)
                else:
                    os.makedirs(drv)
                if mode == 'warm' and os.path.isdir(os.path.join(cdir, 'shaders')):
                    shutil.copytree(os.path.join(cdir, 'shaders'), os.path.join(saves, 'shaders'))
                full.update(MESA_SHADER_CACHE_DIR=drv, MESA_SHADER_CACHE_MAX_SIZE='8G', __GL_SHADER_DISK_CACHE_PATH=drv,
                            __GL_SHADER_DISK_CACHE='1', __GL_SHADER_DISK_CACHE_SKIP_CLEANUP='1')
                full.pop('MESA_SHADER_CACHE_DISABLE', None)
            out = open(log, 'w') if log else subprocess.DEVNULL
            try:
                p = subprocess.Popen(cmd, env=full, stdout=out, stderr=subprocess.STDOUT)
                result = self._wait(p, watch, timeout or self.timeout)
                self.returncode = p.returncode
            finally:
                if log:
                    out.close()
            if cache and cache[0] == 'cold':
                shutil.rmtree(cache[1], ignore_errors=True)
                os.makedirs(cache[1])
                shutil.copytree(drv, os.path.join(cache[1], 'drvcache'))
                if os.path.isdir(os.path.join(saves, 'shaders')):
                    shutil.copytree(os.path.join(saves, 'shaders'), os.path.join(cache[1], 'shaders'))
            if saves_to:
                os.makedirs(saves_to, exist_ok=True)
                for d in SAVE_DIRS:
                    shutil.rmtree(os.path.join(saves_to, d), ignore_errors=True)
                    if os.path.isdir(os.path.join(saves, d)):
                        shutil.copytree(os.path.join(saves, d), os.path.join(saves_to, d), symlinks=True)
            return result
        finally:
            shutil.rmtree(home, ignore_errors=True)

    def _wait(self, p, watch, timeout):
        start = time.time()
        while True:
            try:
                rc = p.wait(timeout=0.2)
                return 'ok' if rc == 0 else 'died'
            except subprocess.TimeoutExpired:
                pass
            now = time.time()
            if now - start > timeout:
                result = 'timeout'
            elif watch and self.stall and os.path.exists(watch) and now - os.path.getmtime(watch) > self.stall:
                result = 'stalled'
            else:
                continue
            p.kill()
            p.wait()
            return result


def from_args(args):
    return Host(args.runner, args.core, system=args.system, saves=args.saves, timeout=args.timeout, stall=args.stall)


def add_arguments(parser):
    parser.add_argument('--runner', default=os.environ.get('ESPORGA_RUNNER', 'esporga_runner'),
                        help='the Esporga runner binary (env ESPORGA_RUNNER)')
    parser.add_argument('--core', default=os.environ.get('ESPORGA_CORE'),
                        help='a harness core, azahar_libretro.so (env ESPORGA_CORE)')
    parser.add_argument('--system', default=os.environ.get('ESPORGA_SYSTEM'),
                        help='the core system directory (env ESPORGA_SYSTEM)')
    parser.add_argument('--saves', default=os.environ.get('ESPORGA_SAVES'),
                        help='sdmc, nand and sysdata to start games with, for games that need them (env ESPORGA_SAVES)')
    parser.add_argument('--timeout', type=int, default=int(os.environ.get('ESPORGA_TIMEOUT', 3600)),
                        help='seconds one run may take')
    parser.add_argument('--stall', type=int, default=120, help='seconds without a new frame logged before a run is stopped')
