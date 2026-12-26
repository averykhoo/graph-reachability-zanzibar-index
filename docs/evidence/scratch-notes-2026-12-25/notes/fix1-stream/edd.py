def ed(p,*ch):
    s=open(p).read()
    for a,b in ch:
        assert s.count(a)==1,(p,s.count(a),a); s=s.replace(a,b)
    open(p,'w').write(s)
ed('docs/tk28-streaming-builder-2026-12-25.md',("## What changed\n","""> **Correction, 2026-12-25, after an independent check. The first version (86a508b) could write a WRONG ALLOW**, on both databases.
> It took the boolean relations of one object in the order the compiler lists them. Relations that are recursive together
> (`inherited: can_view from parent`, `can_view: (owner or inherited) but not banned`) are one stratum, listed by name, not by
> need. So `can_view` could be worked out while `inherited` still read as empty: the viewer from above was lost, and a relation
> `but not can_view` let that person in (RUN: three tuples, 3 of 6 pairs of names). It was never released or pushed.
>
> - **Repair:** `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._boolean_relations` puts them in order, once per type,
>   so it costs nothing per object (RUN: `count.py` before and after, no difference beyond noise). And a relation read too early now
>   stops the build instead of reading as empty.
> - **Why no test saw it:** no world had two relations of one page that are recursive together, listed in the wrong order. New: the
>   family `helpers`, with drawn names, and `test_a_helper_relation_is_worked_out_before_its_reader`, all six pairs of names against
>   the oracle. On the first version 8 of these tests are red.
> - **Four more sabotages.** The check found two rules that no test noticed: the key of the shared-audience cache, and the reference
>   counts once more than 4,096 different sets are in use. The sabotage tests now run with that limit at 2.
> - **947 more worlds, none different** (RUN, `campaign.txt`): 737 on SQLite and 210 on PostgreSQL, 477 of them from the check's
>   own generator.
> - The measurements below are of the first version. Pairs, nodes and residues of Jira and Confluence at f = 0.03 are the same
>   after the repair (RUN, `count.py`); their names happened to sort well.

## What changed
"""),
("| seven families of random worlds","| eight families of random worlds"),
("before the commit 2,540 more worlds on SQLite, no difference (RUN, `campaign.txt`)","2,540 more worlds on SQLite before the first commit, 947 on both databases after the repair, no difference (RUN, `campaign.txt`)"),
("(`test_sabotage`, 17 of them, and two","(`test_sabotage`, 21 of them, and two"),
("## Limits\n","""## Limits

- **Found by the check, older than this and not fixed:** asking whether a USERSET is a member (`page:p0#can_view` of a page 100 levels
  below) raises `RecursionError` in the read path. The same with either builder, over equal rows (RUN, 100 and 600 levels); a person
  at that depth is answered.
"""),
)
ed('formal/CORRESPONDENCE.md',("""    `build_index` took the tuple-by-tuple load for a recursive schema.
""","""    `build_index` took the tuple-by-tuple load for a recursive schema.
  - *Order inside one object.* `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._boolean_relations`: each boolean
    relation after those it reads there. A stratum does not say it, because it holds a whole recursive component. Until this
    was added (the same day) the builder could lose a member, and so allow through a `but not`.
"""))
