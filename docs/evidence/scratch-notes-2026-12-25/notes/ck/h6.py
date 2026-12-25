from common import *
import threading,time
from tests.test_bitmap_read_isolation import SCHEMA
e=create_engine(PG,isolation_level='READ COMMITTED',pool_size=10)
SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e)
stale=built=0; ref=0
for k in range(70):
    sid=f'b{k}'; stop=[0]; res={}
    with Session(e) as s:
        b=BitmapStore(s,sid,schema=SCHEMA)
        for i in range(30): b.add_tuple('...','user',f'u{i}','viewer','doc','d')
    def w():
        with Session(e) as s:
            b=BitmapStore(s,sid)
            for i in range(30):
                time.sleep(random.random()*.12)
                try: b.remove_tuple('...','user',f'u{i}','viewer','doc','d'); res['gone']=i
                except zanzibar.GraphIndexOwnsWrites: return
    t=threading.Thread(target=w); t.start(); time.sleep(.1+random.random()*.3)
    with Session(e) as s:
        try: build_index(s,sid)
        except RuntimeError: ref+=1; t.join(); continue
        built+=1; t.join(); g=Store(s,sid)
        time.sleep(.2); s.rollback()
        q=('...','user',f"u{res.get('gone',0)}",'ok','doc','d')
        if 'gone' in res and g.check(*q): stale+=1; print(sid,'revoked',q[2],'graph Store still says',g.check(*q),'lag',g.lag())
print('built',built,'refused as not quiescent',ref,'stale ALLOW',stale)
