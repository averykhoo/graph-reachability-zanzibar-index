import csv,re,statistics as st
from datetime import datetime
from collections import defaultdict
R=[]
for l in open('.gate-runs/ledger.tsv',encoding='utf-8',errors='replace'):
    if l.startswith('#'):continue
    p=l.rstrip('\n').split('\t')
    if len(p)<7:continue
    try:s=datetime.fromisoformat(re.sub(r'(\d\d)(\d\d)$',r'\1:\2',p[0])).timestamp()
    except Exception as e:print('bad',p[:2]);continue
    R.append(dict(s=s,d=int(p[1]),e=s+int(p[1]),ph=p[2],st=p[3],tree=p[4],f=p[5],log=p[6],iso=p[0]))
print(len(R)); 
from collections import Counter
print(Counter(r['st'] for r in R)); print(Counter(r['ph'].split(':')[0]for r in R))
print('no log', sum('refused' in r['f'] for r in R))
# K values
print(Counter(r['ph'].split('/')[-1] for r in R if 'tile' in r['ph']))
def ov(r):
    return sum(max(0,min(r['e'],q['e'])-max(r['s'],q['s'])) for q in R if q is not r)
G=[r for r in R if r['st']=='PASSED']
phs=['lean','records']+[f'conf-tile:{i}/5' for i in range(1,6)]+[f'tests-tile:{i}/4' for i in range(1,5)]
def q(v):
    v=sorted(v);n=len(v)
    if not n:return '-'
    return f"n={n} min={v[0]} p25={v[n//4]} med={int(st.median(v))} p75={v[3*n//4]} max={v[-1]}"
for a,b in [('2026-08','2026-10'),('2026-10','2026-11'),('2026-11','2026-12'),('2026-12-01','2026-12-11'),('2026-12-11','2026-12-13'),('2026-12-14','2026-12-15')]:
    print('==',a,b)
    for p in phs:
        v=[r for r in G if r['ph']==p and a<=r['iso'][:10]<b]
        al=[r['d'] for r in v if ov(r)<5]
        print(p,q([r['d'] for r in v]),'| alone',q(al))
print('by day'); 
for d in sorted({r['iso'][:10] for r in R if r['iso']>='2026-11-15'}):
    v=[r for r in R if r['iso'][:10]==d]
    print(d,'runs',len(v),'sum',sum(r['d'] for r in v),'failed',sum(r['d'] for r in v if r['st']!='PASSED'))
