import os,hashlib,collections,pytest
import tests.parity as P
from tests.oracle import Oracle
h=[hashlib.sha1()]; c=collections.Counter()
g=P.ParityEngine._grid
def grid(self,*a,**k):
    r=g(self,*a,**k); c['grids']+=1; c['cells']+=len(r); h[0].update(repr((self.schema,sorted(self.present),r)).encode()); return r
P.ParityEngine._grid=grid
for cls,n in ((P._SetSide,'apply'),(P._GraphSide,'apply'),(P._SetSide,'check')):
    f=getattr(cls,n)
    def w(self,*a,_f=f,_n=cls.__name__+n,**k): c[_n]+=1; h[0].update(repr(a).encode()); return _f(self,*a,**k)
    setattr(cls,n,w)
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item):
    h[0]=hashlib.sha1(); c.clear()
    yield
    with open(os.environ['TR_OUT'],'a') as f: f.write(f'{item.nodeid}\t{h[0].hexdigest()[:12]}\t{sorted(c.items())}\n')
