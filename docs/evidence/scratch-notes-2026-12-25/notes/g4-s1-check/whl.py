"""phase of a shared history; url seed phase"""
import sys,random,json,warnings,os; warnings.simplefilter('ignore')
from pathlib import Path
from sqlmodel import SQLModel,Session,create_engine,text
import zanzibar; from zanzibar.store import Store
import importlib.util as il
def mod(n,p):
    sp=il.spec_from_file_location(n,p); m=il.module_from_spec(sp); sys.modules[n]=m; sp.loader.exec_module(m); return m
O=mod('orc','/tmp/claude-0/s/625499367457/scratchpad/g4s1chk/tests/oracle.py')
src=Path('fuzz.py').read_text().split('def run')[0].split('from zanzibar.graphindex.invariants import snapshot_rows')[1]
ns={}; exec(src,ns); SC,gen,G=ns['SC'],ns['gen'],ns['G']
url,seed,ph=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]); hf=Path(f'held{seed}.json')
kw={} if url.startswith('sqlite') else dict(isolation_level='READ COMMITTED')
e=create_engine(url,**kw)
if ph==0 and kw:
    with e.begin() as c: c.execute(text('drop schema public cascade; create schema public'))
SQLModel.metadata.create_all(e); held=set() if ph==0 else set(map(tuple,json.loads(hf.read_text()))); r=random.Random(seed*100+ph); ref_=0; al=0
with Session(e) as s:
    st=Store(s,'g',schema=SC)
    for i in range(40):
        rm=held and r.random()<(.7 if ph%2 else .3); t=r.choice(sorted(held)) if rm else gen(r)
        try: getattr(st,'remove_tuple' if rm else 'add_tuple')(*t)
        except Exception as x:
            s.rollback(); ref_+=1; assert 'cycle' in str(x) or 'Cycle' in type(x).__name__ or 'refus' in str(x).lower() or 'Reject' in type(x).__name__,repr(x); continue
        (held.discard if rm else held.add)(t)
        if i%5==0 or i==39:
            ref=O.Oracle(SC,[O.OracleTuple((a.partition('#')[2] or '...'),*a.partition('#')[0].split(':'),b,*o.split(':')) for a,b,o in sorted(held)])
            for u,rel,t_,o in G:
                w=ref.check('...','user',u,rel,t_,o); g=st.check(f'user:{u}',rel,f'{t_}:{o}'); al+=w
                assert g==w,('STALE ALLOW' if g else 'LOST ALLOW',seed,ph,i,u,rel,o)
hf.write_text(json.dumps(sorted(held))); print(seed,ph,zanzibar.__file__.split('scratchpad/')[1][:22],'allows',al,'refused',ref_)
