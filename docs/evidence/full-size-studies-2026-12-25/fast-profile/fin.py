import json
R={}
import sys
for f in (sys.argv[1:] or ['cmp.jsonl','floor2.jsonl']):
    for l in open(f):
        r=json.loads(l); db='sqlite' if r['db']=='sqlite' else 'pg-fk' if r['db'].startswith('pg:z') or r['db']=='pg:fk' else 'pg'
        R.setdefault((r['world'],db,r['kind'],r['step']),{}).setdefault(r['code'],[]).append(r)
def m(rs): rs=sorted(rs,key=lambda x:x['ms']); r=rs[(len(rs)-1)//2]; return f"{r['ms']:.1f}" + (f" ({r['server']:.0f})" if r['server'] else '')
cs=['RpMAGZN','RpMAG','RpMAGZN+gkln','RpMAG+gkln','X+mwrsj','floor-w','floor-wr','floor-raw']
for k,v in sorted(R.items(), key=lambda x:(x[0][1],x[0][0])):
    if k[1]=='pg': continue
    g=lambda c: sorted(x['ms'] for x in v[c])[(len(v[c])-1)//2]
    a=next(c for c in ('RpMAGZN','RpMAG') if c in v)
    print('|',' '.join(k),'|',' | '.join(m(v[c]) if c in v else '-' for c in ((a,a+'+gkln','X+mwrsj','floor-w','floor-wr','floor-raw'))),'|',f"{g(a)/max(g('floor-wr'),.5):.0f}x -> {g('X+mwrsj')/max(g('floor-wr'),.5):.1f}x |" if 'floor-wr' in v and 'X+mwrsj' in v else '', v[a][0]['statements'],'->',v['X+mwrsj'][0]['statements'] if 'X+mwrsj' in v else '')
print()
for k,v in R.items():
    if len(v)>6 or k[1]=='pg': print(k, {c:m(x) for c,x in v.items() if 'floor' not in c})
