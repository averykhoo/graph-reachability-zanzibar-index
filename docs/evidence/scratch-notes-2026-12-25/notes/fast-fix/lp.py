"""which statements a lookup_reverse sends, by caller"""
import sys,os; sys.argv=['x',*sys.argv[1:]]; exec(open(os.environ['WORK']+'/readcost.py').read().split("def m(name,f):")[0])
from collections import Counter; C=Counter()
import traceback
def h(*a):
    st=[f.name for f in traceback.extract_stack() if '/zanzibar/' in f.filename]; C[' < '.join(reversed(st[-5:]))]+=1
event.listen(e,'before_cursor_execute',h)
for r in rels[:3]:
    s.expire_all(); C.clear(); w.lookup_reverse(r,obj[0],obj[1]); print(world,bench.FORM,r,sum(C.values())); [print('  ',n,k) for k,n in C.most_common(7)]
