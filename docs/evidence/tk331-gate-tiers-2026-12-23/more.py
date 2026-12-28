exec(open('.scratch/tk331/led.py',encoding='utf-8').read().split("def ov(r)")[0])
# lane idle within two-lane campaigns, by hand windows
def win(a,b):
    t=lambda x:datetime.fromisoformat(x+'+08:00').timestamp()
    a,b=t(a),t(b)
    for n,f in(('lake',lambda p:p=='lean' or p.startswith('conf')),('tests',lambda p:p.startswith('tests')),('records',lambda p:p=='records')):
        v=[r for r in R if r['e']>a and r['s']<b and f(r['ph']) and 'refused' not in r['f']]
        print(' ',n,'busy',int(sum(min(r['e'],b)-max(r['s'],a) for r in v)),'of',int(b-a),'fail',sum(r['d'] for r in v if r['st']!='PASSED'))
    any_=sorted((max(r['s'],a),min(r['e'],b)) for r in R if r['e']>a and r['s']<b);c=a;g=0
    for x,y in any_:
        if x>c:g+=x-c
        c=max(c,y)
    print('  nothing running',int(g+max(0,b-c)))
for l,a,b in [('12-11 21:50 gate','2026-12-11T21:50:57','2026-12-11T23:51:43'),('12-14 14:17 gate','2026-12-14T14:17:07','2026-12-14T18:19:18'),('12-14 18:28 gate','2026-12-14T18:28:08','2026-12-14T23:07:25'),('12-14 10:58 gate(abandoned)','2026-12-14T10:58:49','2026-12-14T14:17:07')]:
    print(l);win(a,b)
# phase overhead (dur - pytest time)
import os
O=defaultdict(list)
for r in R:
    if r['iso']>='2026-12-01' and r['st']=='PASSED' and 'tile' in r['ph']:
        try:t=open('.gate-runs/'+r['log'],encoding='utf-8',errors='replace').read()[-1500:]
        except OSError:continue
        m=re.search(r'passed in ([\d.]+)s',t)
        if m:O[r['ph'][:4]].append(r['d']-float(m[1]))
for k,v in O.items():v.sort();print('overhead',k,len(v),'min',int(v[0]),'med',int(st.median(v)),'max',int(v[-1]))
# lowest-observed per phase since 12-09 and Dec clean trees
for lo,hi in(('2026-12-01','2026-12-09'),('2026-12-09','2026-12-15')):
    mn={}
    for r in R:
        if lo<=r['iso'][:10]<hi and r['st']=='PASSED':mn[r['ph']]=min(mn.get(r['ph'],9e9),r['d'])
    print(lo,hi,mn)
f=[r for r in R if r['iso']>='2026-12-01'];print('failed secs',sum(r['d'] for r in f if r['st']!='PASSED'),'of',sum(r['d'] for r in f))
