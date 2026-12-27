"""Holds the memory of each call from a fork of one shared load against the same call in a process that loaded for it.

    PYTHONPATH=$PWD:$PWD/src python docs/evidence/tk363-benchmark-runner-2026-12-27/shared_load.py <dir> <f> <world> <engine>...

Runs one cell per engine with --memory-alone into <dir>/<world>.jsonl (its databases under <dir>/db) and prints, per call,
``base + extra`` MB of both. With no engines it only prints what <dir>/<world>.jsonl holds.
"""
import subprocess
import sys

from benchmarks import full_scale as fs

where, scale, world, *engines = sys.argv[1:]
out = f'{where}/{world}.jsonl'
for e in engines:
    profile = ['--profile', 'team'] if world == 'team' else []
    subprocess.run([sys.executable, '-m', 'benchmarks.atlassian_scale_bench', '--mode', 'full', '--world', 'jira' if world == 'team' else world, *profile,
                    '--scale', scale, '--backend', e, '--graph-form', 'sets', '--memory-alone', '--no-throughput', '--opens', '0', '--checks', '300',
                    '--check-rounds', '1', '--lookup-reps', '1', '--reverses', '9', '--write-reps', '2', '--wide-reps', '2', '--group-cap', '20',
                    '--least', '0.05', '--out', out, '--dbdir', f'{where}/db', '--disk-floor-mb', '1000', '--free-floor-mb', '500'],
                   stdout=subprocess.DEVNULL, check=False)
runs: dict = {}
for r in fs.read_records(fs.Path(out)):
    runs.setdefault(r['run'], []).append(r)
for recs in runs.values():
    mem = [r for r in recs if r['phase'] == 'mem' and not r['first'] and not r.get('in_reads')]
    alone = {(r['op'], r['call']): r for r in mem if r.get('alone')}
    print(f"\n{world} f={scale} {recs[0]['engine']} {recs[0]['db']}: call | shared base + extra MB | alone base + extra MB | alone - shared extra")
    for r in mem:
        if r.get('alone') or (a := alone.get((r['op'], r['call']))) is None or r['extra_mb'] is None or a['extra_mb'] is None:
            continue
        print(f"  {r['op']} [{r['call'][:28]}] | {r['base_mb']} + {r['extra_mb']}{' cut' * bool(r['cut'])} | {a['base_mb']} + {a['extra_mb']}{' cut' * bool(a['cut'])} "
              f"| {a['extra_mb'] - r['extra_mb']:+.1f}")
