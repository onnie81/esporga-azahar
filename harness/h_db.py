# Copyright © 2026 Danele Murua
# SPDX-License-Identifier: MIT
"""The results database of the regression harness (SQLite), and where the harness keeps everything:
REGRESS_DIR (default ./regress) holds the database, the cores, the runs and the site unless their own variables say
otherwise; ESPORGA_GOLDENS and ESPORGA_ROMS are the goldens and your ROM folder, as for the golden pipeline."""
import json, os, sqlite3, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIR = os.path.abspath(os.environ.get('REGRESS_DIR', 'regress'))
DB = os.environ.get('REGRESS_DB', os.path.join(DIR, 'results.db'))
CORES = os.environ.get('REGRESS_CORES', os.path.join(DIR, 'cores'))
RUNS = os.environ.get('REGRESS_RUNS', os.path.join(DIR, 'runs'))
SITE = os.environ.get('REGRESS_SITE', os.path.join(DIR, 'site'))
TREE = os.environ.get('REGRESS_TREE', os.path.join(DIR, 'azahar'))
GOLD = os.path.abspath(os.environ.get('ESPORGA_GOLDENS', 'goldens'))
ROMS = os.path.abspath(os.environ.get('ESPORGA_ROMS', 'roms'))
RUNNER = os.environ.get('ESPORGA_RUNNER', 'esporga_runner')
UPSTREAM = os.environ.get('REGRESS_UPSTREAM', 'https://github.com/azahar-emu/azahar')
PLATFORMS_FILE = os.environ.get('REGRESS_PLATFORMS', os.path.join(HERE, 'platforms.json'))
SCHEMA = '''
CREATE TABLE IF NOT EXISTS builds(name TEXT PRIMARY KEY, ref TEXT, sha TEXT, date TEXT, kind TEXT, status TEXT,
  patches_failed TEXT, build_seconds INT, built_at TEXT);
CREATE TABLE IF NOT EXISTS platforms(name TEXT PRIMARY KEY, kind TEXT, gpu TEXT, driver TEXT, pictures INT);
CREATE TABLE IF NOT EXISTS states(game TEXT, frame INT, title TEXT, features INT, configs INT, PRIMARY KEY(game, frame));
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, build TEXT, platform TEXT, config TEXT, test TEXT, game TEXT,
  frame INT, priority INT DEFAULT 0, status TEXT DEFAULT 'queued', slot INT, claimed_at REAL, done_at REAL,
  UNIQUE(build, platform, config, test, game, frame));
CREATE TABLE IF NOT EXISTS results(build TEXT, platform TEXT, config TEXT, test TEXT, game TEXT, frame INT,
  status TEXT, detail TEXT, diff10 INT, diff40 INT, ms_mean REAL, ms_p50 REAL, ms_p95 REAL, ms_p99 REAL,
  ms_load_max REAL, frames INT, rp_per_frame REAL, gmem_share REAL, warnings INT, host_load REAL, seconds REAL, at REAL,
  PRIMARY KEY(build, platform, config, test, game, frame));
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, priority, id);
CREATE TABLE IF NOT EXISTS runs(grp TEXT, seq INT, kind TEXT, build TEXT, platform TEXT, config TEXT, game TEXT,
  frame INT, status TEXT, ms_mean REAL, ms_p50 REAL, ms_p95 REAL, ms_p99 REAL, frames INT, t0 REAL, t1 REAL,
  anchor_p50 REAL, anchor_p95 REAL, host_load REAL, cpus TEXT, PRIMARY KEY(grp, seq));
CREATE INDEX IF NOT EXISTS runs_state ON runs(platform, config, game, frame, build);
'''
# Timings are compared through anchors: the same state on one fixed core, run back to back with the builds on the same
# CPUs. One cold run per build (empty shader caches: its 99th percentile and worst frame from the state load on), then
# REPS warm rounds from each build's own caches; each build's warm timing is the median over the rounds, against the
# median of the anchor's warm runs, with a 95% bootstrap confidence interval.
ANCHOR = os.environ.get('REGRESS_ANCHOR', '2127.0.1')
REPS = int(os.environ.get('H_REPS', '5'))
RESULT_COLUMNS = [('grp', 'TEXT'), ('anchor_p50', 'REAL'), ('anchor_spread', 'REAL'), ('cpus', 'TEXT'), ('repeat_spread', 'REAL'),
                  ('reps', 'INT'), ('rel_p50', 'REAL'), ('rel_p50_lo', 'REAL'), ('rel_p50_hi', 'REAL'), ('rel_p95', 'REAL'),
                  ('rel_p95_lo', 'REAL'), ('rel_p95_hi', 'REAL'), ('cold_p50', 'REAL'), ('cold_p95', 'REAL'),
                  ('cold_p99', 'REAL'), ('cold_max', 'REAL'), ('cold_rel_p99', 'REAL')]


def platforms():
    """The platforms of platforms.json: name, kind, gpu, driver, pictures (0 or 1), reference (goldens or
    golden-core), timed, limit (seconds), env, warnings (a pattern counted in the run log)."""
    return json.load(open(PLATFORMS_FILE))


def core_dir(build):
    return os.environ.get('REGRESS_GOLDEN_CORE', os.path.join(CORES, 'golden')) if build == 'golden' else \
        os.path.join(CORES, build)


def connect():
    os.makedirs(os.path.dirname(os.path.abspath(DB)), exist_ok=True)
    c = sqlite3.connect(DB, timeout=60)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL')
    return c


def init():
    c = connect()
    c.executescript(SCHEMA)
    have = {r[1] for r in c.execute('PRAGMA table_info(results)')}
    for name, kind in RESULT_COLUMNS:
        if name not in have:
            c.execute(f'ALTER TABLE results ADD COLUMN {name} {kind}')
    if 'ms_max' not in {r[1] for r in c.execute('PRAGMA table_info(runs)')}:
        c.execute('ALTER TABLE runs ADD COLUMN ms_max REAL')
    c.executemany('INSERT OR REPLACE INTO platforms VALUES (?,?,?,?,?)',
                  [(p['name'], p['kind'], p['gpu'], p['driver'], p['pictures']) for p in platforms()])
    c.commit()
    return c


def now():
    return time.time()


if __name__ == '__main__':
    init()
    print('ok', DB)
