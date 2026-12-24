"""kill -9 during writes; the reopened store must equal the state after its own watermark's writes."""
import os, random, signal, subprocess, sys, time, shutil, json
from pathlib import Path
from benchmarks import columnar_db_probe as c
W=Path('/var/tmp/duckf/crash')
BASE=Path(os.environ['TK350_WORLDS'])/'open-u40/base.sqlite'
OPS=c.small_writes(BASE,60)
db=sys.argv[2] if len(sys.argv)>2 else 'duckdb'
def wm(ix): return int(ix.raw('select coalesce(sum(p),0) from pair where way=9')[0][0])
if sys.argv[1]=='child':
    ix=c.open_db(db,W,c.jira_rules()); ix.open()
    for i in range(wm(ix),len(OPS)):
        ix.write(OPS[i])
        if i%7==6 and db.startswith(('duck','lake')): ix.settle()
        print(i,flush=True)
elif db.startswith('ch'):
    exec(open(Path(__file__).with_name('crash_ch.py')).read())
else:
    shutil.rmtree(W,ignore_errors=True); W.mkdir()
    rules=c.jira_rules()
    ref=c.Lite(W/'ref.sqlite',rules); c.load(ref,BASE); at=0
    ix=c.open_db(db,W,rules); c.load(ix,BASE); ix.close()
    r=random.Random(3); kills=0; facts=0; mid=0
    T0=time.time()
    while at<len(OPS) and kills<40 and time.time()-T0<200:
        p=subprocess.Popen([sys.executable,'-m','benchmarks_crash_child'] if 0 else [sys.executable,__file__,'child',db],stdout=subprocess.PIPE,text=True)
        n0=at
        line=p.stdout.readline()          # at least one write acknowledged
        time.sleep(r.random()*0.6)
        p.send_signal(signal.SIGKILL); rest=p.stdout.read(); p.wait(); kills+=1
        acked=[int(x) for x in (line+rest).split()]
        ix=c.open_db(db,W,rules); now=wm(ix)
        assert not acked or now>=acked[-1]+1, ('acknowledged write lost',acked[-1]+1,now)
        assert now<=(acked[-1] if acked else n0)+2
        mid+= now>acked[-1]+1 if acked else 0
        for i in range(at,now): ref.write(OPS[i])
        at=now
        a,b=c.state_of(ix),c.state_of(ref); assert a==b, len(a.items()^b.items()); facts+=len(a); ix.close()
    print(json.dumps(dict(db=db.split(':')[0],kills=kills,writes=at,facts=facts,committed_but_not_acknowledged=mid)))
