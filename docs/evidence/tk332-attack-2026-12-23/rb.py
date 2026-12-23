import sys; sys.argv=['x','1','1','admit']; sys.path.insert(0,'.')
import fz
from fz import BitmapEngine, db
S='type user\ntype doc\n  relations\n    define v: [user]\n    define w: [user]\n    define b: [user]\n    define x: v but not b\n'
T=('...','user','a','v','doc','d'); B=('...','user','a','b','doc','d')
def rows(): return db.s.exec(__import__('sqlalchemy').text('select count(*) from zanzibar_relation_tuple')).scalar()
for name in ('bitmap','setengine'):
    e=(BitmapEngine if name=='bitmap' else fz.SetEngine)(db.s,'rb'+name,S); db.s.commit()
    (e.add_tuple)(*T); db.s.rollback()
    print(name,'rolled-back add: check',e.check(*T),'| re-add returns',e.add_tuple(*T)); db.s.commit()
    print('   stored rows',rows(),'check',e.check(*T)); e.rebuild(); print('   after rebuild(): check',e.check(*T),'add',e.add_tuple(*T)); db.s.commit(); print('   check',e.check(*T))
    e.remove_tuple(*T); db.s.rollback()
    try: r=e.remove_tuple(*T)
    except Exception as x: r=type(x).__name__
    print('   rolled-back remove, then remove again:',r,'check',e.check(*T))
