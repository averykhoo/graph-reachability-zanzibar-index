"""rows fetched, statements and CPU of one small write as the site grows; version = now | step3 | fast ; and by whom nothing else changed"""
import sys,os,time,warnings; warnings.simplefilter('ignore')
EV='/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0]=[EV,os.getcwd(),'/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-step3-shape-2026-12-25']
ver=sys.argv[1]
if ver=='fast': import seam, glue; glue.install()
elif ver!='now': import step3; step3.install(ver)
from tests import cascade_world as W; from sqlalchemy import event
S='''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define entry: [group#member]
    define blocked: [user]
    define view: entry but not blocked
'''
G=lambda r,d:('member','group','g',r,'doc',d)
for n in map(int,sys.argv[2:]):
    eng=W._memory_engine(None); w=W.World(eng,S,paranoia='off'); st=[0]
    def run(ops):
        if ver=='fast': glue.write(w.widx,w.proc,w.rs,ops); w.session.commit()
        else: w.run(*ops)
    for i in range(0,n,100): run([('add',G('entry',f'd{j}')) for j in range(i,min(n,i+100))]+[('add',W.bare('u','blocked',f'doc:d{j}')) for j in range(i,min(n,i+100))])
    w.session.expunge_all()
    event.listen(eng,'before_cursor_execute',lambda *a: st.__setitem__(0,st[0]+1))
    raw=w.session.connection().connection.driver_connection; 
    import sqlalchemy.engine.cursor as C; got=[0]
    if not hasattr(C,'_o'):
        C._o=C.CursorFetchStrategy.fetchall if False else None
    rows=[0]
    for op,name in (('remove','ungrant 1 doc'),('add','grant again')):
        res=[]
        for k in range(4):
            st[0]=0; t=time.process_time(); run([(op,G('entry','d5'))]); c=time.process_time()-t; res.append(c)
            s=st[0]; t=time.process_time(); run([('add' if op=='remove' else 'remove',G('entry','d5'))]); 
        print(ver,'docs granted to one group',n,name,'statements',s,'CPU ms',round(sorted(res)[1]*1e3,1),flush=True)
        run([(op,G('entry','d5'))])
    w.close()
