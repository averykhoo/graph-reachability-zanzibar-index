import collections
from sqlalchemy import text
from zanzibar.store import bitmap as B
from zanzibar.setengine import SetEngine
c=collections.Counter()
r=B.BitmapStore.rebuild
def reb(self):
    n=self.session.execute(text('select count(*) from zanzibar_relation_tuple')).scalar() if 1 else 0
    c['bitmap rebuild']+=1; c['non-empty']+=n>0; c['>=2 tuples']+=n>1
    return r(self)
B.BitmapStore.rebuild=reb
import tests.parity as P
a=P.ParityEngine._apply
def ap(self,raw,op):
    ok=a(self,raw,op); c['ops']+=1; c['ok '+op]+=ok; return ok
P.ParityEngine._apply=ap
def pytest_unconfigure(config): print('REB',dict(c))
