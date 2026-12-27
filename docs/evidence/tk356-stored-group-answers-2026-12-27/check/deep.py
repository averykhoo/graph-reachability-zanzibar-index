import sys; sys.argv=['x']
import warnings; warnings.simplefilter('ignore')
import st, correct as C, time
from vlib import *
text="""model
  schema 1.1
type user
type group
  relations
    define banned: [user]
    define member: [user, group#any] but not banned
    define any: member
"""
ast=parse_schema_ast(text); C.Graph.kind,C.Graph.processor=st.P.Step1Wildcard,st.P.DeltaProcessor
for n in (10,40,120):
    g=C.Graph(text)
    for i in range(1,n): assert g.apply(('any','group',str(i),'member','group',str(i+1)),'add')
    w=st.fixed(g.widx,ast)
    try: t=time.time(); r=w.check('member','group','1','member','group',str(n)); print(n,r,round(time.time()-t,3))
    except RecursionError: print(n,'RecursionError')
