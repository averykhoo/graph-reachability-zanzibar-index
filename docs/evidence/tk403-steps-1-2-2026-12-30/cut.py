import sys, random, warnings; warnings.simplefilter('ignore')
import drive
from drive import *
dsn = sys.argv[1]
class Hard(BaseException): pass
S='''model
  schema 1.1
type user
type team
  relations
    define member: [user]
type doc
  relations
    define ok: [user, user:*, team#member]
    define no: [user]
    define g: [user, user:*, team#member]
    define view: (g and ok) but not no
'''
if dsn == '-':
    from sqlalchemy.pool import StaticPool
    e = create_engine('sqlite:////var/tmp/tk403v_pg/cut.db')
    event.listen(e, 'connect', lambda d, _: (setattr(d, 'isolation_level', None), d.execute('PRAGMA synchronous=OFF'))); event.listen(e, 'begin', lambda c: c.exec_driver_sql('BEGIN'))
else: e = create_engine(dsn)
SQLModel.metadata.create_all(e); event.listen(e, 'before_cursor_execute', on_exec)
A=lambda *t: ('add', t); R=lambda *t: ('remove', t)
docs=[f'd{i}' for i in range(5)]
seed=[A('member','team','t','g','doc',d) for d in docs]+[A('member','team','o','ok','doc',d) for d in docs]+[A('...','user','o1','member','team','o'), A('...','user','x','member','team','o'), A('...','user','x','no','doc','d1')]
steps={'join': [A('...','user','o1','member','team','t')],
 'star': [A('...','user','*','ok','doc',d) for d in docs]+[A('...','user','*','g','doc',d) for d in docs[:3]],
 'join and exclude': [A('...','user','x','member','team','t'), R('...','user','x','no','doc','d1'), A('...','user','x','no','doc','d2')]}
tag=random.random(); bad=n=refused=0
for name, ops in steps.items():
  for psz in (50000, 1):
    with mock.patch.object(overlay,'PAIRS_IN_MEMORY',psz):
        ref=W(e,S,f'r{tag}{name}{psz}',frozenset()); apply(ref,seed,'public'); ref.session.commit()
        n0=STMT[0]; apply(ref,ops,'public'); ref.session.commit(); total=STMT[0]-n0; want=ref.rows(); ref.session.rollback(); wbox=ref.outbox(0); ref.session.rollback()
        for exc in (Boom, Hard):
          drive.Boom = exc
          for k in range(1, total+1, (1 if psz>1 else 5) if dsn=='-' else 4):
            for sp in ((True, False) if exc is Boom else (False,)):
                w=W(e,S,f'c{tag}{name}{psz}{k}{sp}{exc.__name__}',frozenset()); apply(w,seed,'public'); w.session.commit(); pre=w.rows(); w.session.rollback(); n+=1
                hold = w.session.begin_nested() if sp else None
                TRIP[0]=k
                try: apply(w,ops,'public'); 
                except exc: pass
                TRIP[0]=None
                (hold if sp else w.session).rollback(); w.proc._bumped.clear()
                mid=w.rows()
                if mid!=pre: bad+=1; print('TRACE AFTER ROLLBACK', name, k, sp)
                try: apply(w,ops,'public'); w.session.commit()
                except Exception as x:
                    refused+=1; w.session.rollback(); w.proc._bumped.clear(); apply(w,ops,'public'); w.session.commit()
                got=w.rows(); w.session.rollback(); box=w.outbox(0); w.session.rollback()
                if got!=want or box!=wbox or unheld(w): bad+=1; print('DIFF', name, k, sp, exc)
                w.session.rollback(); w.close()
        ref.close(); print(name, psz, 'statements', total, 'cuts so far', n, 'bad', bad, 'refused retry', refused, flush=True)
