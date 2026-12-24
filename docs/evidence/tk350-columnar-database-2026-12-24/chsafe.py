import clickhouse_connect as cc, time, threading, os
def cl(p,**k): return cc.get_client(host='127.0.0.1',port=p,settings=dict(async_insert=0,**k))
a,b=cl(55961),cl(55971)
for x in (a,b):
    x.command('drop table if exists t sync')
    x.command("create table t (k UInt32, v Int32) engine=ReplicatedSummingMergeTree('/clickhouse/t','{replica}') order by k")
def lagrun(label,wset,rset,cut=False):
    w,r=cl(55961,**wset),cl(55971,**rset); stale=0;err='';n=40;base=0
    a.command('truncate table t'); time.sleep(.5); ts=[]
    for i in range(n):
        t=time.perf_counter()
        w.command(f'insert into t values ({i+1},1)'); ts.append(time.perf_counter()-t)
        try: got=r.query('select count() from t').result_rows[0][0]
        except Exception as e: err=str(e)[:160]; got=i+1; 
        stale+= got<i+1
    print(label,': stale reads on the other replica right after the write',stale,'of',n,'median write ms',round(sorted(ts)[n//2]*1000,1),err)
lagrun('default',{},{})
lagrun('insert_quorum=2 + select_sequential_consistency',dict(insert_quorum=2,insert_quorum_parallel=0),dict(select_sequential_consistency=1))
lagrun('insert_quorum=2 only',dict(insert_quorum=2,insert_quorum_parallel=0),{})
# same server
s=0; a.command('truncate table t')
for i in range(40):
    a.command(f'insert into t values ({i+1},1)'); s+=a.query('select count() from t').result_rows[0][0]<i+1
print('same server: stale',s,'of 40')
# replica cut off: revocation not there
b.command('system stop fetches t'); a.command('insert into t values (1000,1)'); time.sleep(1)
print('replica that stopped fetching: rows',b.query('select count() from t where k=1000').result_rows, 'no error;')
b2=cl(55971,select_sequential_consistency=1)
try: print(' with select_sequential_consistency (write without quorum):',b2.query('select count() from t where k=1000').result_rows)
except Exception as e: print(' refused',str(e)[:200])
b2=cl(55971,max_replica_delay_for_distributed_queries=1)
b.command('system start fetches t')
# two tables
for x in 'xy': a.command(f'drop table if exists {x} sync'); a.command(f'create table {x} (k UInt64) engine=MergeTree order by k')
torn=0; seen=0; stop=False
def reader():
    global torn,seen
    r=cl(55961)
    while not stop:
        q=r.query('select (select count() from x),(select count() from y)').result_rows[0]; seen+=1; torn+=q[0]!=q[1]
th=threading.Thread(target=reader); th.start()
for i in range(100): a.command(f'insert into x values ({i})'); a.command(f'insert into y values ({i})')
stop=True; th.join(); print('two inserts, two tables: torn reads',torn,'of',seen)
a.command('create table if not exists z (way UInt8,k UInt64) engine=MergeTree order by (way,k)'); torn=seen=0; stop=False
def reader2():
    global torn,seen
    r=cl(55961)
    while not stop:
        q=r.query('select countIf(way=0),countIf(way=1) from z').result_rows[0]; seen+=1; torn+=q[0]!=q[1]
th=threading.Thread(target=reader2); th.start()
for i in range(100): a.command(f'insert into z select number%2, {i} from numbers(20000)')
stop=True; th.join(); print('one insert, one table: torn reads',torn,'of',seen)
torn=seen=0; stop=False; th=threading.Thread(target=reader2); a.command('truncate table z'); th.start()
for i in range(4): a.command(f'insert into z select number>=1500000, number from numbers(3000000)')
stop=True; th.join(); print('one insert of 3,000,000 rows (over one block): torn reads',torn,'of',seen)
c=cc.get_client(host='127.0.0.1',port=55961,session_id='s1',settings=dict(async_insert=0))
try:
    c.command('begin transaction'); c.command('insert into x values (7777)'); c.command('insert into y values (7777)')
    o=a.query('select count() from x where k=7777').result_rows; c.command('commit'); print('experimental transaction works; outside reader without a transaction before commit saw',o)
    for tb in ('x','t'):
        c.command('begin transaction')
        try: c.command(f'insert into {tb} values (8888{",1" if tb=="t" else ""})'); print(tb,'ok')
        except Exception as e: print(tb,'refused:',str(e)[:230])
        c.command('rollback')
except Exception as e: print('tx',str(e)[:400])
# how long a healthy pair stays apart
b.command('system start fetches t'); a.command('truncate table t'); time.sleep(1); w,r=cl(55961),cl(55971)
for wait in (0,.02,.1,.5):
    s=0; n0=a.query('select count() from t').result_rows[0][0]; time.sleep(.5)
    for i in range(40):
        w.command(f'insert into t values ({n0+i+1},1)'); time.sleep(wait); s+=r.query('select sum(v) from t').result_rows[0][0]<n0+i+1
    print(f'healthy pair, other replica asked {int(wait*1000)} ms after the write: stale',s,'of 40')
