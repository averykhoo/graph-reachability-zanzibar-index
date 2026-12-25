"""Processes race on one store; every read is judged afterwards against the replayed log.
 args: url workdir seed secs mode(own|graph|src)   a child: 'child' role n"""
import faulthandler
from cm import *
import subprocess, json, signal, pickle
def head(x,sid): 
    with Session(x) as z: return z.execute(select(func.coalesce(func.max(L.c.id),0)).where(L.c.store_id==sid)).scalar_one()
def child(url,sid,role,seed,until,out):
    faulthandler.register(signal.SIGUSR1)
    r=random.Random(seed); e=eng(url,tmo=20); s=S1 if sid.endswith('1') else S2
    rec=[]; errs=collections.Counter(); x=Session(e)
    armed=[False]
    def on(*a):
        if armed[0]: raise KeyboardInterrupt
    signal.signal(signal.SIGINT,on)
    def go(f):
        armed[0]=True
        try: return f()
        finally: armed[0]=False
    b=None; g=None
    while b is None:
        try: b=BitmapStore(x,sid)
        except DBAPIError as z: errs['open:'+type(z).__name__]+=1
    if role=='gw':
        while g is None:
            try: g=Store(x,sid)
            except DBAPIError as z: errs['gopen:'+type(z).__name__]+=1; x.rollback()
    if role=='sw': g=TupleSource(x,sid)
    mine=[]; acks=[]
    while time.time()<until:
        try:
            if role in('bw','gw','sw'):
                q=rt(r,s); w=b if role=='bw' else g
                rm=r.random()<.5
                if rm: q=r.choice(sorted(stored(e,sid)) or [q])
                if role=='sw': tk=go(lambda:(w.remove if rm else w.add)(*q)); go(x.commit)
                else: tk=go(lambda:(w.remove_tuple if rm else w.add_tuple)(*q))
                acks.append((tk,rm,q))
                if r.random()<.3:  # read your write
                    lo=tk; a=go(lambda:tuple(b.check_many(GR[s],at_least=tk))); rec.append((lo,head(e,sid),'many',None,a))
            elif role=='cu': go(lambda:b.catch_up(r.choice([None,1,3]))); time.sleep(r.random()*.02)
            elif role=='rb': go(b.rebuild); time.sleep(r.random()*.1)
            elif role=='rd':
                if r.random()<.05: x.close(); x=Session(e); b=BitmapStore(x,sid)
                if r.random()<.2: x.execute(select(T.c.id).limit(1)).all()   # a caller transaction left open
                tok=r.choice([None,None,1,'h']); lo=head(e,sid)
                if tok=='h': tok=lo
                kw={'at_least':tok}
                if tok==1: tok=kw['at_least']=min((i for i,_,_ in rec_ids(e,sid)),default=0); lo=tok
                k=r.randrange(5); q=r.choice(GR[s])
                if k==0: a=tuple(go(lambda:b.check_many(GR[s],**kw))); it=('many',None,a)
                elif k==1: a=go(lambda:b.check(*q,**kw)); it=('check',q,a)
                elif k==2:
                    l=go(lambda:b.lookup(*q[:3],**kw)); a=members(s,go(lambda:b.result_keys(l)),l.markers,go(lambda:b.excluded_keys(l)),q[:3],False); it=('part',None,a)
                elif k==3:
                    l=go(lambda:b.lookup_reverse(*q[3:],**kw)); a=members(s,go(lambda:b.result_keys(l)),l.markers,go(lambda:b.excluded_keys(l)),q[3:],True); it=('part',None,a)
                else: l=go(lambda:b.expand(*q[3:],**kw)); a=members(s,l.keys,l.markers,l.excluded_keys,q[3:],True); it=('part',None,a)
                rec.append((lo,head(e,sid))+it)
                if r.random()<.02: go(lambda:b.verify(2))
        except KeyboardInterrupt:
            errs['int']+=1
            z=r.random()
            if z<.3:
                try: x.commit()
                except Exception as y: errs['commit '+type(y).__name__]+=1
            if z>.7:
                try: x.rollback()
                except Exception as y: errs['rb '+type(y).__name__]+=1
        except (zanzibar.AdmissionRejected,ValueError) as z:
            errs[type(z).__name__]+=1
            if role=='sw': x.rollback()
        except (zanzibar.ZanzibarError,DBAPIError,AssertionError,RuntimeError) as z:
            errs[type(z).__name__+': '+str(z).split('\n')[0][:150]]+=1; x.rollback()
    pickle.dump((role,rec,acks,errs),open(out,'wb'))
def rec_ids(e,sid): 
    lg=logof(e,sid); return lg[-6:]
if sys.argv[1]=='child':
    _,_,url,sid,role,seed,until,out=sys.argv; child(url,sid,role,int(seed),float(until),out); sys.exit()
url,seed,secs,mode=sys.argv[1],int(sys.argv[2]),float(sys.argv[3]),sys.argv[4]
wal='nowal' not in sys.argv
r=random.Random(seed); s=(S2,S1)[seed%2]; sid=f'r{seed}{mode}{int(s is S1)}'
e=eng(url,fresh='keep' not in sys.argv,wal=wal,poolclass=NullPool)
with Session(e) as x:
    b=BitmapStore(x,sid,schema=s)
    for _ in range(15):
        try: b.add_tuple(*rt(r,s))
        except zanzibar.AdmissionRejected: pass
    if mode=='graph': build_index(x,sid)
roles={'own':['bw','bw','rb','rd','rd','bw'],'graph':['gw','gw','cu','rb','rd','rd'],'src':['sw','bw','cu','rd','rd','rb'],'own2':['bw','bw','rd','rd']}[mode]
until=time.time()+secs+4
born={}
def start(i,role): 
    born[i]=time.time()
    o=f'{HERE}/out.{sid}.{i}'; return role,o,subprocess.Popen([sys.executable,__file__,'child',url,sid,role,str(seed*100+i),str(until),o])
ps=[start(i,a) for i,a in enumerate(roles)]; killed=0; nsig=0; i=len(ps)
while time.time()<until-1:
    time.sleep(r.random()*.25); role,o,p=j=r.choice(ps)
    if time.time()<until-secs: continue
    if r.random()<.08 and killed<4: p.kill(); p.wait(); killed+=1; ps.remove(j); ps.append(start(i,role)); i+=1
    elif p.poll() is None and time.time()-born[int(o.split('.')[-1])]>4.5: p.send_signal(signal.SIGINT); nsig+=1
bad=0
for role,o,p in ps:
    try: p.wait(60)
    except subprocess.TimeoutExpired: p.send_signal(signal.SIGUSR1); time.sleep(1); p.kill(); print('HANG',role); bad=1
    if p.returncode: print('exit',role,p.returncode); bad=1
lg=logof(e,sid); st=replay(lg); ids=[a for a,_ in st]; assert st[-1][1]==stored(e,sid)
byid={a:(op,t) for a,op,t in lg}
import bisect
facts=n=0; errs=collections.Counter()
for role,o,p in ps:
    if not os.path.exists(o): continue
    role,rec,acks,er=pickle.load(open(o,'rb')); os.remove(o)
    for k,v in er.items(): errs[role+' '+k]+=v
    for tk,rm,q in acks:
        if rm: assert byid[tk]==('REMOVE',q),(tk,q)
    for lo,hi,kind,q,a in rec:
        n+=1; i0=bisect.bisect_right(ids,lo)-1; i1=bisect.bisect_right(ids,hi)-1; good=False
        for c in range(i0,i1+1):
            w=truth(s,st[c][1])
            if kind=='many': good=a==w; m=len(a)
            else:
                W=dict(zip(GR[s],w)); m=1 if kind=='check' else len(a)
                good=W[q]==a if kind=='check' else all(W[g]==v for g,v in a.items())
            if good: break
        if not good: bad+=1; print('WRONG',role,lo,hi,kind,q,'states',i1-i0+1)
        else: facts+=m
with Session(e) as x:
    b=BitmapStore(x,sid)
    if b.lag(): b.catch_up()
    b.verify(); facts+=full(b,s,st[-1][1],r); w=wm(e,sid); assert w==(lg[-1][0],None),w
    if mode=='graph':
        g=Store(x,sid); assert [g.check(*q) for q in GR[s]]==list(truth(s,st[-1][1])); 
print(url[:4],mode,'seed',seed,'BAD' if bad else 'ok','log',len(lg),'reads',n,'facts',facts,'sig',nsig,'killed',killed,dict(errs))
