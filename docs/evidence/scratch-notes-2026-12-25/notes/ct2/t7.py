from cm import *
url=sys.argv[1]; e=eng(url,fresh=True); st=[]
@event.listens_for(e,'before_cursor_execute')
def f(c,cu,s,p,x,m): st.append((s,p))
def cnt(f): st.clear(); f(); return len(st)
for n in (50,2000):
    sid=f'n{n}'
    with Session(e) as x:
        save_schema(x,sid,S1); x.commit()
        x.add_all([RelationTuple(store_id=sid,subject_predicate='...',subject_type='user',subject_name=f'p{i}',relation='viewer',object_type='doc',object_name=f'q{i%(n//5)}') for i in range(n)]); x.commit()
        build_bitmap_view(x,sid); 
        box=[]; a=cnt(lambda: box.append(BitmapStore(x,sid))); print(n,'open',a,'tuple reads',sum('relation_tuple' in s for s,_ in st),end=' ')
        b=box[0]
        print('add',cnt(lambda:b.add_tuple('user:zz','viewer','doc:q1')),'grp',cnt(lambda:b.add_tuple('group:g#member','viewer','doc:q1')),'mem',cnt(lambda:b.add_tuple('user:p3','member','group:g')),'rm',cnt(lambda:b.remove_tuple('user:zz','viewer','doc:q1')),
          'check',cnt(lambda:b.check('user:p3','can','doc:q1')),'lookup',cnt(lambda:b.lookup('user:p3')),'rev',cnt(lambda:b.lookup_reverse('can','doc:q1')),'expand',cnt(lambda:b.expand('can','doc:q1')),'wm',cnt(b.watermark),'lag',cnt(b.lag))
