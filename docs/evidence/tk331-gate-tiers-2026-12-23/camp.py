import re
exec(open('.scratch/tk331/led.py',encoding='utf-8').read().split("def ov(r)")[0])
phs=['lean','records']+[f'conf-tile:{i}/5' for i in range(1,6)]+[f'tests-tile:{i}/4' for i in range(1,5)]
# campaigns: tile trees with all nine tiles PASSED
bt=defaultdict(list)
for r in R:
    if r['iso']>='2026-12-01' and 'tile' in r['ph']: bt[r['tree']].append(r)
print("tree start wall union sumPass sumFail lakeIdle testsIdle nfail | per phase last pass")
for t,v in sorted(bt.items(),key=lambda x:x[1][0]['s']):
    ps={r['ph'] for r in v if r['st']=='PASSED'}
    if not set(phs[2:])<=ps: continue
    s=min(r['s'] for r in v);e=max(r['e'] for r in v)
    w=[r for r in R if r['s']>=s-1500 and r['e']<=e+700 and r['ph'] in('lean','records') and r['st']=='PASSED']
    a=v
    ev=sorted((r['s'],r['e']) for r in R if r['e']>s and r['s']<e)
    cu=s;un=0
    for x,y in ev:
        x=max(x,cu);y=min(y,e)
        if y>x: un+=y-x;cu=y
    lane=lambda c:sum(r['d'] for r in v if c in r['ph'])
    last={r['ph']:r['d'] for r in v if r['st']=='PASSED'}
    print(t,v[0]['iso'][5:16],'wall',int(e-s),'busy',int(un),'gap',int(e-s-un),'pass',sum(last.values()),'fail',sum(r['d'] for r in v if r['st']!='PASSED'),'conf',lane('conf'),'tests',lane('tests'),[last[p] for p in phs[2:]])
# conf 3/5 ratio
print('ratio conf3 / mean siblings per tree, monthly')
rt=defaultdict(list)
bt=defaultdict(dict)
for r in R:
    if r['st']=='PASSED' and 'conf-tile' in r['ph'] and r['ph'].endswith('/5'):bt[r['tree']][r['ph']]=(r['d'],r['iso'][:10],r['f'])
prev=None
for t,v in bt.items():
    if len(v)==5:
        x=[v[f'conf-tile:{i}/5'][0] for i in range(1,6)]
        d=v['conf-tile:3/5'][1]; c=re.search(r'collected=(\d+)',v['conf-tile:3/5'][2]).group(1)
        rt[(d[:7],c)].append(round(x[2]*4/(sum(x)-x[2]),2))
for k,v in rt.items(): print(k,len(v),round(st.median(v),2),v[-6:])
