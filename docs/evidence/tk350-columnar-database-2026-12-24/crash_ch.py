
import urllib.request
H=open('/tmp/claude-0/s/625499367457/scratchpad/duck/chdir').read().strip(); CHB='/tmp/claude-0/s/625499367457/scratchpad/duck/ch/x/usr/bin/clickhouse'
def start():
    subprocess.Popen(['taskset','-c','2,3',CHB,'server',f'--config-file={H}/r1/config.xml'],stdout=open(f'{H}/r1/out','w'),stderr=subprocess.STDOUT,cwd=f'{H}/r1',start_new_session=True)
    for _ in range(200):
        time.sleep(.2)
        try: urllib.request.urlopen('http://127.0.0.1:55961/ping',timeout=1).read(); break
        except Exception: pass
def pids(): return [int(x) for x in subprocess.run(['pgrep','-f',f'config-file={H}/r1/config'],capture_output=True,text=True).stdout.split()]
shutil.rmtree(W,ignore_errors=True); W.mkdir()
if not pids(): start()
rules=c.jira_rules(); ref=c.Lite(W/'ref.sqlite',rules); c.load(ref,BASE); at=0
name=lambda: f'ch:55961:{pids()[-1]}:default'
ix=c.open_db(name(),W,rules); c.load(ix,BASE)
r=random.Random(3); kills=facts=unacked=0; t0=time.time()
while at<len(OPS) and time.time()-t0<85:
    p=subprocess.Popen([sys.executable,'/tmp/claude-0/s/625499367457/scratchpad/duck/crash.py','child',name()],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
    line=p.stdout.readline(); time.sleep(r.random()*2.0)
    for x in pids(): os.kill(x,signal.SIGKILL)
    rest=p.stdout.read(); p.wait(); kills+=1; start()
    acked=[int(x) for x in (line+rest).split()]
    ix=c.open_db(name(),W,rules); now=wm(ix)
    assert not acked or now>=acked[-1]+1, ('acknowledged write lost',acked,now)
    unacked+= bool(acked) and now>acked[-1]+1
    for i in range(at,now): ref.write(OPS[i])
    at=now; a,b=c.state_of(ix),c.state_of(ref); assert a==b, len(a.items()^b.items()); facts+=len(a)
print(json.dumps(dict(db='ch',kills=kills,writes=at,facts=facts,committed_but_not_acknowledged=unacked)))
