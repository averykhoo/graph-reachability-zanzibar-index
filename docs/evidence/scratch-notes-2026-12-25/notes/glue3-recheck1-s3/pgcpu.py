"""interleaved before/after single-person writes on PG, many short rounds, lowest and median CPU (client+backend)"""
import subprocess, json, os, statistics as st, collections, sys
S='/tmp/claude-0/s/625499367457/scratchpad'; N=S+'/notes/glue3-recheck1-s3'; D=collections.defaultdict(list); C={}
for k in range(int(sys.argv[1])):
    for c, src in (('before', S+'/wt-rc1s3-old'), ('after', S+'/wt-rc1s3')):
        env=dict(os.environ, TAG=c, ONLY='narrow_join,one_assignee', PYTHONPATH=f'{src}/src:{src}')
        for l in subprocess.run([S+'/v313/bin/python', N+'/run.py', 'shipped', '300i', c+'300i', '5'], env=env, cwd=src, capture_output=True, text=True).stdout.splitlines():
            r=json.loads(l); D[r['kind'], r['step'], c].append((r['low'], r['cpu'])); C[r['kind'], r['step'], c]=r['statements']
for k, v in sorted(D.items()): print(*k, 'stmts', C[k], 'low', min(x[0] for x in v), 'median of medians', round(st.median(x[1] for x in v), 3), 'n', len(v))
