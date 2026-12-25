import sys, sqlite3, os
sys.path.insert(0, os.path.join(os.getcwd(), 'benchmarks'))
import atlassian_scale_gen as G
w,f,prof,path=sys.argv[1],float(sys.argv[2]),sys.argv[3],sys.argv[4]
W=G.make_world('jira',f,profile='team') if prof=='team' else G.make_world(w,f,profile=prof)
if os.path.exists(path): os.remove(path)
d=sqlite3.connect(path); d.execute('pragma journal_mode=off'); d.execute('create table t(id integer primary key, sp text, st text, sn text, rel text, ot text, onm text)')
d.executemany('insert into t(sp,st,sn,rel,ot,onm) values(?,?,?,?,?,?)', G.generate(W)); d.commit()
print(w,f,prof,W.counts, d.execute('select count(*) from t').fetchone(), os.path.getsize(path))
