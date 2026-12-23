"""TK-325 matrix driver: runs the team-profile cells ONE PROCESS AT A TIME, smallest scale first.

    python -m benchmarks.atlassian_team_matrix --scales 0.02,0.1,0.3,1.0 --dbs sqlite --backends set,graph \\
        --out benchmarks/results/atlassian_team_<date>.jsonl --dbdir .scratch/tk325-db --cell-limit 3600

Every cell appends its own records (one JSON line per phase, see ``atlassian_scale_bench``); after
each cell this driver appends a ``cell_exit`` line (return code, seconds, the command), so a killed
run keeps everything finished so far and ``--skip-done`` resumes it. READS AND WRITES ARE SEPARATE CELLS
(``--passes``, default ``reads,writes``): the reads cell does checks, lookups and reverse lookups, the
writes cell rebuilds the store and does only the timed writes, so a write that hits its time limit
cannot cost the column its later reads. A cell that hit a wall or
timeout (rc 3, or the driver's own timeout) ends that (db, backend, pass) column: larger scales are
recorded ``cell_skipped`` rather than run, because they only get bigger. Nothing is tuned: the bench
flags not exposed here keep their defaults, and ``--extra`` passes anything else through.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _done(out: Path) -> set:
    keys = set()
    if out.exists():
        for line in out.read_text(encoding='utf-8').splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            # a cell that CRASHED (no 'done' record, see run_one) is not finished: --skip-done re-runs it
            if rec.get('phase') == 'cell_exit' and rec.get('outcome') in ('ok', 'assertion_red'):
                keys.add(rec['key'])
    return keys


def _records_since(out: Path, offset: int) -> list:
    if not out.exists():
        return []
    with out.open('rb') as fh:
        fh.seek(offset)
        raw = fh.read().decode('utf-8', 'replace')
    recs = []
    for line in raw.splitlines():
        try:
            recs.append(json.loads(line))
        except ValueError:
            continue
    return recs


def classify(rc, new_records: list) -> str:
    """What a cell's exit means. rc 0 and rc 1 are BOTH only believed when the cell wrote its
    ``done`` record: the bench exits 1 after recording an assertion (``assertion_failed`` then
    ``done`` rc=1), but a Python crash also exits 1 and writes neither, so a crash must not be read
    as 'an assertion went red (recorded)' (TK-325 repair, 2026-12-23)."""
    if rc in (0, 1):
        if not any(r.get('phase') == 'done' for r in new_records):
            return 'crash'
        return 'ok' if rc == 0 else 'assertion_red'
    return 'wall' if rc == 3 else 'timeout' if rc == 'driver_timeout' else 'crash'


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--scales', default='0.02,0.1,0.3,1.0')
    p.add_argument('--dbs', default='sqlite', help='comma list of sqlite,pg (pg needs ZANZIBAR_TEST_DSN)')
    p.add_argument('--backends', default='set,graph')
    p.add_argument('--issue-mult', type=float, default=1.0, dest='issue_mult')
    p.add_argument('--cell-limit', type=float, default=3600.0, dest='cell_limit')
    p.add_argument('--passes', default='reads,writes', help='comma list of reads,writes (each is its own cell and its own column)')
    p.add_argument('--out', required=True)
    p.add_argument('--dbdir', required=True)
    p.add_argument('--skip-done', action='store_true', dest='skip_done')
    p.add_argument('--extra', default='', help='extra flags for the bench, one string')
    a = p.parse_args()
    out = Path(a.out).resolve()           # absolute: the bench runs with another cwd-relative rule
    out.parent.mkdir(parents=True, exist_ok=True)
    done = _done(out) if a.skip_done else set()
    dead: set = set()
    scales = sorted(float(x) for x in a.scales.split(','))
    for scale in scales:
        for db in a.dbs.split(','):
            for be, ps in ((b, q) for b in a.backends.split(',') for q in a.passes.split(',')):
                key = f'jira/team/f={scale}/{be}/{db}/mult={a.issue_mult}/{ps}'
                rec = dict(phase='cell_exit', key=key, date=datetime.date.today().isoformat())
                if key in done:
                    continue
                if (db, be, ps) in dead:
                    rec.update(phase='cell_skipped', reason='a smaller scale of this column hit a wall or timeout')
                else:
                    cmd = [sys.executable, '-m', 'benchmarks.atlassian_scale_bench', '--world', 'jira', '--profile', 'team',
                           '--scale', str(scale), '--backend', be, '--pass', ps, '--db', db, '--issue-mult', str(a.issue_mult),
                           '--cell-limit', str(a.cell_limit), '--out', str(out), '--dbdir', str(Path(a.dbdir).resolve())] + a.extra.split()
                    offset = out.stat().st_size if out.exists() else 0
                    t0 = time.time()
                    try:
                        r = subprocess.run(cmd, cwd=ROOT, env=dict(os.environ), timeout=a.cell_limit + 300)
                        rc = r.returncode
                    except subprocess.TimeoutExpired:
                        rc = 'driver_timeout'
                    outcome = classify(rc, _records_since(out, offset))
                    rec.update(rc=rc, outcome=outcome, seconds=round(time.time() - t0, 1), cmd=' '.join(cmd))
                    if outcome not in ('ok', 'assertion_red'):  # a wall, a timeout or a crash ends the column
                        dead.add((db, be, ps))
                with out.open('a', encoding='utf-8') as fh:
                    fh.write(json.dumps(rec) + '\n')
                print(json.dumps({k: rec[k] for k in ('phase', 'key') + (('rc', 'outcome') if 'rc' in rec else ())}), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
