import psycopg2, sys, fp
c=psycopg2.connect('host=127.0.0.1 port=56011 user=postgres dbname=x300i'); k=c.cursor(); pid=c.get_backend_pid()
k.execute("select predicate,type,name,wildcard from zanzibar_node where store_id='gidx' and type='ticket' order by id limit 225 offset 500"); keys=k.fetchall()
cols='id,predicate,type,name,wildcard,implicit,reference_count'
def t(label,f,n=20):
    f(); a=fp.backend(pid)
    for _ in range(n): f()
    print(label, round((fp.backend(pid)-a)/n*1e3,2),'ms server')
def run(q,p): k.execute(q,p); return k.fetchall()
by={}
for p,ty,n,w in keys: by.setdefault((p,ty,w),[]).append(n)
print(len(by),'groups')
t('row-value IN list (today)', lambda: run(f"select {cols} from zanzibar_node where store_id='gidx' and (predicate,type,name,wildcard) in %s", (tuple(keys),)))
t('IN (select unnest)', lambda: run(f"select {cols} from zanzibar_node where store_id='gidx' and (predicate,type,name,wildcard) in (select * from unnest(%s::text[],%s::text[],%s::text[],%s::text[]))", [list(x) for x in zip(*keys)]))
t('name = ANY, one per (predicate,type)', lambda: [run(f"select {cols} from zanzibar_node where store_id='gidx' and predicate=%s and type=%s and wildcard=%s and name = any(%s)", (p,ty,w,ns)) for (p,ty,w),ns in by.items()])
t('name IN (..), one per (predicate,type)', lambda: [run(f"select {cols} from zanzibar_node where store_id='gidx' and predicate=%s and type=%s and wildcard=%s and name in %s", (p,ty,w,tuple(ns))) for (p,ty,w),ns in by.items()])
k.execute("select subject_id, object_id from zanzibar_edge order by id desc limit 200000"); import random; r=random.Random(1); ps=r.sample(k.fetchall(),400)
t('edge pairs row-value IN 400', lambda: run("select id from zanzibar_edge where store_id='gidx' and (subject_id,object_id) in %s",(tuple(ps),)),10)
t('edge pairs IN (select unnest) 400', lambda: run("select id from zanzibar_edge where store_id='gidx' and (subject_id,object_id) in (select * from unnest(%s,%s))",[list(x) for x in zip(*ps)]),10)
k.execute("explain select id from zanzibar_edge where store_id='gidx' and (subject_id,object_id) in (select * from unnest(%s,%s))",[list(x) for x in zip(*ps)]); print(*k.fetchall(),sep='\n')
