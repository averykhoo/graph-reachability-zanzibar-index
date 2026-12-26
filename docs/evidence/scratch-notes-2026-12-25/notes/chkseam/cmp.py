import json,sys,collections
A=[json.loads(x) for x in open(sys.argv[1])]; B=[json.loads(x) for x in open(sys.argv[2])]
ka={(x[0],x[1]):x for x in A}; kb={(x[0],x[1]):x for x in B}; c=collections.Counter(); ex={}
for k in ka.keys()|kb.keys():
    a,b=ka.get(k),kb.get(k)
    if a is None or b is None: c['missing']+=1; ex.setdefault('missing',k); continue
    if 'CRASH' in (a[2],b[2]) or a[1] in('OUTER','AUDIT'): c['crash old=%s new=%s'%(a[2]=='CRASH' and a[3],b[2]=='CRASH' and b[3])]+=1; ex.setdefault('crash',(k,a[1:5],b[1:5]));continue
    c['steps']+=1
    for i,nm in [(2,'outcome'),(3,'nodes'),(4,'edges'),(5,'residues'),(6,'refs'),(7,'outboxset'),(8,'outboxorder'),(10,'midreads')]:
        if a[i]!=b[i]: c['DIFF '+nm]+=1; ex.setdefault(nm,(k,a[2],b[2]))
    for z,n in ((a,'old'),(b,'new')):
        if z[9][0]: c[n+' ALLOW']+=1; ex.setdefault(n+' ALLOW',(k,z[9]))
        if z[9][1]: c[n+' deny']+=1; ex.setdefault(n+' deny',(k,z[9]))
    c['refused']+=any(q not in('ok','c','lag') for q in b[2])
print(sys.argv[2].split('/')[-1],dict(c)); [print('  ',k,str(v)[:500]) for k,v in ex.items()]
