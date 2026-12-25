import json,sys
d={}
for f in sys.argv[1:]:
    for l in open(f):
        r=json.loads(l); d.setdefault((r['world'],r['db'],r['kind'],r['step']),{}).setdefault(r['code'],[]).append(r)
for k,v in d.items(): print(*k,'|',' | '.join(f"{c}: {min(x['low'] for x in rs):.0f} low, {sorted(x['ms'] for x in rs)[len(rs)//2]:.0f} (c{rs[-1]['client']:.0f} s{rs[-1]['server']:.0f}) /{rs[-1]['statements']}" for c,rs in v.items()))
