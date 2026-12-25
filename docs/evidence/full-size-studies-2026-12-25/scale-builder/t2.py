from cmpx import *
n,s,o,t,g=[x for x in T._CORPORA if x[0]=='rc2_star_tupleset'][0]
rs=parse_openfga_schema(s); print(rs.schema_info.subject_wildcard_shapes, rs.schema_info.bridged_in_shapes)
d,st=compare(s,o,t); print(st)
for x in d: print(x[0],x[1]); [print('  ',y) for y in x[2]]
print(t)
k=Collect(); b=Builder(rs,rs.schema_info,k)
o=b._plain
def p(c,r,d): print('plain',c.star,c.t,c.o,r,d,{x:b.S.get(x) for x in d}); o(c,r,d)
b._plain=p; b.build(t); print(b.keepSp,b.any_shapes,b.types)
