exec(open('.scratch/tk331/led.py',encoding='utf-8').read().split("def ov(r)")[0])
b=defaultdict(int);n=Counter();tot=0;allt=0
for r in R:
    if r['iso']<'2026-12-07' or r['iso']>='2026-12-15':continue
    allt+=r['d']
    if r['st']=='PASSED':continue
    try:t=open('.gate-runs/'+r['log'],encoding='utf-8',errors='replace').read()
    except OSError:t=''
    c=('process start (0xC0000142)' if '3221225794' in t else 'guard listing' if 'excluded file' in t else 'killed rc=127' if 'rc=127' in t else 'refused' if 'refused' in r['f'] else 'no pytest summary' if 'pytest rc=1)' in t and not re.search(r'(passed|failed).* in [\d.]+s',t) else 'content')
    b[c]+=r['d'];n[c]+=1;tot+=r['d']
print(allt,tot,{k:(n[k],v) for k,v in b.items()})
for l in('20261211-202258-tests-tile-3of4','20261214-120636-tests-tile-2of4','20261214-135613-tests-tile-4of4'):
    print(l,open('.gate-runs/'+l+'.log',encoding='utf-8',errors='replace').read()[-300:].encode('ascii','replace'))
