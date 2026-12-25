"""argv: sabotage mode world db"""
import sys, json, os, itertools, functools, contextlib, io
from pathlib import Path
N=Path(os.environ['N'])
from benchmarks import atlassian_scale_bench as bench
import zanzibar.store.bitmap as sb
S=sb.BitmapStore
name, mode, world, db = sys.argv[1:5]
scale=sys.argv[5] if len(sys.argv)>5 else '0.0005'
fake=itertools.count(10**6)
def skip_writes():
    S.add_tuple=lambda self,*a,**k: next(fake)
    S.remove_tuple=lambda self,*a,**k: next(fake)
def rollback_writes():
    orig=sb.commit_owned
    sb.commit_owned=lambda s:(s.rollback())
def skip_remove():
    o=S.remove_tuple
    S.remove_tuple=lambda self,*a,**k: next(fake)
def memo(meth):
    o=getattr(S,meth); c={}
    def f(self,*a,**k):
        key=repr((a,sorted(k.items(),key=lambda x:x[0])))
        if key not in c: c[key]=o(self,*a,**k)
        return c[key]
    setattr(S,meth,f)
def memo_check(): memo('check')
def memo_lookup(): memo('lookup_bitmap')
def memo_all():
    for m in ('check','check_many','lookup_bitmap','lookup_reverse_bitmap','lookup_page'): memo(m)
def memo_page(): memo('lookup_page')
def memo_reverse(): memo('lookup_reverse_bitmap')
def memo_many(): memo('check_many')
def check_true():
    o=S.check; n=itertools.count(1)
    S.check=lambda self,*a,**k: True if next(n)%97==0 else o(self,*a,**k)
def many_last():
    o=S.check_many
    def f(self,r,**k):
        g=o(self,r,**k); g[-1]=not g[-1]; return g
    S.check_many=f
def lookup_loses_one():
    o=S._numbered
    def f(self,got,et,h):
        if not got.covers_all and len(got.listed)>1:
            got=got._replace(listed=self.ops.new(sorted(got.listed)[1:]))
        return o(self,got,et,h)
    S._numbered=f
def page_loses():
    o=S.lookup_page
    def f(self,*a,**k):
        p=o(self,*a,**k); return p._replace(names=p.names[1:])
    S.lookup_page=f
def reverse_extra():
    o=S._forward
    f0=S.lookup_reverse_bitmap
    b=S._as_bitmap
    def f(self,m,al,ids,et,ans):
        if m=='lookup_reverse_bitmap':
            a0=ans
            def ans(e):
                g=a0(e)
                return g._replace(listed=self.ops.new([*g.listed,1,2,3])) if not g.covers_all else g._replace(excluded=())
        return b(self,m,al,ids,et,ans)
    S._as_bitmap=f
def none(): pass
globals()[name]()
out=N/f'sab-{name}-{mode}-{world}-{db}.jsonl'; out.unlink(missing_ok=True)
a=['b','--out',str(out),'--dbdir',str(N/'db'),'--world',world,'--scale',scale,'--users','200','--checks','700','--check-rounds','1','--write-reps','5','--lookup-reps','2','--free-floor-mb','1','--disk-floor-mb','1','--db',db]
a+=['--mode','controls-bitmap'] if mode=='controls' else ['--backend','bitmap']
if db=='pg': a+=['--dsn','postgresql+psycopg2://postgres@127.0.0.1:55796/vb']
sys.argv=a
buf=io.StringIO()
try:
    with contextlib.redirect_stdout(buf): rc=bench.main()
except BaseException as e: rc=f'{type(e).__name__}: {str(e)[:160]}'
rs=[json.loads(l) for l in out.read_text().splitlines()]
bad=[(r['name'],r.get('differ')) for r in rs if r['phase']=='control' and not r['passed']]
af=sorted({r['where'][:70] for r in rs if r['phase']=='assertion_failed'})
print(f'{name:18} {mode:8} {world:10} {db} rc={rc} red={bad} asserts={af}',flush=True)
