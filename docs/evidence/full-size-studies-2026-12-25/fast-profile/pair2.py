import psycopg2, fp, mem, sys
out=[]; real=mem.Mem.ex
def ex(self,q,p=None):
    if q in mem.FIXED and 'zanzibar_edge' in mem.FIXED[q][1] and mem.FIXED[q][1].startswith('SELECT') and 'x' in p: out.append((mem.FIXED[q][1],dict(p)))
    return real(self,q,p)
mem.Mem.ex=ex
sys.argv=['fp','cpu','1000i','sqlite','1','X+mwrsj','widest']; fp.main(); 
c=psycopg2.connect('host=127.0.0.1 port=56011 user=postgres dbname=t1000i'); k=c.cursor(); pid=c.get_backend_pid(); res=[]
for q,p in out[:40]:
    k.execute(q,p); a=fp.backend(pid); k.execute(q,p); n=len(k.fetchall()); res.append((round((fp.backend(pid)-a)*1e3,1),n,len(p['x']),len(p.get('y',[])),q[80:],p))
res.sort(key=lambda r:-r[0])
for r in res[:6]: print(r[:5])
for setting in ("on",):
    k.execute(f'set enable_seqscan={setting}; set enable_bitmapscan={setting}')
    q,p=next((q,p) for q,p in out if p is res[0][5]); k.execute('explain (analyze,buffers) '+q,p); print('\n'.join(z[0][:140] for z in k.fetchall()))
