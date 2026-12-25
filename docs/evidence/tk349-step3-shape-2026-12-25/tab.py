import json, sys
R = {}
for f in ('out.txt', 'out3.txt'):
    for l in open(f):
        try: r = json.loads(l)
        except Exception: print('??', l[:150]); continue
        c = r['code'] + ('+res' if r['paranoia'] != 'off' else ''); R[r['world'], r['db'], r['kind'], r['step'], c] = r
codes = ['before', 'now', 'now+res', 'KpMA', 'RpMAG', 'RsCAG', 'RpCAG', 'set']
rows = sorted({k[:4] for k in R}); print('world db write'.ljust(44), *[c.rjust(15) for c in codes])
for k in rows: print(' '.join(k).ljust(44), *[(f"{R[(*k, c)]['cpu']:.3f}/{R[(*k, c)]['statements']}" if (*k, c) in R else '-').rjust(15) for c in codes])
d = {}
for k, r in R.items():
    if r.get('rows') and k[4] != 'set': d.setdefault((k[0], k[2], k[3]), set()).add(r['rows'][0])
print('row digests', {k: v for k, v in d.items()})
if len(sys.argv) > 1: json.dump([{x: r[x] for x in ('code', 'world', 'db', 'paranoia', 'kind', 'step', 'cpu', 'client', 'server', 'low', 'high', 'reps', 'statements', 'more', 'rows') if x in r} for r in R.values()], open(sys.argv[1], 'w'))
