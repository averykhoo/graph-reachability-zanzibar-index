import shutil, time
from pathlib import Path
from benchmarks import columnar_db_probe as c
W=Path('/var/tmp/duckf/open200'); base=W/'base.sqlite'; D=W/'cmp'; shutil.rmtree(D,ignore_errors=True); D.mkdir()
rules=c.jira_rules(); shutil.copyfile(base,D/'s.sqlite'); wr,sess,eng=c.shipped_writer(D/'s.sqlite',rules,'FULL')
ixs=[c.open_db(d,D,rules) for d in ('sqlite','duckdb')]; [c.load(i,base) for i in ixs]
old=c.state_of(ixs[0])
from sqlalchemy import event
n=[0]; event.listen(eng,'before_cursor_execute',lambda *a: n.__setitem__(0,n[0]+1))
for kind,ops in c.write_plan(base):
    n[0]=0; t=time.perf_counter(); u=time.process_time(); wr.apply(ops); a=time.perf_counter()-t; b=time.process_time()-u
    res=[]
    for i in ixs:
        s=i.statements; t=time.perf_counter(); u=time.process_time(); i.write(ops); res.append((i.statements-s, round(time.perf_counter()-t,3), round(time.process_time()-u,3)))
    f=[c.assert_same(i,D/'s.sqlite') for i in ixs]; new=c.state_of(ixs[0]); ch=sum(1 for k in new.keys()|old.keys() if k[0]==0 and new.get(k)!=old.get(k)); old=new
    print(kind,'pairs changed',ch,'shipped stmts',n[0],'wall',round(a,2),'cpu',round(b,2),'set (sqlite, duckdb) stmts/wall/cpu',res,'facts',f,'differ 0',flush=True)
