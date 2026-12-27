from vlib import *
from formal.conformance import corpus as C
from orc import Theirs
n=0
for nm in dir(C):
    v=getattr(C,nm)
    if isinstance(v,dict) and nm.isupper():
        c=0
        for k,x in v.items():
            text=x[0] if isinstance(x,tuple) else x
            a=ok(text) if isinstance(text,str) else None
            if a: 
                c+=1; m=Mine(a,True).cross(); t={k2 for k2 in a if Theirs(a).far(*k2)&Mine(a).tainted}
                if m or t: print(nm,k,sorted(m),'author',sorted(t))
        print(nm,len(v),'parsed',c)
