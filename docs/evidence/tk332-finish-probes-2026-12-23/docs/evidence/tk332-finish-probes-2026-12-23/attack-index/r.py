src=open('p.py').read().split("e=eng('a.db')")[0]; exec(src)
D='''type user
type doc
  relations
    define editor: [user]
    define banned: [user]
    define viewer: editor but not banned
type item
  relations
    define parent: [doc]
    define viewer: viewer from parent
'''
for shp in ({('doc','editor')},{('doc','banned')},{('item','parent')}):
    e=eng('c.db'); s=Session(e)
    try:
        a=Store(s,'x',schema=D,object_wildcard_shapes=frozenset(shp)); print(shp,'accepted')
        a.add_tuple('user:alice','editor','doc:d1')
        if shp=={('doc','editor')}: a.add_tuple('user:alice','editor','doc:*')
        if shp=={('item','parent')}: a.add_tuple('doc:d1','parent','item:*')
        l=a.lookup('user:alice'); print(a.result_keys(l),l.markers)
        se=a.source.engine; r=se.lookup('...','user','alice'); print(' set',se.result_keys(r),r.markers)
    except Exception as ex: print(shp,type(ex).__name__,str(ex)[:160])
