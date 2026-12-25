"""table.py RESULTS: medians of statements and CPU ms (client + server), write; undo, before -> after."""
import json,sys,statistics as st
from collections import defaultdict
g=defaultdict(list)
for l in open(sys.argv[1]):
    r=json.loads(l); g[r['world'],r['kind'],r['db'],r['tree'],r['step']].append((r['statements'],r['ms'],r['client'],r['server']))
m=lambda *k,i: st.median(x[i] for x in g[k]) if k in g else None
f=lambda x: '-' if x is None else f'{x:,.0f}'
for w in ('300i','1000i','conf'):
    for k in dict.fromkeys(k for ww,k,*_ in g if ww==w):
        row=[f'{w} {k}']
        for db in ('sqlite','pg'):
            for i in (0,1): row.append('; '.join(f'{f(m(w,k,db,"b",s,i=i))} to {f(m(w,k,db,"n",s,i=i))}' for s in ('do','undo')))
        print('| '+' | '.join(row)+' |')
t={d:[m(w,k,d,'b',s,i=1)/m(w,k,d,'n',s,i=1) for w,k,dd,tr,s in g if dd==d and tr=='n' and (w,k,d,'b',s) in g] for d in ('sqlite','pg')}
for d,v in t.items(): print(d,'times faster: min %.1f median %.1f max %.1f'%(min(v),st.median(v),max(v)),len(v)) if v else None
print('runs a cell',{len(v) for v in g.values()})
