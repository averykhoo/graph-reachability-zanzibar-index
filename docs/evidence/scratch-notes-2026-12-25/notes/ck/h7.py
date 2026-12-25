from common import *
from tests.test_bitmap_read_isolation import SCHEMA
from zanzibar.setengine import RelationTuple as RT
kind=sys.argv[1]; e=engine(kind,pool=NullPool)
def cnt(f):
    n=[];h=lambda c,cu,st,*a:n.append(st); event.listen(e,'before_cursor_execute',h)
    try: f()
    finally: event.remove(e,'before_cursor_execute',h)
    return n
from sqlalchemy import insert
for N in (50,3000,40000):
    sid=f'n{N}'
    with Session(e) as s:
        save_schema(s,sid,SCHEMA); s.commit()
        s.execute(insert(TUP),[dict(store_id=sid,**dict(zip(COL,('...','user',f'u{i}','viewer','doc',f'd{i%(N//10)}')))) for i in range(N)]); s.commit()
        build_bitmap_view(s,sid); 
        o=cnt(lambda:BitmapStore(s,sid)); assert not any('relation_tuple' in x for x in o)
        b=BitmapStore(s,sid); t=('...','user','new','viewer','doc','d1')
        r={'open':len(o),'add':len(cnt(lambda:b.add_tuple(*t))),'dup':len(cnt(lambda:b.add_tuple(*t))),'rm':len(cnt(lambda:b.remove_tuple(*t))),
           'check':len(cnt(lambda:b.check('...','user','u1','ok','doc','d1'))),'many':len(cnt(lambda:b.check_many([('...','user',f'u{i}','ok','doc',f'd{i%5}') for i in range(50)]))),
           'lookup':len(cnt(lambda:b.lookup('user:u1'))),'rev':len(cnt(lambda:b.lookup_reverse('ok','doc:d1'))),'expand':len(cnt(lambda:b.expand('ok','doc:d1')))}
        for n,f in {'check':lambda:b.check('...','user','u1','ok','doc','d1'),'add':lambda:b.add_tuple(*t),'rm':lambda:b.remove_tuple(*t)}.items():
            bad=[x[:160] for x in cnt(f) if 'FROM zanzibar_relation_tuple' in x and not x.startswith('DELETE')]; assert not bad,bad
        print(kind,N,r)
