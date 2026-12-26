import json,sys
from collections import Counter
a=[json.loads(l) for l in open(sys.argv[1])]; b=[json.loads(l) for l in open(sys.argv[2])]
A={(x[0],x[1]):x for x in a}; B={(x[0],x[1]):x for x in b}; C=Counter(); seen=set()
names=['how','nodes','edges','residues','outbox set','outbox order','allow','deny']
for k in sorted(A.keys()|B.keys()):
    x,y=A.get(k),B.get(k)
    if k[0] in seen: continue
    if x is None or y is None: C['missing']+=1; seen.add(k[0]); print('missing',k,x and x[2:5],y and y[2:5]); continue
    if x==y and x[2]!='CRASH': C['equal '+x[2]]+=1; C['wrong']+=x[8]+x[9]; continue
    d=[n for n,p,q in zip(names,x[2:],y[2:]) if p!=q] if y[2]!='CRASH' else ['CRASH '+' '.join(y[3:])[:200]]
    C[' '.join(d)[:60]]+=1
    if d!=['outbox order']: seen.add(k[0])
    if C[' '.join(d)[:60]]<4: print(k,x[2],y[2],d)
print(dict(C))
