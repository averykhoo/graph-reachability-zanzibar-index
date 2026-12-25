"""Confluence with a page tree that loops back on itself, against the shipped load."""
from cmpx import *; import atlassian_scale_gen as G
W_=G.make_world('confluence',0.00005,n_users=40); rows=list(G.generate(W_)); ix=W_.index
c=[p for p in range(ix.n_pages) if ix.p_depth[p]==4][0]; top=c
while ix.p_parent[top]>=0: top=ix.p_parent[top]
rows.append(('...','page',f'PG{c}','parent','page',f'PG{top}'))
print(top,c,compare(G.schema_text('confluence'),frozenset(),rows))
