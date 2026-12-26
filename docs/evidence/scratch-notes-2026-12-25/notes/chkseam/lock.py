import warnings,sys; warnings.simplefilter('ignore')
exec(open('../notes/chkseam/cost.py').read().split('U=lambda')[0])
e=create_engine('postgresql+psycopg2://postgres@127.0.0.1:55917/chks_tst'); SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,'x',schema=T); s.commit()
st.add_tuple('...','folder','f','parent','doc','d'); L=[]
event.listen(e,'before_cursor_execute',lambda c,cu,sql,p,ctx,m: L.append(' '.join(sql.split())))
event.listen(e,'commit',lambda c: L.append('COMMIT'))
for f,t in ((st.add_tuple,('...','user','u','viewer','folder','f')),(st.remove_tuple,('...','user','u','viewer','folder','f'))):
    L.clear(); f(*t); print(len(L)); [print('  ',i,x[:60],'...',x[-90:]) for i,x in enumerate(L) if 'FOR UPDATE' in x or 'FOR SHARE' in x or x=='COMMIT']; print('  first index read/write at',next(i for i,x in enumerate(L) if 'zanzibar_node' in x or 'zanzibar_edge' in x))
