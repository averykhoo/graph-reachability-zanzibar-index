p='docs/tk350-full-size-plan-2026-12-25.md'; s=open(p).read()
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(s.count(a),a); s=s.replace(a,b)
R("""> **Correction 2026-12-25 (b), after""","""> **Correction 2026-12-25 (c), after an independent check of the prototype (section 14):** two parts of the design were wrong and are changed in place below.
> (1) **Node ids.** The builder numbered nodes from 1 on every build: a second store in the database failed, and a rebuilt store gave old ids to new names, which could show a caller a wrong
> name. It now takes ids from the database's own sequence, never twice (section 6). Without that, step 1 and the upgrade by `rebuild_index` were not safe to build. (2) **A lookup of one relation
> cost in proportion to the site.** A fifth table, `zanzibar_reach_where`, now names the chunks that hold an answer (sections 3 and 4). (3) One lookup is still not answer-sized, and never was:
> what the members of a group can see AS A GROUP (section 14, build list row 7). (4) Kill rule 4 stays red on PostgreSQL and is the owner's call. Section 13 holds the figures of the changed code.

> **Correction 2026-12-25 (b), after""")
R("Three tables, no foreign keys","Five tables (the plan first had three; the prototype added `family` and `where`), no foreign keys")
R("""- `zanzibar_index_form(store_id""","""- `zanzibar_reach_family(store_id, chunk, type, predicate, body)`: which ids of a chunk of 4,096 are nodes of one relation.
- `zanzibar_reach_where(subject_id, type, predicate, block, chunks)`: in which of 60 neighbouring chunks the subject reaches a node of that relation, one bit each in a plain integer, so that
  the one statement of a lookup can pick its rows. Kept for every relation a lookup can ask for, not for the leaf relations of boolean rules.
- `zanzibar_index_form(store_id""")
R("| what can X see | 1 for X's rows (all of X's reach, 0.4 to 0.6 MB at full size), then names by id in pieces of 900, or a range of `zanzibar_node` when the answer is dense | the second","| what can X see, one relation | 1, which reads the chunks named by `zanzibar_reach_where` and, by full key, the two rows of each: every chunk read holds an answer. Then names by id in pieces of 900, or a range of `zanzibar_node` when the answer is dense | the second")
R("(READ, `models.py::Node`, `sqlite_autoincrement`, TK154); a name that is gone drops out |","(READ, `models.py::Node`, `sqlite_autoincrement`, TK154), and the builder must keep to that (section 6); a name that is gone drops out. A bit missing in `zanzibar_reach_where` hides an answer, a bit too many costs a read: neither can allow |")
R("| who can see Y | 1 for Y's rows, then names as above |","| who can see Y | 1 for Y's rows; past 900 subjects 1 more that keeps those of the relation asked for; then names as above |")
R("no empty row; counts only on members.","no empty row; counts only on members; `zanzibar_reach_where` is exactly what pairs and families say; no row of a node that is gone.")
R("Node ids: dense, one object's nodes together, the sequence moved on after the build.","Node ids: one object's nodes together.\n- **Node ids come from the sequence behind `zanzibar_node.id`, in runs of up to 65,536 drawn while the build goes on** (`nextval` over a series on PostgreSQL, `sqlite_sequence` on SQLite),\n  so no id is given twice, by a second store, a rebuild or a build rolled back. No lock: a writer of another store that draws in between only splits a run, and the builder goes on after the gap.\n  The sequence is never set back. A build leaves at most 65,535 ids unused, and for a large store up to 131,072 more so that its users share one row (RUN and tested, section 14).")
R("2. To move a store: `rebuild_index` with the new form, from the tuples, in one transaction; replicas","2. To move a store: `rebuild_index` with the new form, from the tuples, in one transaction, node ids from the sequence (section 6), so that an answer a caller still holds finds no name instead of a\n   wrong one; replicas")
R("(three new tables)","(five new tables, one new index)")
R("| 1 | Streaming builder into today's tables, replacing both bulk modules | M | nothing | row identity","| 1 | Streaming builder into today's tables, replacing both bulk modules, **with node ids from the sequence** | M | nothing | a second store in one database; a rebuild from other facts gives no old id to a new name; two builders and a writer of a third store at once (PostgreSQL leg); row identity")
R("| 3 | The three tables, the form row","| 3 | The five tables, the form row")
R("| later | nodes","| 7 | Lookups for a userset as the subject (\"what can `group:x#member` see\") by set operations over the stored rows, on both forms | M | 3 | the lookup oracle; today one check per object and boolean relation (section 14) |\n| later | nodes")
open(p,'w').write(s)
