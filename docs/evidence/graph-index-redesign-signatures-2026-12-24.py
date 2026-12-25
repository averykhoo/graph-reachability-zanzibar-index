"""At FULL size (f=1.0), how many audience KEYS would exist? Generator only, no engine, so it runs in about a minute.

Evidence for docs/graph-index-redesign-2026-12-24.md section 3. A key is what an object's answer is derived FROM besides
the people named on the object itself: Jira (project, security level); Confluence the nearest restricted ancestor-or-self
page, else the space. This is an upper bound on shared sets by derivation; equal sets under different keys are not merged.

  python <this> jira open|scoped|team 1.0      |      python <this> confluence open 1.0
"""
import json, sys
from collections import Counter
from benchmarks import atlassian_scale_gen as gen

world, profile, f = sys.argv[1], sys.argv[2], float(sys.argv[3])
w = gen.make_world(world, f, profile=profile)
named = Counter()
n = 0
for t in gen.generate(w):
    n += 1
    if t[3] in ('reporter', 'assignee', 'restricted_viewer', 'restricted_editor'):
        named[t[3]] += 1
ix = w.index
out = dict(world=world, profile=profile, f=f, tuples=n, users=w.n_users, named_tuples=dict(named))
if world == 'jira':
    keys = Counter((ix.t_project[t], (ix.t_level or {}).get(t, -1)) for t in range(ix.n_issues))
    sizes = sorted(keys.values())
    out.update(issues=ix.n_issues, projects=ix.n_projects, keys=len(keys), keys_with_one_issue=sum(1 for s in sizes if s == 1),
               issues_per_key_median=sizes[len(sizes) // 2], issues_per_key_max=sizes[-1])
else:
    key = [0] * ix.n_pages                      # nearest restricted ancestor-or-self, else -(space+1)
    for p in range(ix.n_pages):                 # the generator numbers a parent before its children
        par = ix.p_parent[p]
        if par >= 0 and par >= p:
            raise SystemExit('a parent is numbered after its child: the single pass below would be wrong')
        key[p] = p if p in ix.p_list else (key[par] if par >= 0 else -(ix.p_space[p] + 1))
    keys = Counter(key)
    sizes = sorted(keys.values())
    lists = Counter(tuple(sorted(v)) for v in ix.p_list.values())
    out.update(pages=ix.n_pages, spaces=ix.n_spaces, restricted_pages=len(ix.p_list), keys=len(keys),
               keys_with_one_page=sum(1 for s in sizes if s == 1), pages_per_key_median=sizes[len(sizes) // 2],
               pages_per_key_max=sizes[-1], distinct_viewer_lists=len(lists),
               viewer_list_entries=sum(len(v) for v in ix.p_list.values()))
print(json.dumps(out))
