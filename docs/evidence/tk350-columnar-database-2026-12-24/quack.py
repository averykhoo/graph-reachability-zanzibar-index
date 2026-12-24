import duckdb, sys, subprocess, time, statistics as st
from pathlib import Path
T='LOCALTOKENLOCALTOKENLOCAL'
if sys.argv[1]=='client':
    con=duckdb.connect(); con.execute('load quack'); con.execute(f"attach 'quack:127.0.0.1:55951' as r (token '{T}')"); con.execute('connect r')
    who=int(sys.argv[2]); bad=0; t=[]
    for i in range(50):
        a=time.perf_counter()
        con.execute('begin'); con.execute(f'insert into x values ({who},{i})'); con.execute(f'insert into y values ({who},{i})'); con.execute('commit')
        t.append(time.perf_counter()-a)
        n=con.execute(f'select (select count(*) from x where w={who}), (select count(*) from y where w={who})').fetchone()
        bad+= n!=(i+1,i+1)
        z=con.execute('select (select count(*) from x)-(select count(*) from y)').fetchone()[0]; bad+= z!=0
    print('client',who,'read-own-write or torn-read failures',bad,'write ms median',round(st.median(t)*1000,2))
else:
    f=Path('/var/tmp/duckf/q.duckdb'); f.unlink(missing_ok=True)
    con=duckdb.connect(str(f),config=dict(threads=2,memory_limit='1GB')); con.execute('load quack'); con.execute('create table x(w int,i int)'); con.execute('create table y(w int,i int)')
    print(con.execute(f"call quack_serve('quack:127.0.0.1:55951', token='{T}')").fetchall()[0][:2])
    ps=[subprocess.Popen([sys.executable,__file__,'client',str(k)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True) for k in (1,2)]
    for p in ps: print(p.communicate(timeout=60)[0][-400:].strip())
    print(con.execute('select count(*) from x').fetchall())
