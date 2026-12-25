"""fuzz.py FIRST COUNT BATCHES PAGES NAMES [SABOTAGE]: the twin fuzz of tests/test_tk349_ordered_solve.py from seed FIRST on, with the longest cycle and the
largest share of n(n+1) steps one used. NAMES: VIEW,GATED,MIXED,NEST. DSN=... for PostgreSQL (tables dropped). From the repo root, PYTHONPATH=.:src."""
import sys,time,os,warnings; warnings.simplefilter('ignore')
import tests.test_tk349_ordered_solve as M
from tests.cascade_world import _memory_engine
from sqlmodel import create_engine, SQLModel
from zanzibar.graphindex.processor import DeltaProcessor as D
a,n,b,p=map(int,sys.argv[1:5]); names=sys.argv[5].split(','); sab=getattr(M,sys.argv[6]) if len(sys.argv)>6 else None
mx=[0,0,0]; cyc=D._solve_cycle; rec=D.reconcile; ctr=[0]
def r2(self,*k): ctr[0]+=1; return rec(self,*k)
def c2(self,sid,part,readers):
    ctr[0]=0; cyc(self,sid,part,readers); n=len(part); mx[0]=max(mx[0],ctr[0]/(n*(n+1))); mx[1]=max(mx[1],n); mx[2]+=1
D.reconcile=r2; D._solve_cycle=c2
if sab:
    real=M.World.__init__
    def init(self,*a,processor=D,**k): real(self,*a,processor=processor,**k); sab(self.proc) if processor is D else None
    M.World.__init__=init
dsn=os.environ.get('DSN')
for nm in names:
    done=bad=0; t=time.time(); out=[0,0]
    for s in range(a,a+n):
        if dsn: e=create_engine(dsn); SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e)
        else: e=_memory_engine(None)
        try: r=M.fuzz(e,getattr(M,nm),s,b,p); done+=r[0]; out=[out[0]+r[1],out[1]+r[2]]
        except Exception as x:
            bad+=1
            if not sab or bad<=1: print(nm,'seed',s,type(x).__name__,str(x)[:500],flush=True)
        e.dispose()
    print(nm,'pages',p,'seeds',n,'batches accepted',done,'seeds red',bad,'outbox new/old',out,'cycles solved',mx[2],'longest',mx[1],'most steps / n(n+1)',round(mx[0],2),'s',round(time.time()-t),flush=True); mx[:]=[0,0,0]
