import json,sys
from collections import Counter
for l in open(sys.argv[1]):
    r=json.loads(l)
    if len(sys.argv)>2 and r['kind']+'/'+r['step'] not in sys.argv[2:]: continue
    s={tuple(k.split('|')):v for k,v in r['split'].items()}; A=Counter();B=Counter()
    for (a,b),v in s.items(): A[a]+=v; B[b]+=v
    print('\n##',r['world'],r['db'],r['code'],r['kind'],r['step'],'client',r['client'],'server',r['server'],'st',r['statements'])
    print(' layer  ',{k:round(v,1) for k,v in A.most_common()}); print(' purpose',{k:round(v,1) for k,v in B.most_common()})
    print(' incl   ',list(r['incl'].items())[:16]); print(' own    ',list(r['own'].items())[:12])
