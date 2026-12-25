import psycopg2, fp, mem, sys, json
out=[]
real=mem.Mem.ex
def ex(self,q,p=None):
    if p and 'x' in p and 'y' in p: out.append((list(p['x']),list(p['y'])))
    return real(self,q,p)
mem.Mem.ex=ex
sys.argv=['fp','cpu','1000i','sqlite','1','X+mwrsj','widest']; fp.main()
out=[o for o in out if len(o[0])*len(o[1])>200]; out.sort(key=lambda o:-len(o[0])*len(o[1])); out=out[:8]
c=psycopg2.connect('host=127.0.0.1 port=56011 user=postgres dbname=t1000i'); k=c.cursor(); pid=c.get_backend_pid(); cols='subject_id, object_id, id, direct_edge_count, indirect_edge_count, derived'
qs={'any-any': f"select {cols} from zanzibar_edge where store_id='gidx' and subject_id=any(%(x)s) and object_id=any(%(y)s)",
 'loop over subjects': f"select e.* from unnest(%(x)s) s cross join lateral (select {cols} from zanzibar_edge where store_id='gidx' and subject_id=s and object_id=any(%(y)s) offset 0) e",
 'loop over pairs': f"select e.* from unnest(%(x)s) s cross join unnest(%(y)s) o cross join lateral (select {cols} from zanzibar_edge where store_id='gidx' and subject_id=s and object_id=o offset 0) e"}
for x,y in out:
    r=[len(x),len(y)]
    for n,q in qs.items():
        k.execute(q,dict(x=x,y=y)); a=fp.backend(pid); k.execute(q,dict(x=x,y=y)); g=len(k.fetchall()); r+=[n,round((fp.backend(pid)-a)*1e3,1),g]
    print(r)
x,y=out[0]; k.execute('explain (analyze,buffers) '+qs['any-any'],dict(x=x,y=y)); print('\n'.join(z[0][:150] for z in k.fetchall()))
