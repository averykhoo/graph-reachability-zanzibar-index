def ed(p,*prs):
    s=open(p).read()
    for a,b in prs:
        assert s.count(a)>=1,(p,a[:80]); s=s.replace(a,b,1)
    open(p,'w').write(s)
ed('CHANGELOG.md',("""That is so with the default `bulk=True`. With `bulk=False`, and
for a schema where a relation using `and` / `but not` is recursive, they still write a row for each
pair.""","""That is so with the default `bulk=True`. With `bulk=False` they
still write a row for each pair."""),
("""Recursion through the subtracted
  side is still refused. `build_index` and `rebuild_index` use the slower row-by-row constructor for
  such a schema (`BuildReport.constructor` is `'incremental'`).
""","""Recursion through the subtracted
  side is still refused.
"""),
("""- `build_index` and `Store.adopt` make other writers""","""- **`build_index`, `rebuild_index` and `Store.adopt` have a new builder** (`bulk=True`, the default). It
  works the index out as compressed sets, one object at a time, and then writes the rows, on PostgreSQL
  with `COPY` inside the same transaction. The rows are the same as before, but for their ids. It is
  faster, and its memory grows with the tuples and names, no longer with the pairs of the index: see
  MEASURED. It needs room for a temporary file while it runs. It takes recursive schemas too.
- `build_index` and `Store.adopt` make other writers"""))
ed('userdocs/reference/changelog.md',("""With `bulk=False`, and for a schema where a relation using `and` / `but not` is recursive,
  they still write a row for each pair.""","""With `bulk=False` they still write a row for each pair."""),
("- **`build_index` and `rebuild_index` write one","- **`build_index`, `rebuild_index` and `Store.adopt` are faster and need less memory**, which no longer\n  grows with the size of the index. They need room for a temporary file while they run.\n- **`build_index` and `rebuild_index` write one"))
