from common import *
import time
from pathlib import Path
from zanzibar.setengine import SetEngine
SC='''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type project
  relations
    define browse: [group#member]
type level
  relations
    define member: [user, group#member]
type issue
  relations
    define project: [project]
    define level: [level]
    define open: [user:*]
    define cleared: open or member from level
    define viewer: browse from project and cleared
'''
def fill(e,n):
    with Session(e) as s:
        k=SetEngine(s,'g',SC)
        for u in range(100): k.add_tuple('...','user',f'u{u}','member','group',f'g{u%4}')
        for g in range(4): k.add_tuple('member','group',f'g{g}','browse','project','p')
        k.add_tuple('member','group','g0','member','level','L')
        for i in range(n):
            k.add_tuple('...','project','p','project','issue',f'i{i}')
            if i%5: k.add_tuple('...','user','*','open','issue',f'i{i}')
            else: k.add_tuple('...','level','L','level','issue',f'i{i}')
        s.commit()
        st=Store.adopt(s,'g',schema=SC) ; s.commit()
def cpu(p): return int(Path(f'/proc/{p}/schedstat').read_text().split()[0])/1e6
def meas(e,tag):
    import statistics
    with e.connect().execution_options(isolation_level='AUTOCOMMIT') as c: c.execute(text('vacuum analyze'))
    with Session(e) as s:
        st=Store(s,'g',paranoia=False)
        pid=s.connection().connection.driver_connection.get_backend_pid(); out={}
        for r in range(6):
            for nm,f,t in (('new issue',st.add_tuple,('project:p','project','issue:zz')),('open',st.add_tuple,('user:*','open','issue:zz')),
                           ('-open',st.remove_tuple,('user:*','open','issue:zz')),('+level',st.add_tuple,('level:L','level','issue:zz')),
                           ('-level',st.remove_tuple,('level:L','level','issue:zz')),('remove issue',st.remove_tuple,('project:p','project','issue:zz'))):
                a=cpu(pid); f(*t); out.setdefault(nm,[]).append(cpu(pid)-a)
        n=s.exec(text('select count(*) from zanzibar_edge')).one()[0]
        print(tag,'edges',n,{k:round(statistics.median(v[1:]),1) for k,v in out.items()},flush=True); s.rollback()
if __name__=='__main__':
    for n in map(int,sys.argv[1:]):
        e=pg('d'); old(e); t=time.time(); fill(e,n); print('fill',round(time.time()-t,1),flush=True)
        meas(e,f'old {n}'); t=time.time(); up(e); print('upgrade s',round(time.time()-t,2)); meas(e,f'new {n}'); e.dispose()
