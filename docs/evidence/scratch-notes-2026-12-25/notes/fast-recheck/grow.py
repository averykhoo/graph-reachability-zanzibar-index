"""small writes in worlds of growing size: statements, closure rows fetched, CPU; prototype and shipped"""
import sys,os,time,warnings; warnings.simplefilter('ignore')
import seam, glue; glue.install()
from tests import cascade_world as W; from sqlalchemy import event; b=W.bare
G='type user\ntype group\n  relations\n    define j: [user]\n    define ban: [user]\n    define member: j but not ban\n'
H='model\n  schema 1.1\n'
C={
 'ungrant_derived_group':(H+G+'type doc\n  relations\n    define e: [group#member]\n    define no: [user]\n    define view: e but not no\n',
    lambda n:[b('u','j','group:g')]+[('member','group','g','e','doc',f'd{i}') for i in range(n)], ('member','group','g','e','doc','d3')),
 'ungrant_derived_group_named_in_residue':(H+G+'type doc\n  relations\n    define no: [user]\n    define view: [group#member] but not no\n',
    lambda n:[b('u','j','group:g')]+[('member','group','g','view','doc',f'd{i}') for i in range(n)], ('member','group','g','view','doc','d3')),
 'unblock_one_of_many':(H+G+'type doc\n  relations\n    define no: [user]\n    define e: [user, user:*]\n    define view: e but not no\n',
    lambda n:[b('*','e',f'doc:d{i}') for i in range(n)]+[b('u','no',f'doc:d{i}') for i in range(n)], b('u','no','doc:d3')),
 'direct_user_with_many_docs':(H+G+'type doc\n  relations\n    define no: [user]\n    define e: [user]\n    define view: e but not no\n',
    lambda n:[b('u','e',f'doc:d{i}') for i in range(n)], b('u','e','doc:d3')),
 'doc_leaves_big_folder':(H+G+'type folder\n  relations\n    define v: [user]\n    define no: [user]\n    define view: v but not no\ntype doc\n  relations\n    define up: [folder]\n    define no: [user]\n    define view: view from up but not no\n',
    lambda n:[b('u','v','folder:f')]+[('...','folder','f','up','doc',f'd{i}') for i in range(n)], ('...','folder','f','up','doc','d3')),
 'page_leaves_wide_tree':(H+G+'type folder\n  relations\n    define v: [user]\n    define no: [user]\n    define up: [folder]\n    define view: (v or view from up) but not no\n',
    lambda n:[b('u','v','folder:f')]+[('...','folder','f','up','folder',f'd{i}') for i in range(n)], ('...','folder','f','up','folder','d3')),
 'ban_in_group_of_many':(H+G+'type doc\n  relations\n    define e: [group#member]\n    define no: [user]\n    define view: e but not no\n',
    lambda n:[b(f'u{i}','j','group:g') for i in range(n)]+[('member','group','g','e','doc','d')], b('u3','ban','group:g')),
}
only=os.environ.get('ONLY'); ver=sys.argv[1]
for name,(s,fill,one) in C.items():
    if only and only not in name: continue
    for n in map(int,sys.argv[2:]):
        dsn=os.environ.get('DSN')
        if dsn:
            from sqlmodel import SQLModel,create_engine; eng=create_engine(dsn); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
        else: eng=W._memory_engine(None)
        w=W.World(eng,s,paranoia='off'); st=[0]
        def go(ops,p=False):
            w.widx.idx._plain=p; w.session.expunge_all()
            if p: w.run(*ops)
            else: glue.write(w.widx,w.proc,w.rs,ops); w.session.commit()
        f=fill(n)
        for i in range(0,len(f),500): go([('add',x) for x in f[i:i+500]])
        if dsn:
            from sqlalchemy import text
            with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c: c.execute(text('analyze'))
        rows=[0]; rp=seam.Overlay.put
        def put(self,r): r=list(r); rows[0]+=len(r); return rp(self,r)
        seam.Overlay.put=put
        event.listen(eng,'before_cursor_execute',lambda *a: st.__setitem__(0,st[0]+1))
        out=[]
        add0=one in f
        for op in (('remove','add') if add0 else ('add','remove')):
            pass
        seq=('remove','add') if add0 else ('add','remove'); got={x:[] for x in seq}
        for k in range(4):
            for op in seq:
                st[0]=0; rows[0]=0; t=time.process_time(); go([(op,one)],ver=='shipped'); got[op].append((time.process_time()-t,st[0],rows[0]))
        seam.Overlay.put=rp
        print(ver,name,n,{op:dict(st=g[-1][1],rows=g[-1][2],ms=round(sorted(x[0] for x in g)[1]*1e3,1)) for op,g in got.items()},flush=True)
        w.close(); eng.dispose()
