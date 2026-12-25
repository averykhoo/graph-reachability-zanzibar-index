"""KeyboardInterrupt before/after every statement of open/build/adopt/verify/catch_up, then the caller commits."""
import sys,os,warnings,collections; warnings.simplefilter('ignore')
from sqlalchemy import text,event
from sqlmodel import Session,SQLModel,create_engine
from zanzibar.store import Store,build_index,TupleSource
from zanzibar.store.bitmap import BitmapStore
from storm import U,S,GRID
url=U if sys.argv[1]=='pg' else 'sqlite:////tmp/claude-0/s/625499367457/scratchpad/notes/verify-E6/i.db'
if sys.argv[1]!='pg' and os.path.exists('i.db'): os.remove('i.db')
e=create_engine(url,**({'isolation_level':'READ COMMITTED'} if sys.argv[1]=='pg' else {})); SQLModel.metadata.create_all(e); e2=create_engine(url)
acts={'store':lambda s,i:Store(s,i),'build':lambda s,i:build_index(s,i),'buildinc':lambda s,i:build_index(s,i,bulk=False),'adopt':lambda s,i:Store.adopt(s,i),'bopen':lambda s,i:BitmapStore(s,i),
 'verify':lambda s,i:BitmapStore(s,i).verify(),'cu':lambda s,i:BitmapStore(s,i).catch_up(),'two':lambda s,i:build_index(s,i,index_store_id=i+'x')}
if sys.argv[1]!="pg":
    with e.connect() as c: c.exec_driver_sql("PRAGMA journal_mode=WAL")
import time; T=f'{time.time():.0f}'; C=collections.Counter(); bad=0; arm=[None]
def hook(when):
    def h(*a):
        if arm[0] is not None and arm[0][1]==when:
            arm[0][0]-=1
            if arm[0][0]<0: arm[0]=None; raise KeyboardInterrupt
    return h
event.listen(e,'before_cursor_execute',hook('b')); event.listen(e,'after_cursor_execute',hook('a'))
for name,act in acts.items():
    for when in 'ba':
        k=0
        while True:
            sid=f'i{T}{name}{when}{k}'
            with Session(e2) as s:
                b=BitmapStore(s,sid,schema=S); b.add_tuple('user:u','viewer','doc:d'); b.add_tuple('user:u','blocked','doc:d')
                if name in('verify','cu'): TupleSource(s,sid).add('user:v','viewer','doc:d'); s.commit()
            s=Session(e); hit=False; arm[0]=[k,when]
            try: act(s,sid)
            except KeyboardInterrupt: hit=True
            arm[0]=None
            try: s.commit(); C[name+' commit went']+=1
            except Exception as x: C[name+' commit '+type(x).__name__]+=1; s.rollback()
            s.close(); import gc; gc.collect()
            with Session(e2) as s:
                n=[s.execute(text(q),{'s':sid,'x':sid+'x'}).scalar() for q in ('select count(*) from zanzibar_index_cursor where source_store_id=:s','select count(*) from zanzibar_store where id in (:s,:x)','select coalesce(max(applied_log_id),0) from zanzibar_index_cursor where source_store_id=:s')]; s.rollback()
                want=n[0]==n[1] and (name in('store',) or n[0]==0 or n[2]>0) and (hit or n[0] or name in('verify','cu','bopen'))
                C[f'{name} rows {n[:2]} hit {hit}']+=1
                b=BitmapStore(s,sid); ok=b.verify() and not b.check('user:u','ok','doc:d')
                g=Store(s,sid); g.catch_up(); ok=ok and not g.check('user:u','ok','doc:d') and g.check('user:u','viewer','doc:d')
                if not(want and ok): bad+=1; print('BAD',name,when,k,n,hit,ok)
            k+=1
            if not hit: break
print('bad',bad); [print('  ',v,k) for k,v in sorted(C.items())]
