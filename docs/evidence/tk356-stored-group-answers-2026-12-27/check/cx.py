import sys,warnings
warnings.simplefilter('ignore')
ARG=sys.argv[:1]; sys.argv=ARG
W='.'
sys.path.insert(0, W+'/docs/evidence/tk356-stored-group-answers-2026-12-27')
from tests import oracle as O
import worlds as WW, proto as P, correct as C
from shapes import Analysis
from zanzibar.schema.parser import parse_schema_ast
from zanzibar.graphindex.processor import DeltaProcessor
CASES={
'grant':("""model
  schema 1.1
type user
type group
  relations
    define member: [user, group#any]
    define any: member
type doc
  relations
    define blocked: [user, group#member]
    define viewer: [user, group#member] but not blocked
""",[('any','group','1','member','group','2'),('member','group','2','viewer','doc','1')],('member','group','1','viewer','doc','1')),
'grant-allow':("""model
  schema 1.1
type user
type group
  relations
    define member: [user, group#any]
    define any: member
type doc
  relations
    define blocked: [group#member]
    define viewer: [group#member] but not blocked
""",[('any','group','1','member','group','2'),('member','group','2','blocked','doc','1'),('member','group','1','viewer','doc','1')],('member','group','1','viewer','doc','1')),
'shape-only':("""model
  schema 1.1
type user
type group
  relations
    define member: [user, group#any]
    define any: member
    define banned: [user]
    define active: member but not banned
""",[('any','group','1','member','group','2')],('member','group','1','active','group','2')),
'tainted-self':("""model
  schema 1.1
type user
type group
  relations
    define banned: [user]
    define member: [user, group#any] but not banned
    define any: member
""",[('any','group','1','member','group','2')],('member','group','1','member','group','2')),
'from':("""model
  schema 1.1
type user
type folder
  relations
    define parent: [folder]
    define viewer: [user] or can_view from parent
    define can_view: viewer
type doc
  relations
    define parent: [folder]
    define blocked: [user]
    define viewer: viewer from parent but not blocked
""",[('...','folder','1','parent','folder','2'),('...','folder','2','parent','doc','1')],('viewer','folder','1','viewer','doc','1')),
}
for nm,(text,tu,q) in CASES.items():
    a=Analysis(parse_schema_ast(text)); s=(q[1],q[0])
    print(nm,'cross',a.cross_shapes(),'changed',a.changed(*s),'tainted',sorted(a.tainted))
    print('  oracle with rule',O.Oracle(text,[O.OracleTuple(*t) for t in tu]).check(*q),'without',WW.NOSELF.Oracle(text,[WW.NOSELF.OracleTuple(*t) for t in tu]).check(*q))
    for label,k,p in (('C',P.ProtoWildcard,P.ProtoProcessor),('step1',P.Step1Wildcard,DeltaProcessor)):
        C.Graph.kind,C.Graph.processor=k,p
        g=C.Graph(text)
        assert all(g.apply(t,'add') for t in tu)
        print('  prototype',label,g.widx.check(*q))
    import st; w=st.fixed(g.widx,parse_schema_ast(text)); print('  repaired analysis',w.check(*q), {k:sorted(v) for k,v in w.moved.items()})
    from zanzibar.graphindex.wildcard import WildcardIndex; print('  product today',WildcardIndex(g.widx.idx,g.widx.schema_info).check(*q))
