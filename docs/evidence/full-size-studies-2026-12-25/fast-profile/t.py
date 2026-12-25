import json
R={}; bad=0
for l in open('fin.jsonl'):
    r=json.loads(l); R.setdefault((r['db'],r['world'],r['kind'],r['step']),{}).setdefault(r['code'],[]).append(r); bad+=r.get('bad',0)
med=lambda v:sorted(v)[(len(v)-1)//2]
def f(rs):
    s=med([x['server'] for x in rs]); return f"{med([x['ms'] for x in rs]):.0f} [{min(x['ms'] for x in rs):.0f}-{max(x['ms'] for x in rs):.0f}]"+(f" s{s:.0f}" if s else '')
print('discarded',bad)
for k,v in sorted(R.items()):
    b=[c for c in ('floor-wr',) if c in v]; e='X+mwrsj'; a='RpMAGZN' if 'RpMAGZN' in v else 'RpMAG'
    r=''
    if b and e in v: q=lambda c:med([x['ms'] for x in v[c]]); fl=max(q('floor-wr'),.1); r=f" RATIO {q(a)/fl:.0f}x->{q(e)/fl:.1f}x"
    print(*k,'|',' | '.join(f"{c}: {f(x)}" for c,x in v.items() if c not in('floor-w-norefs',)),r)
