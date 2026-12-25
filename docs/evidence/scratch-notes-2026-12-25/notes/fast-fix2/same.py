import json,collections,sys
d=collections.defaultdict(dict)
for l in open(sys.argv[1]):
    x=json.loads(l); d[x['world'],x['kind'],x['step']][x['db'],x['tables']]=x['rows']
bad=0
for k,v in d.items():
    r={x[0] for x in v.values()}; o={x[1] for x in v.values()}; bad+=len(r)>1; print(*k,len(v),'versions; rows',len(r),'digest(s); with outbox',len(o))
print('steps',len(d),'unequal',bad)
