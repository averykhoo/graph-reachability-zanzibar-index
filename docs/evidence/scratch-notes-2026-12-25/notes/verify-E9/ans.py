"""Own answer check: a cell at f with its DB still there; SetEngine asked by me. argv world db f"""
import sys,os,json,io,contextlib,hashlib
from pathlib import Path
from benchmarks import atlassian_scale_bench as bench, atlassian_scale_gen as gen
from sqlmodel import Session
from zanzibar.setengine import SetEngine, RoaringSets
N=Path(os.environ['N']); world,db,f=sys.argv[1:4]
out=N/f'ans-{world}-{db}.jsonl'; out.unlink(missing_ok=True)
got={}
oclose=bench.BitmapCell.close
def close(self):
    # after everything (writes included), full answers by name for every one of the 31 subjects
    w=self.w; qs=(gen.jira_queries if w.world=='jira' else gen.confluence_queries)(w,n_checks=700)
    se=SetEngine(Session(self.eng),bench.STORE,gen.schema_text(w.world),object_wildcard_shapes=frozenset(),ops=RoaringSets)
    from zanzibar.store.bitmap import BitmapStore
    bad=0; facts=0
    for _,u in qs['lookups']:
        k=se.filter_result(se.lookup('...','user',u),self.obj,'can_view'); names={x[1] for x in se.result_keys(k)}
        mine=set(); cur=None
        while True:
            p=self.store.lookup_page(f'user:{u}',object_type=self.obj,relation='can_view',limit=5000,cursor=cur); mine|=set(p.names); cur=p.cursor
            if not cur: break
        ev=[f'{self.prefix}{i}' for i in range(self.n_objects)]
        sq=set()
        seen=self.lookup(u)
        for i in range(0,len(ev),900): sq|=self.sql(seen,ev[i:i+900])
        got[u]=len(names); bad+=len(names^mine)+len(names^sq); facts+=2*self.n_objects
    cs=[q for _,q in qs['checks']]
    a=[bool(se.check(*q)) for q in cs]; b=self.store.check_many(cs); c=[self.store.check(*q) for q in cs[:500]]
    bad+=sum(x!=y for x,y in zip(a,b))+sum(x!=y for x,y in zip(a,c)); facts+=len(a)+500
    print(world,db,f,'facts',facts,'wrong',bad,file=sys.stderr,flush=True)
    se.session.close(); oclose(self)
bench.BitmapCell.close=close
a=['b','--backend','bitmap','--world',world,'--scale',f,'--db',db,'--out',str(out),'--dbdir',str(N/'db'),'--checks','700','--check-rounds','1','--lookup-reps','2','--write-reps','5','--free-floor-mb','500','--disk-floor-mb','1000']
if db=='pg': a+=['--dsn','postgresql+psycopg2://postgres@127.0.0.1:55796/vb']
sys.argv=a; b=io.StringIO()
with contextlib.redirect_stdout(b): rc=bench.main()
rs=[json.loads(l) for l in out.read_text().splitlines()]
vis={(r['user'],r['visible']) for r in rs if r['phase']=='bitmap_lookup'}
print('rc',rc,'subjects',len(got),'recorded sizes equal the set engine:',all(got[u]==v for u,v in vis),'peak MB',max(r.get('rss_peak_mb',0) for r in rs))
