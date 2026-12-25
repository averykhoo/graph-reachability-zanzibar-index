import psycopg2, sys, json
c=psycopg2.connect('host=127.0.0.1 port=56011 user=postgres dbname=t300i'); k=c.cursor()
k.execute("select predicate,type,name,wildcard from zanzibar_node where store_id='gidx' and type='ticket' order by id limit 225 offset 500"); keys=k.fetchall()
cols='id,predicate,type,name,wildcard,implicit,reference_count'
def ex(label,q,p):
    for _ in range(2):
        k.execute('explain (analyze, buffers) '+q,p); r=[x[0] for x in k.fetchall()]
    print('##',label); print('\n'.join(x[:170] for x in r if 'time' in x.lower() or 'Scan' in x or 'Buffers' in x)[:1200])
ex('row-value IN list (today)', f"select {cols} from zanzibar_node where store_id='gidx' and (predicate,type,name,wildcard) in %s", (tuple(keys),))
ex('IN (select from unnest)', f"select {cols} from zanzibar_node where store_id='gidx' and (predicate,type,name,wildcard) in (select * from unnest(%s::text[],%s::text[],%s::text[],%s::text[]))", [list(x) for x in zip(*keys)])
ex('VALUES join', f"select {cols} from zanzibar_node where store_id='gidx' and (predicate,type,name,wildcard) in (values "+','.join(['(%s,%s,%s,%s)']*len(keys))+')', [y for x in keys for y in x])
k.execute("select id from zanzibar_node order by id desc limit 1"); 
c.rollback(); c.close()
