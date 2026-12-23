---
type: Decision
id: DEC-43
title: 'Build a third backend: a materialized roaring-bitmap engine (set engine on disk), fable to design it first'
actor: owner
decided: 2026-12-12
session: 2026-12-12c
decision_status: ACCEPTED
body_sha: sha256:d888c91fc7908a21dc49beead63e7515d8c94e62bbf695b60022c1f5a89d7181
---

Owner, 2026-12-12, verbatim (the bitmap-engine discussion in chat, session 2026-12-12c):

"Okay what if we did the same thing as we do now, but we store the user layer as roaring bitmaps and everything as as usual? Maybe one layer up also has to be roaring? Or how would it work, do I need everything to be roaring bitmaps, and basically run the set engine in the db and precache everything? Because I feel like the equivalence proof might work about the same, just that the roaring bitmap doesn't store counts so we can't use it as a core thing in the graph index, so we would need one more row per user that just keeps their permissions, otherwise any change would be a full cascade and recompute just to get the new bitmap? Unless of course every single entity has their own bitmap and every update cascades downwards, I guess that's not too much worse than what we do now in the graph index, but it would make removals tricky since I would need a recompute from the nodes parents downwards"

"Schemas are arbitrary and users and groups may not exist so I would not do it as written but I get the idea, leaf node type plus one level up? But what if we used graph and just materialized bitmaps? Would that be easier? Slower? 

And yeah what would it take to support the full list of features with the new bitmap thing? I suppose we have one row in the db per entity, every entity has an id and all direct parents as a bitmap? Tbh this sounds like basically the set engine but on disk and materialized"

"New task to build the new engine and test it out, a whole new way to do it is not bad, helps with correctness too

For this to be equivalent to the graph engine, we would need to store the entity's id, parents, and materialized ancestors, children, and materialized descendants. So any update starts getting pretty insane, but in theory it should be about no worse off than the graph engine? We might need to steal ideas from there to make this work, can you ask fable to think about it"

Reading (agent's, PROVISIONAL): build a third backend, a materialized roaring-bitmap engine (the set engine's semantics, persisted and maintained incrementally), held equal to the set engine and graph index by the oracle; the design is to be thought through by a fable agent first (owner asked), borrowing graph-index ideas where they help. Driven by the DEC-42 lookup bar.

## Amendments

- **2026-12-12d (claude-code/claude-opus-5-5):** Owner, 2026-12-12, verbatim, answering the design's open call (is a constant-time per-user bitmap a requirement or a means):

  "Iirc plain lookups aren't under 0.5s? But I also do want to get a users (or an entity's) roaring bitmap, since that's what I would need for filtering lists eg search, or for stuffing into a query so I can pull only rows a user is allowed to see

  Btw how big is a roaring bitmap? Would it be cheaper to build a bloom or xor filter the use that for fast filtering, then filter it one more time with checks at the end?"

  Reading (agent's, PROVISIONAL): the roaring bitmap per subject (any entity, not only users) is a REQUIRED output form (search filtering, pushing into a SQL query), so TK-332 delivers lookup_bitmap (TK-318's surface) on the new engine. Constant time was not stated as required; the bar stays DEC-42's 0.5 s, so pins are built only if the stage-0 probe shows on-demand bitmaps miss it.

- **2026-12-12e (claude-code/claude-opus-5-5):** Owner, 2026-12-12, verbatim (proposing an alternative):

  "Yeah I mean like just use the graph engine as is and build an xor filter on demand and cache in the db, invalidate cache directly instead of using a dirty bit on any update to the entity which will touch that row anyway so it's not a lot more logic"

  Status: an idea under discussion, not yet a decision; the agent's assessment is in the 2026-12-12e chat and on TK-332's log.

- **2026-12-13a (claude-code/claude-opus-5-5):** Owner, 2026-12-13, verbatim, choosing between the two ways forward offered in chat (1: graph index plus a cached roaring bitmap per subject; 2: TK-332's stage-0 probe first):

  "Okay we can try this cheap option to support the bitmaps in the graph engine, and yes let's do option 2 first. But I still do want to try out the roaring bitmaps based engine, so building and benchmarking that should be one or two tasks on the board"

  Reading (agent's, PROVISIONAL): the stage-0 probe goes first (NEXT); the graph-index roaring cache is filed and follows it; the bitmap engine is built and benchmarked whatever the probe says (the probe informs the design, it is no longer a kill gate for building). Board: TK-333 probe, TK-332 build, TK-334 benchmark, TK-335 graph cache.

- **2026-12-22a (claude-code/claude-opus-5-6):** Owner, 2026-12-22, verbatim (in chat, session 2026-12-22a, while TK-330 and the R6 triple plan were running):

  "While you're at it go try and see how a roaring based engine would work, go coordinate ultracode and see what you can get done"

  Reading (agent's, PROVISIONAL): TK-332 is worked now, alongside the NOW/NEXT rows, through a multi-agent workflow. "Try and see" is read as an exploratory build: a working prototype checked against the oracle and first measurements, committed locally if it is sound, not a release or a finished third backend.

- **2026-12-23a (claude-code/cloud):** Owner, 2026-12-23, verbatim (in chat, session 2026-12-23a, while the 0.1.4 fix TK-347 was running):

  "When you're done and pushed then go get the roaring engine and index done, use ultracode"

  Reading (agent's, PROVISIONAL): after the 0.1.4 work is finished and pushed on the session branch, finish both roaring pieces by multi-agent workflow. "Engine" = the third backend (TK-333 full-size probe, TK-332 remaining stages, TK-334 benchmark). "Index" = roaring bitmaps on the graph index: the per-subject bitmap kept in the database (TK-335) and the counted closure (TK-345), whose own go / no-go measurement comes first. Not read as permission to publish, to move master, or to put either piece in 0.1.4. Read-only design runs before the push; builds and timings after it.

- **2026-12-23a (claude-code/cloud):** Owner, 2026-12-23, verbatim, answering two questions (what identifies a ticket or page in the app; may PostgreSQL install `pg_roaringbitmap`):

  "Even if the keys are numbers I don't think they are necessarily sequential since things get deleted or moved so let's assume it's stringy

  Hmmm let's assume not and let's also try to build this for SQLite which I assume doesn't have a roaring plugin"

  Reading (agent's, PROVISIONAL): object keys are strings, always; no use of the key's shape or order. No database extension on either database. SQLite is a full target of the roaring engine and index, not only a test database. So the map from key to bitmap number is the library's own on both backends, and SQL filtering by the app's string key must work with nothing installed. `pg_roaringbitmap` support is dropped from the plan.
