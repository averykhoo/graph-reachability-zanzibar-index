import sys; sys.argv=['x','0','0']
import warnings; warnings.simplefilter('ignore')
exec(open('../probe/state.py',encoding='utf8').read().split("if __name__")[0])
s=db(); a=BitmapEngine(s,'A',S); b=BitmapEngine(s,'B',S)
a.add('...','user','u0','viewer','doc','secretA'); b.add('...','user','u0','viewer','doc','docB'); s.commit()
print('names', a.result_keys(a.lookup('...','user','u0')), b.result_keys(b.lookup('...','user','u0')))
a.rebuild(); s.commit()
print('B after A.rebuild', b.check('...','user','u0','viewer','doc','docB')); b.check_invariants(); print('invariants ok')
