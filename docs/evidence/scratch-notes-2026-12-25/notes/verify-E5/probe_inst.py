import collections,atexit
from zanzibar.bitmapengine import objects as O
from zanzibar.store import bitmap as B
c=collections.Counter()
i=O.Cone.instances
def inst(self,t):
    r=i(self,t); c['calls']+=1; c['nonempty']+=bool(r); return r
O.Cone.instances=inst
cm=B.BitmapStore.check_many
def many(self,reqs,**k):
    reqs=list(reqs); a=cm(self,reqs,**k)
    O.Cone.instances=lambda s,t:[]
    b=cm(self,reqs,**k); O.Cone.instances=inst
    c['q']+=len(a); c['differ']+=sum(x!=y for x,y in zip(a,b)); return a
B.BitmapStore.check_many=many
def pytest_unconfigure(config): print('PROBE',dict(c))
