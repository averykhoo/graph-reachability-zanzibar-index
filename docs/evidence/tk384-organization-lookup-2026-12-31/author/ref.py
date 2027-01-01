import json, sys, tempfile, pathlib
from benchmarks import full_scale as fs, oracle_referee as ref, atlassian_scale_bench as bench
where = pathlib.Path(tempfile.mkdtemp(dir='/tmp/claude-0/s/568974596689/scratchpad/tk384'))
out = where / 'out.jsonl'
fs.LOCK = where / 'lock'
backend = sys.argv[1]
sys.argv = ['bench', '--mode', 'full', '--world', 'confluence', '--backend', backend, '--scale', '0.0005', '--users', '30',
            '--restricted-share', '0.05', '--out', str(out), '--dbdir', str(where / 'db'), '--checks', '60', '--check-rounds', '1', '--lookup-reps', '1',
            '--reverses', '6', '--write-reps', '2', '--wide-reps', '1', '--opens', '0', '--no-throughput', '--slow-s', '600']
try:
    print('cell rc', bench.main())
except SystemExit as e:
    print('cell exit', e.code)
v = where / 'v.jsonl'
rc = ref.main([str(out), '--out', str(v)])
lines = [json.loads(x) for x in v.read_text().splitlines()]
print('referee rc', rc, 'gaps', lines[-1].get('gaps'))
recs = [json.loads(x) for x in out.read_text().splitlines()]
org = [r for r in recs if r.get('op') == fs.ORGANIZATION]
for r in org: print(r['phase'], {k: r.get(k) for k in ('answers','ask','listed','unlisted')}, len(r.get('said') or {}))
print('org verdicts', [l for l in lines[:-1] if l.get('source') == fs.ORGANIZATION][:3], len([1 for l in lines[:-1] if l.get('source') == fs.ORGANIZATION]))
import shutil; shutil.rmtree(where)
