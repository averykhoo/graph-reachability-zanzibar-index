"""opens.py ROUNDS SEED: first opens, builds, adopts, bitmap writers on one id (schema there), threads, own engines"""
import sys,random,threading,warnings,collections,time; warnings.simplefilter('ignore')
from sqlalchemy import text
from sqlmodel import Session,SQLModel,create_engine
from zanzibar.store import Store,build_index,save_schema,TupleSource
from zanzibar.store.bitmap import BitmapStore
from storm import U,S,GRID
from tests.oracle import Oracle,OracleTuple
E=[create_engine(U,isolation_level='READ COMMITTED') for _ in range(6)]; SQLModel.metadata.create_all(E[0])
rng=random.Random(int(sys.argv[2])); C=collections.Counter(); bad=0
for i in range(int(sys.argv[1])):
    sid=f'o{sys.argv[2]}-{i}-{time.time():.0f}'; two=i%4==3; idx=sid+'x' if two else sid
    with Session(E[0]) as s:
        b=BitmapStore(s,sid,schema=S); b.add_tuple('user:u','viewer','doc:d'); b.add_tuple('user:v','viewer','doc:e'); b.add_tuple('user:v','blocked','doc:e')
        if two and rng.random()<.5: save_schema(s,idx,S); s.commit()
    acts={'store':lambda s:Store(s,sid).catch_up(),'async':lambda s:Store(s,sid,sync=False).catch_up(),'build':lambda s:build_index(s,sid,index_store_id=idx),
      'buildinc':lambda s:build_index(s,sid,index_store_id=idx,bulk=False),'adopt':lambda s:Store.adopt(s,sid),
      'bw':lambda s:BitmapStore(s,sid).remove_tuple('user:u','viewer','doc:d'),'rebuild':lambda s:BitmapStore(s,sid).rebuild(),
      'cu':lambda s:BitmapStore(s,sid).catch_up(),'ver':lambda s:BitmapStore(s,sid).verify(),'gw':lambda s:Store(s,sid).add_tuple('user:w','viewer','doc:f')}
    pick=[rng.choice(['store','async']),rng.choice(['build','buildinc','adopt']),'bw',*rng.sample(sorted(acts),3)]
    out=[None]*6; bar=threading.Barrier(6); lag=[rng.random()*.06 for _ in range(6)]
    def go(k):
        with Session(E[k]) as s:
            bar.wait(); time.sleep(lag[k])
            try: acts[pick[k]](s); out[k]='ok'
            except Exception as e: out[k]=type(e).__name__+('' if type(e).__name__ in('IndexExists','GraphIndexOwnsWrites','AdmissionRejected') else ' '+str(e)[:160].replace('\n',' '))
    ts=[threading.Thread(target=go,args=(k,)) for k in range(6)]; [t.start() for t in ts]; [t.join(60) for t in ts]
    for p,o in zip(pick,out): C[p+(' two' if two else '')+' '+str(o)]+=1
    with Session(E[0]) as s:
        tup=s.execute(text('select subject_predicate,subject_type,subject_name,relation,object_type,object_name from zanzibar_relation_tuple where store_id=:s'),{'s':sid}).all()
        o=Oracle(S,[OracleTuple(*t) for t in tup]); want=[o.check(*q) for q in GRID]; s.rollback()
        g=Store(s,sid); lagn=g.lag(); C[f'final lag {min(lagn,1)}']+=1; g.catch_up(); b=BitmapStore(s,sid)
        if not (g.check_many(GRID)==want==b.check_many(GRID) and b.verify()): bad+=1; print('WRONG',sid,pick,out)
        if two:
            r=s.execute(text('select source_store_id from zanzibar_index_cursor where index_store_id=:s'),{'s':idx}).all(); 
            if len(r)>1: bad+=1; print('CURSORS',r)
print('bad',bad); [print('  ',v,k) for k,v in sorted(C.items())]
