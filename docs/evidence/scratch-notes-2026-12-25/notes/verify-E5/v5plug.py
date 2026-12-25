"""own mutants (V5MUT), verify() off; and the isolation guard (V5GUARD=1)."""
import os, collections
from zanzibar.bitmapengine import objects as O, evaluator as E, storage as S, admission as A, engine as EN
from zanzibar.store import bitmap as B
from zanzibar.setengine import memberset as ms
from zanzibar.bitmapengine.models import STAR
m=os.environ.get('V5MUT','control')
fired=collections.Counter()
if m!='guard' and not os.environ.get('V5VERIFY'): B.BitmapStore.verify=lambda self,sample=3:0
class MS:
    def __init__(s,**k): s.__dict__.update(k)
    def __getattr__(s,n): return getattr(ms,n)
if m in('control','guard'): pass
elif m=='and-first':       # evaluator: `and` keeps its first arm
    O._Truth.intersect=lambda s,a,b:a
    O._Subjects.intersect=lambda s,a,b:a
    E.ms=MS(intersect=lambda a,b,*r:a)
elif m=='no-self':         # evaluator: no implicit userset self relation
    O._Truth.own=lambda s,k:False
    O._Subjects.own=lambda s,k:{}
    i=E.Evaluation.__init__
    def init(self,*a,**k): i(self,*a,**k); self.own=None
    E.Evaluation.__init__=init
elif m=='star-parent':     # evaluator: a star parent stands for nobody
    O.Cone.instances=lambda s,t:[]
    t=E.Evaluation._through
    E.Evaluation._through=lambda self,fam,source,*,concrete,star: t(self,fam,source,concrete=concrete,star=False)
elif m=='star-cycle':      # admission: cycles through a star subject not seen
    w=A.Admission._would_cycle
    def wc(self,view,pairs,sp,st,sn,*r):
        if sn=='*': return False
        return w(self,view,pairs,sp,st,sn,*r)
    A.Admission._would_cycle=wc
elif m=='over-refuse':     # admission: refuses a userset subject on an object already holding one
    w=A.Admission._would_cycle
    def wc(self,view,pairs,sp,st,sn,rel,ot,on,so,oo):
        if sp!='...' and oo is not None: return True
        return w(self,view,pairs,sp,st,sn,rel,ot,on,so,oo)
    A.Admission._would_cycle=wc
elif m=='second-lost':     # view write: a 2nd member of an existing group is not written, both sides
    f=S.BitmapView._flip
    def flip(self,fam,key,member,*,add):
        if add and member!=STAR and self._load(fam,key): fired['x']+=1; return
        f(self,fam,key,member,add=add)
    S.BitmapView._flip=flip
elif m=='star-stays':      # removal: `user:*` flag is not cleared (both sides) = stale ALLOW
    f=S.BitmapView._flip
    def flip(self,fam,key,member,*,add):
        if not add and member==STAR: return
        f(self,fam,key,member,add=add)
    S.BitmapView._flip=flip
elif m=='remove-noop':     # removal: tuple and log gone, view only moves its watermark
    r=S.BitmapView.apply_remove
    def rem(self,*raw,watermark=None):
        self._set(watermark=watermark); return True
    S.BitmapView.apply_remove=rem
elif m=='star-subtract':   # stars: `user:*` on an arm of `but not` removes nobody / never grants
    O._Truth.star=lambda s,shape:False
    O._Subjects.star=lambda s,shape:{}
elif m=='rebuild-last':    # rebuild: every group of 2+ loses its last member
    l=S._layout; live=[0]; rb=S.BitmapView.rebuild
    def lay(ops,v,star,th):
        if live[0]:
            fired['groups']+=1; fired['multi']+=len(v)>1
        return l(ops,v[:-1] if live[0] and len(v)>1 else v,star,th)
    S._layout=lay
    def rebuild(self,*a,**k):
        live[0]=1; fired['rebuilds']+=1
        try:return rb(self,*a,**k)
        finally:live[0]=0
    S.BitmapView.rebuild=rebuild
elif m=='rebuild-noobj':   # rebuild: the whole object side is lost
    b=S.BitmapView._build_side; rb=S.BitmapView.rebuild
    def side(self,fam,ords):
        t=b(self,fam,ords)
        if fam is S.OBJ:
            fired['groups']+=self.session.execute(S.delete(fam.table)).rowcount
        return t
    S.BitmapView._build_side=side
elif m=='memo':            # a True answer is remembered for ever: stale ALLOW
    import weakref
    memo=weakref.WeakKeyDictionary()
    cm,c=B.BitmapStore.check_many,B.BitmapStore.check
    def many(self,reqs,**k):
        reqs=[tuple(q) for q in reqs]; d=memo.setdefault(self,set())
        out=[a or q in d for q,a in zip(reqs,cm(self,reqs,**k))]
        d.update(q for q,a in zip(reqs,out) if a); return out
    B.BitmapStore.check_many=many
    lk=B.BitmapStore.lookup; ml=weakref.WeakKeyDictionary()
    def look(self,*a,**k):
        r=lk(self,*a,**k); d=ml.setdefault(self,{}); key=(a,tuple(k.items()))
        old=d.get(key)
        if old is not None and len(old.node_ids)>len(r.node_ids) : return old
        d[key]=r; return r
    B.BitmapStore.lookup=look
elif m in('refuse-new','refuse-old'):   # the bitmap store refuses `but not` schemas
    from zanzibar.schema import UnsupportedByGraphIndex, Exclusion, parse_schema_ast
    i=B.BitmapStore.__init__
    msg='bitmaps do not do but not' if m=='refuse-new' else os.environ['V5MSG']
    def init(self,session,sid,*,schema=None,**k):
        if schema and 'but not' in schema: raise UnsupportedByGraphIndex(msg)
        i(self,session,sid,schema=schema,**k)
    B.BitmapStore.__init__=init
elif m=='expand-lag':      # expand/lookup_reverse drop the marker
    pass
else: raise SystemExit('unknown '+m)

if m=='guard':
    import functools, traceback
    from sqlalchemy import event
    from sqlalchemy.engine import Engine
    from zanzibar.setengine import SetEngine
    from zanzibar.graphindex.wildcard import WildcardIndex
    from zanzibar.graphindex.core import ReachabilityIndex
    from tests.oracle import Oracle
    from tests.parity import _BitmapSide
    depth=[]; hits=collections.Counter(); bad=collections.Counter()
    def enter(cls,name,reading):
        f=getattr(cls,name)
        @functools.wraps(f)
        def g(self,*a,**k):
            hits[name]+=1
            if name=='check_many': 
                a=(list(a[0]),*a[1:]); hits['questions']+=len(a[0])
            depth.append((name,reading))
            try:return f(self,*a,**k)
            finally:depth.pop()
        setattr(cls,name,g)
    for n in 'check check_many lookup lookup_reverse expand result_keys excluded_keys'.split(): enter(B.BitmapStore,n,True)
    for n in 'add_tuple remove_tuple rebuild verify'.split(): enter(B.BitmapStore,n,False)
    for n in 'check check_many apply'.split(): enter(_BitmapSide,n,n!='apply')
    def forbid(cls,name):
        f=getattr(cls,name)
        if not callable(f): return
        @functools.wraps(f)
        def g(self,*a,**k):
            if depth: bad[f'{cls.__name__}.{name} in {depth[-1][0]}']+=1
            return f(self,*a,**k)
        setattr(cls,name,g)
    for cls in (SetEngine,WildcardIndex,ReachabilityIndex,Oracle):
        for n in ('__init__','check','check_many','lookup','lookup_reverse','expand','add_tuple','remove_tuple','rebuild'):
            if hasattr(cls,n): forbid(cls,n)
    @event.listens_for(Engine,'before_cursor_execute')
    def q(conn,cur,st,*r):
        if depth and depth[-1][1]:
            hits['read sql']+=1
            low=st.lower()
            if any(x in low for x in ('zanzibar_relation_tuple','relationtuple','zanzibar_edge','zanzibar_node','residue')) : bad['sql: '+st[:90]]+=1
    def pytest_unconfigure(config):
        with open(os.environ['V5OUT'],'a') as f: f.write(f'{config.args} hits={dict(hits)} BAD={dict(bad)}\n')
if m!='guard':
    def pytest_unconfigure(config): print('FIRED',dict(fired))
