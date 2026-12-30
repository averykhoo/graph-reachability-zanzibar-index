# Directed Acyclic (Multi-)Graph Reachability Indexing for Zanzibar

I can't find any literature on a graph reachability index that works exactly the way I want,
so here we go again on another ~~yak-shaving exercise~~ exploratory side project

This is all an effort to find a way to index zanzibar-like permissions for efficient lookup

**Using the library?** The user documentation (tutorials, how-to guides, reference) is at
<https://averykhoo.github.io/graph-reachability-zanzibar-index/>. This README is the design
notebook behind it.

## What is this

It should be some code that lets you index a directed acyclic graph and look up in constant-ish time:

* given two nodes `u` and `v`, whether there is a path from `u` to `v`
* given one node `u`, all nodes `v'` that have a path from `u`
* given one node `v`, all nodes `u'` that have a path to `v`

And it should allow addition and removal in about linear-ish time
(or constant-ish time, given some assumptions about the out-degree of nodes in the graph):

* adding an edge from `u` to `v`
* removing an edge from `u` to `v`
* adding a new node `u` with no incoming/outgoing edges
* removing a node `u` and all edges to/from `u`

And it should build an index from a given graph in no worse than polynomial time,
and shouldn't take any more than polynomial space.

All this is to help with indexing permissions in [Google Zanzibar](https://zanzibar.tech)

## How does it work

~~Please read the the code to understand how it works.
If it doesn't work then this repo will probably be archived.~~

Claude helped to write explainer docs and update some of this readme.
Start at [`docs/architecture/overview.md`](./docs/architecture/overview.md) for the module map and the short version of everything.
The actual *why* lives in [`docs/architecture/theory.md`](./docs/architecture/theory.md) (path-counting closure, split wildcard nodes, stratified fixpoints, the star-closed set algebra)
and [`docs/architecture/correctness.md`](./docs/architecture/correctness.md) (what's proved by construction vs pinned by redundant implementations, and the known gaps).
The full design specs (with the rejected alternatives) are in [`docs/specs/`](./docs/specs/), decisions distilled in
[`docs/architecture/decision-log.md`](./docs/architecture/decision-log.md).
The code cites the specs by section number (`spec §N` / `boolean spec §N`), so they're reference material, not just history.

## Repo layout

The library is one package, `zanzibar` (`src/zanzibar/`, `pyproject.toml`); everything
else in the repo is tests, proofs, benchmarks and docs. `pip install -e .` for scripts;
the test suite needs no install (`pytest.ini` puts `src` on the path).

```
src/zanzibar/
  schema/              shared schema layer (DSL + OpenFGA JSON parsers, compile,
                       validation)
  graphindex/          the graph index (closure core, wildcard façade,
                       boolean delta processor, invariants, outbox)
  setengine/           the set engine (bitmap evaluation, MemberSet, interner)
  bitmapengine/        the bitmap engine: roaring bitmaps kept in the database (used through
                       store/bitmap.py::BitmapStore)
  store/               the composed system: source-of-truth tuples + permanent
                       log feeding the index (sync or async), freshness tokens,
                       offline index builds - the Zanzibar/Leopard split
formal/                Lean 4 machine-checked proofs that the two backend
                       algorithms (as modeled) compute the same
                       stratified-Datalog¬ semantics; the Python is pinned to
                       the models by a conformance harness, not itself verified.
                       Scope is asymmetric: the SET ENGINE is proved at full
                       scope, the GRAPH INDEX only at a documented fragment of
                       what the Python accepts - so "the backends are equivalent"
                       holds unconditionally on the set-engine side and only
                       inside that fragment on the graph side. Since 2026-08-05
                       that fragment covers Direct-arm boolean stores
                       ("[user] but not blocked") for every graph theorem
                       EXCEPT T2a graph_reached_inv, still vacuous there
                       (formal/FINAL_REVIEW.md 3.0).
                       Never rounds up to "the code is formally verified"
                       (start at formal/HANDOFF.md)
tests/                 incl. the independent oracle + the validation matrix
docs/                  architecture notes, design specs, deviations log
benchmarks/            set-engine + scale benchmarks
```

## Why does it work

### Starting with a trivial lookup table

Let's say I just want a basic reachability lookup table.
The rows and columns are every possible node, and the cells are `1` if there exists a path and `0` otherwise.
A DAG may be represented as such:

```mermaid
flowchart TB
    A --> B
    B --> C
    B --> D
    C --> E
    D --> E
    A --> E
```

|   | A | B | C | D | E |
|---|---|---|---|---|---|
| A |   | 1 | 1 | 1 | 1 |
| B |   |   | 1 | 1 | 1 |
| C |   |   |   |   | 1 |
| D |   |   |   |   | 1 |
| E |   |   |   |   |   |

Lookups are pretty trivial to accomplish with this sort of index.
Also, adding a new node `F` and an arrow `F -> D` would simply require adding a new row and column:

```mermaid
flowchart TB
    A --> B
    B --> C
    B --> D
    C --> E
    D --> E
    A --> E
    F --> D
```

|   | A | B | C | D | E | F |
|---|---|---|---|---|---|---|
| A |   | 1 | 1 | 1 | 1 |   |
| B |   |   | 1 | 1 | 1 |   |
| C |   |   |   |   | 1 |   |
| D |   |   |   |   | 1 |   |
| E |   |   |   |   |   |   |
| F |   |   |   | 1 | 1 |   |

And this operation simply copies the reachability of `D` onto `F`, also adding one entry from `F` to `D`.
But this index does not allow the deletion of edges[^footnote-edge-deletion-1],
since it can't possibly know which paths would be affected by an edge deletion.

[^footnote-edge-deletion-1]: It might be possible to delete both nodes in the edge,
then re-add all other unaffected edges?

## Overcomplicating things

Skippable section

The obvious trick to try would be to track which paths contain which edges.
This is clearly not a scalable approach, but it illustrates why the final approach works

todo: continue story another day

### A trick from working with MAFSAs

When you have a list of strings you could build a trie, but a MAFSA is even smaller (by definition, minimal).
But how to you keep track of string indices in a MAFSA?
The trick to this is simply counting how many total word ends there are after each node.

todo: either write something or reference

## Reference counting

When we add an edge (e.g. `B -> F`), all nodes reachable from `F` are added `B` and to all nodes that can reach `B`

```mermaid
flowchart TB
    A --> B
    B --> C
    B --> D
    C --> E
    D --> E
    A --> E
    F --> D
    B --> F
```

|   | A | B | C | D | E | F |
|---|---|---|---|---|---|---|
| A |   | 1 | 1 | 2 | 4 | 1 |
| B |   |   | 1 | 2 | 3 | 1 |
| C |   |   |   |   | 1 |   |
| D |   |   |   |   | 1 |   |
| E |   |   |   |   |   |   |
| F |   |   |   | 1 | 1 |   |

### Maintaining the invariant

* remember to multiply by the incoming path count
* the graph must remain acyclic
* we need to store edges too, since we can't trivially tell from the lookup table whether a given edge exists
    * it's possible but computationally kinda slow
* node deletion requires zero incoming and outgoing paths
    * delete all edges that touch the node first
    * remember to optimize node deletion in the index
* technically it should support multiple edges between the same two nodes

## Optimizations

* Building in reverse topo order / reverse DFS (on node exit not entry) with deduplication
    * if the graph edges have a different distribution then maybe there's no difference,
      or maybe topo sort would be faster?
    * or maybe it's better to fill in every other layer of the topo sort graph first, to minimize extra calls?
* node deletion works like deleting an edge from itself
* use a sparse matrix for the edges - if it's indexed twice, then lookups and reverse lookups are both constant time
    * something like a compressed adjacency matrix?
    * the index only includes nodes if there are edges
    * garbage collect whenever any node/edge is removed
* it's possible to figure out the edges from the original index (albeit in O(n**2) time with some kind of rref-like
  algo)
  so maybe if this index is written to disk we can avoid writing the edges?
    * basically sort the nodes by the number of outgoing edges, then starting from the most edges, start subtracting
      until it's zeroed

## Transactions

* use a database
* remove one edge at a time
* add one edge at a time
* make sure not to add any edges that were removed in the same transaction, or dedupe beforehand
* rollback if a cycle is detected
* both the edge store and the index should be in the same database
* nested transactions to support adding multiple edges together?
* optimization: single transaction, but will need multiple reads and a local cache before writing

### If you actually deploy this: the database contract

Everything above is dialect-agnostic SQLModel/SQLAlchemy, but three things are not
negotiable, and each of them is a lesson rather than a preference:

* **SQLite (dev/test) and PostgreSQL (server) are the supported backends. MySQL is
  not** — it was never run, and its prose in the comments was actively harmful: an
  InnoDB claim about a database nobody used was half the justification for accepting
  an isolation level that reproduced a live authorization fail-open.
* **Open the engine at `READ COMMITTED` and nothing else.** `TupleSource` and
  `Store` raise `UnsafeIsolationLevel` at construction otherwise —
  SERIALIZABLE included. Log tailing rests on per-statement freshness; every other
  level pins a snapshot somewhere, and a pinned snapshot lets a committed revocation
  stay invisible while the freshness token certifies the stale ALLOW.
* **One `Session` per thread.** Never share one.

The `FOR UPDATE` locks and the watermark-gap detection are exercised against a real
server by `tests/test_postgres_ha.py` — `bash scripts/pg_local.sh start` stands one up
without installing anything. Run it for any change touching locking, watermarks,
isolation, or multi-instance state.

## Zanzibar

See the paper at https://zanzibar.tech

### reducing the search space when manually traversing edges

* build a state machine
* filter by node type and edge type
* in the schema graph there should only be a few possible transitions

### userset rewrites

* build rules based on schema
* basically something like
    * if tuple matches some rule (subject type, subject name, relation, object type, object name, object)
    * then clone, overwrite some params, and add another tuple
    * alternatively do it at the node level, although that requires splitting up relation into subject and object rels
* rule matching shouldn't be linear though, maybe put it in a trie structure or hash table?
    * hash table would require hashing the same tuple up to 16 times though, so maybe not the best idea?
    * then again it's still faster than backtracking through a trie
* this will also be used to handle the `*` type, rewriting all `object name` to `object *`
    * we should only set up this rule if `*` is in schema, and only for specific relations

### graph rewrite from edge-labeled to non-labeled

* tldr if user:a can access doc:b then draw from `user:a:null` -> `doc:b:access`
* this deserves more words but maybe someday

### boolean operators

Boolean relations (`and`, `but not`) are supported by **both backends**. The set engine
(`src/zanzibar/setengine/`) evaluates them on the fly with bitmap algebra; the graph index compiles
them into **derived predicates** maintained by a delta processor — stratified
incremental view maintenance over the closure's own delta stream (see
[Booleans in the graph index](#booleans-in-the-graph-index-derived-predicates) below and
the design doc [`docs/specs/graph-boolean-ivm-spec.md`](./docs/specs/graph-boolean-ivm-spec.md)). The shared
expression AST from the parser (`Direct`/`Computed`/`TTU`/`Union`/`Intersection`/
`Exclusion`) is the artifact both backends consume; `parse_openfga_schema(...,
enable_boolean=False)` keeps the historical refusal (`UnsupportedByGraphIndex`)
reachable for callers that want the guard.

### zookies (zookie-lite freshness tokens)

Implemented as **per-store `TupleLog` log ids** — no snowflake/ULID/lamport clock
needed. A write returns its log id; a read passes it back as `at_least=` to demand
"at least this fresh":

* Honored on both `Store.check(..., at_least=token)` and
  `TupleSource.check(..., at_least=token)`. The index serves the read iff its cursor
  ≥ token; otherwise it falls back to the set engine, which catches up on demand by
  tailing the committed log delta (O(delta)), or raises `StaleRead` if the session
  snapshot itself predates the write.
* `Store.check_many(requests, at_least=token)` answers a batch under that one token (same
  fallback and `ForeignToken` refusal as `check`, once per batch; all-or-nothing).
* **Multi-instance (HA):** several instances share a store, each set engine
  in-memory and synced from the log; every instance's state is the fold of an exact
  log *prefix* (instances differ only in recency), so tokens give read-your-writes
  while un-tokened replica reads stay bounded-stale by tail cadence.

Tokens are **store-local** (a per-DB autoincrement, not a global clock). A full
Zanzibar zookie would add snapshot ("read at exactly T") reads, an opaque encoding,
and cross-store ordering — deliberately out of scope here.

### `*` wildcard entities (materialized)

Materialization is inevitable in a graph index because the only way to support o(1) reads
of a permissions graph that might be infinitely nested is to un-nest and have it right there to read when needed.
This does mean that userset rewrites take a lot of db rows, but that's the cost of an index - space for speed.
Also wildcards are actually fully supported, both for subjects and objects, whereas OpenFGA only supports them
as a subject (`user:*`), never as an object or inside a userset.
"Registry object" below is this repo's name, not OpenFGA's: OpenFGA's multi-tenant guide has every resource
declare a `parent` relation pointing at an organization object, and that is the idiom meant.

Wildcards are supported as a first-class, **materialized** feature in `zanzibar.graphindex`
(`src/zanzibar/graphindex/wildcard.py`, the `WildcardIndex` façade). We support the OpenFGA subject
wildcard `user:*` syntax, and — as deliberate extensions beyond OpenFGA — wildcard **usersets**
like `group:*#member`, star **tuplesets** (a stored `doc:d1#parent@folder:*` walked by
`viewer from parent`), and wildcard **objects** like `folder:*`. `check()` stays constant time (≤4 point lookups
on a unique index) regardless of data size, nesting depth, or fan-out: all wildcard hops
that can occur in the *interior* of a path are materialized as real edges at write time;
only the two hops touching the literal query endpoints stay virtual.

**Split wildcard nodes.** Each wildcard-capable shape `S = (type, predicate)` gets up to
two nodes (`Node.wildcard ∈ {'', 'any', 'all'}`):

* `w_any(S)` — "some instance of S." Concrete instances bridge **into** it
  (`concrete → w_any`); grants depart **out of** it. A tuple whose *subject* is a wildcard
  produces a grant from `w_any`.
* `w_all(S)` — "all instances of S." Grants arrive **into** it; instance bridges depart
  **out of** it (`w_all → concrete`). A tuple whose *object* is a wildcard produces a grant
  into `w_all`.

There is deliberately no `w_any → w_all` bridge — that is what prevents the instance leak
`alice → user:* → bob` (being an instance must not grant what is distributed to instances).

**Position rule (uniform).** Wildcard in subject position → `w_any(subject_type,
subject_predicate)`; wildcard in object position → `w_all(object_type, relation)`. Applies
to raw and rewrite-derived tuples alike.

**Check = up to 4 probes** (ORed, short-circuiting; a missing node just makes a probe
false, which is what makes *ghost entities* work):

| # | probe | gated on |
|---|---|---|
| 1 | `(subject) → (object)` | always |
| 2 | `w_any(s_type, subject_pred) → (object)` | `(s_type, subject_pred)` is a subject-wildcard shape and `s_name != '*'` |
| 3 | `(subject) → w_all(o_type, relation)` | `(o_type, relation)` is an object-wildcard shape and `o_name != '*'` |
| 4 | `w_any(...) → w_all(...)` | both gates above |

A literal `'*'` query endpoint maps to its own variant node in probe 1 and skips its own
wildcard probe. Reads never create nodes and never recurse.

**Declaring wildcards.** Subject wildcards come from the schema: `[T:*]` marks the bare
shape `(T, '...')`, `[T:*#P]` marks the userset shape `(T, P)`. Object wildcards have no
OpenFGA syntax, so pass them to `parse_openfga_schema(schema,
object_wildcard_shapes={(object_type, relation), ...})`. Filters stay strict on the subject
(`[user]` still rejects a `user:*` subject) but permissive on the object so object-wildcard
tuples flow through ingestion; the façade validates object-wildcard shapes.

**Use `*`, not a registry object.** Stock OpenFGA has no wildcard usersets, star
tuplesets or object wildcards, so OpenFGA models fake "every group" / "every folder" with a
registry (or "organization") object that each instance is linked to by one bookkeeping
tuple. **That idiom is not supported here as a substitute for `*`.** Nothing refuses it —
it is ordinary tuples, so it parses and evaluates — but this repo does not offer it as
the way to say "every X" and makes no promise that it matches a `*`: every new instance
needs a registration write, and a missed one is silently wrong (fail-closed on a grant,
but fail-**open** under `but not`). Write the `*` form. The three extensions are outside
the proven fragment, so a schema using one emits `UnprovenExtensionWarning`; why they are
kept anyway is in
[`docs/architecture/decision-log.md`](./docs/architecture/decision-log.md) § "Wildcards
beyond OpenFGA".

**Strict ∀⇒∃ (the current mode).** "Granted on **all** S" implies "reaches **some** S" only if
at least one concrete instance of S exists — realized structurally by
`alice → w_all(S) → concrete → w_any(S)`, which requires a real concrete in the middle.
With zero instances the implication does not hold. Example, with `(folder, viewer)` an
object-wildcard shape, `doc` declaring `define parent: [folder, folder:*]` and
`define viewer: viewer from parent`, and two tuples — alice is a viewer of `folder:*`
(every folder), and `doc:1`'s parent is `folder:*` (so viewers of any folder view
`doc:1`): with **no folder stored**, `check(alice, viewer, doc:1)` is `False` on both
backends and the oracle; it turns `True` as soon as any folder, say `folder:f1`, exists.
A lenient/vacuous mode (a single `w_all(S) → w_any(S)` edge per shape) is not implemented
and may come later; it would have to land in the set engine, the oracle and the Lean model
together so the backends never disagree (`docs/spec-deviations.md` § 2026-10-13d).

**Cost model** (don't "fix" these — they are the accepted trade for O(1) reads):

* Plain `[user:*]`: zero bridges, zero backfill, +≤3 probes on gated checks; one edge per
  wildcard tuple. Bare shapes `(T, '...')` never need in-bridges.
* Declaring a bridged shape (`[group:*#member]`, or any object-wildcard shape) costs one
  bridge edge per concrete of that shape **plus** the closure rows connecting each bridge's
  ancestors/descendants to the `w` node — roughly one closure row per (member × group) even
  before any wildcard grant exists. **Declaration itself has a cost; only declare shapes you
  use.**
* A wildcard grant on a bridged shape fans out through the closure to every instance's
  subtree — the same row count as granting each instance explicitly. The wildcard automates
  the fan-out; nothing eliminates it while reads are O(1).

**Symbolic deltas.** Outbox rows that mention a wildcard node are *symbolic* ("everyone
of shape S gained/lost X"). They are never fanned out over the shape's population; the
delta processor consumes them as full-object invalidations (the boolean spec's §5.4
rule), and external consumers receive them untouched.

**Self-referential wildcard tuples are rejected by cycle detection, and that is correct:**
`group:*#member member group:g` would make g's members include members-of-any-group
(including g's) — a genuine cycle. The façade re-raises the core's cycle error with an
explanatory message.

### rewrite from entities to nodes

* rules for what tuples can be added
* rules for rewriting tuples to add more relations
* rules about rules - no recursion, since that doesn't work (we don't have anything to recurse)
    * e.g. `group->subgroup: [group] or subgroup from subgroup`

### index guarantee

* ~~if we want to ensure writes to the index always succeed, then we need a store of ignored tuples that cause cycles~~
* ~~then we can add and remove them as no-ops~~
* ~~also the remove should always happen before the adds~~

*the above doesn't work since removing a tuple that breaks the cycle doesn't add the previously ignored tuple* 

### notes

goals:

* causality
* correctness / consistency
* generality / expressiveness
* performance
* real availability <-- why real? gemini ocr might have misread the handwriting on my notes, i probably wrote "reasonable"
* multi-tenancy <-- can handled by a single meta permissions store guarding the other stores
* cross-namespace relations?
    * (2026-09-10) whatever this turns into is a schema-*shape* change, and schemas here are
      static and write-once — a new schema means a new store and index built from the tuples,
      not a migration ([`decision-log.md`](docs/architecture/decision-log.md)) — so any design
      has to survive that before anything else. It also lands in the parser
      (`src/zanzibar/schema/compiler.py::parse_openfga_schema`), `compile_ruleset`, both backends, and
      `tests/oracle.py` — and the oracle has to be changed *separately*, by hand: it parses
      the DSL itself on purpose, so sharing one parser fix across both would let a single
      parser bug corrupt both sides of the validation matrix.
* shared tuples / state?
* acyclic checks
* conditional transitions?
* default condition exists?

```mermaid
flowchart LR
    ns["`namespace
         - schema
         - types`"]
    g["`graph
        - models`"]
    ns -->|model rewrite 
          - ns
- relations
- dag|g
g -->|self - update tuples?|g
i["`indexes
        - from_node
        - to_node
        - entites, entity relatinos
        - only really need to index entity -> er, the rest can be slower?
        - mafsa something`"]
g -->|zookie?, reachability|i
ai[acl index + lookup-reverse index]
i --> ai
```

* `*` as special entity?
* check twice, lookup twice, reverse lookup
* entity-tuple counters
    * when first added (implicitly), count number of tuple references
        * separate subject/object counts? or together?
    * when last removed (both counts hit zero), delete entity
    * use this to create/delete entity -> entity:* tuples
    * also maybe an implicit tuple flag, since explicitly created entities shouldn't be deleted

tuple workflow

1. add/remove tuple
2. filter tuple by schema
3. add/remove entity
    * add/remove entity -> entity:*
4. rewrite + expand tuple recursively by schema
5. convert to from/to nodes
6. cycle detection and addition to index

schema rewrite to rules/filters

| schema syntax                    | action type                             | action description                                                                                       |
|----------------------------------|-----------------------------------------|----------------------------------------------------------------------------------------------------------|
| `[user]`                         | filter                                  | allow edge of type `user -> object`, see [zanzibar.schema](./src/zanzibar/schema/)                     |
| `[user:*]`                       | filter + add tuple upon entity creation | or, add the (inefficient) rules `user:?->...` -> `user:?->user:*` and  `...->user:?` -> `user:?->user:*` |
| `[group#member]`                 | filter                                  | allow edge of type `group#member -> object`, see [zanzibar.schema](./src/zanzibar/schema/)             |
| `[group:*#member]`               | filter + ...                            | combination of the actions above                                                                         |
| `... or admin`                   | rule                                    | see [zanzibar.schema](./src/zanzibar/schema/)                                                          |
| `... or member from owner-group` | rule                                    | see [zanzibar.schema](./src/zanzibar/schema/)                                                          |
| `(... and ...)`                  | parsed to `Intersection`                | graph: compiled to a derived predicate (leaf routing + delta processor); set engine: bitmap `&`          |
| `(... but not ...)`              | parsed to `Exclusion`                   | graph: compiled to a derived predicate (edge + residue state); set engine: bitmap `-`                    |

* ~~note: the current rewrite logic is too simple to express the second of those rules right now~~
  (TTU rewrites landed in `_emit_expr` — `X from Y` compiles to a rule carrying the target relation in the subject predicate)
* schema type checking, so that all relations always resolve to a single type?
    * or resolve by relations and do duck-typing checks instead? this is more correct maybe but also more effort
* need some way to track explicitly added tuples vs auto-included tuples?
    * auto-included tuples need not match the filters, but can match rules
    * also maybe some way to ensure the rules don't end up being recursive
    * might be possible to pre-compile match and rewrite rules into a flat list with multiple rewrites for efficiency
    * and compile the match rules into something like a trie for efficiency

## The two backends: a memoization spectrum

Since 0.1.4 there is a third, the bitmap engine: see the last bullet. The repo started with
**two evaluation backends with identical semantics and opposite cost models** — they are the two endpoints of a single memoization spectrum:

* the **graph index** (`zanzibar.graphindex`, `WildcardIndex`) memoizes *everything at write time*.
  It materialises the full transitive closure (plus wildcard bridges) as ref-counted
  edges, so `check` is O(1) — at most a few point lookups on the unique edge index,
  independent of data size or nesting depth. Writes pay for that: each write updates the
  closure, and boolean relations are maintained as **derived predicates** by an
  in-transaction delta processor (`src/zanzibar/graphindex/processor.py`) — more write amplification,
  same O(1) reads.
* the **set engine** (`src/zanzibar/setengine/`) memoizes *nothing across queries*. It stores only the
  raw tuples (`RelationTuple`) and computes memberships on the fly with bitmap algebra. Writes
  are O(1) in-memory updates; reads are O(schema depth × topology) with the bulk set work
  vectorized. In exchange it supports boolean operators (`and`, `but not`) the closure
  index cannot. Interning is **reference-counted**: the `(type, name, predicate)` key is
  the immutable surrogate identity, the int32 id is a reusable handle, and when the last
  tuple mentioning an entity is removed its id (and mapping) is freed and recycled — so
  in-memory size tracks the *live* entity count, not the lifetime count, and high churn of
  temporary entities cannot leak (nor exhaust the uint32 id domain).
* the **bitmap engine** (`src/zanzibar/bitmapengine/`, used through
  `zanzibar.store.bitmap.BitmapStore`) also computes answers when asked, but keeps its state in
  the **database**, as roaring bitmaps. A write changes a few rows, however many people it
  reaches, and a process holds no tuples in memory. A check costs more than on the graph index.
  Use it when groups or folders are so large that the graph index's writes are too slow. It is
  tested against the other two and the oracle, and is not covered by the Lean proofs. How to
  choose and use it: `userdocs/how-to/bitmap-store.md`.

**Identifier validation.** Surrogate identities (entity types, entity names, relations)
are constrained on every write — in *both* backends — to a strict, delimiter-free charset
`[A-Za-z0-9_./@+=-]` (1–256 chars; a name may also be the wildcard `*`, a subject
predicate the bare `...` or `Ellipsis`). Every field of a write must be a `str`: `None`,
numbers and `bytes` are refused with `AdmissionRejected` in every field, the subject
predicate included. Reads do not validate identifier values (a name no tuple uses matches
nothing, and a `None` subject predicate means `...`), but a read on a `Store` or
`SetEngine` that names an undeclared type or relation raises `UndeclaredTypeOrRelation`.
A store id must be a `str` with a non-whitespace character, refused with
`AdmissionRejected` at construction otherwise; it is the caller's key, so the charset
above does not apply to it (`tenant:acme` is fine).
This keeps DSL/parsing delimiters, whitespace, quotes, control
bytes, and injection payloads out of identity strings entirely (SQL is parameterized
regardless, so this is defense-in-depth). Internal ids stay strictly numeric, decoupled
from these strings.

Same questions, same answers, opposite place to spend the work. The **validation matrix**
(`tests/test_matrix.py`) is what pins "same semantics": a lockstep comparison
(handwritten expectations · reference oracle · set engine · graph `WildcardIndex` ·
the composed `Store`) over
**both** the union+wildcard fixtures **and** the boolean fixtures (the graph joined the
boolean grids with the derived-predicate work — the boolean-IVM spec's acceptance
event), with `check` compared across all backends over the full query grid after every
operation — under **both** set representations. The read surfaces (`lookup` /
`lookup_reverse` / `expand`) are additionally pinned on both backends by a brute-force
oracle-lookup gate (`tests/test_lookup_oracle.py`), which composes the oracle's `check`
over the candidate universe into reference lookups.

### Cost model

| | graph index | set engine |
|---|---|---|
| write | O(closure delta) — materialises transitive edges + bridges; derived relations add the reconcile cascade (see below) | O(1) — append a raw tuple, update three in-memory maps |
| `check` | O(1): one edge-probe SQL statement (≤4 keys); derived relations: edge probe + residue (≤2 point reads) | O(schema depth × topology), memoized per query |
| booleans (`and` / `but not`) | ✓ derived predicates (stratified IVM) | ✓ |
| deltas (`PermissionDelta`) | ✓ (transactional outbox, `src/zanzibar/graphindex/outbox.py`, off unless `set_change_log` turns it on) — including derived relations | ✗ (returns `[]`) |
| storage | derived closure edges (+ derived edges & one residue row per (object, boolean relation)) | raw tuples only (ground truth) |

### Set representation (`SetOps`)

All set state and algebra go through a thin pluggable seam (`src/zanzibar/setengine/setops.py`), a
factory pair selected at construction: `RoaringSets` (`pyroaring`, default) or `PySets`
(builtin `set`/`frozenset`). Builtin sets tend to win on small, membership-heavy work
(`check`); roaring wins on large populations and bulk union/intersection/difference (the
`expand` path). The benchmark (`benchmarks/set_engine_bench.py`) makes the trade concrete;
the whole test matrix runs under both and asserts they are indistinguishable.

### Star × boolean semantics

A `'*'`-named query subject is evaluated **intensionally, per branch** — "does a grant
flow through the wildcard", not "does every concrete instance happen to qualify":

| query subject | `A and B` | `A but not B` |
|---|---|---|
| `'*'` (star) | star-covered in **both** | star-covered in A and **not** star-covered in B |
| concrete `u` | `u ∈ A` and `u ∈ B` | `u ∈ A` and `u ∉ B` (genuine pointwise) |
| ghost `g` | (same as concrete) | (same as concrete) |

So a concrete-only exclusion (`A but not bob`) does **not** defeat a `'*'` query of `A`:
the star is still covered in `A`, and bob's individual removal is not a star in `B`. The
set engine's `MemberSet` (`pos` / `stars` / `neg`) reproduces this table by construction;
a shared property suite asserts the oracle and the `MemberSet` algebra agree on it.

### Booleans in the graph index: derived predicates

Design doc: [`docs/specs/graph-boolean-ivm-spec.md`](./docs/specs/graph-boolean-ivm-spec.md); implementation
deviations: [`docs/spec-deviations.md`](./docs/spec-deviations.md).

A relation is **tainted** iff its AST transitively reaches an `Intersection`/`Exclusion`
(taint propagates through `Computed`, `TTU`, and userset restrictions — a plain union
over a boolean relation is itself derived, or it would silently drop star-covered
members). Untainted relations compile **byte-identically** to before (snapshot-gated).
Tainted relations compile ahead-of-time into:

* **leaf predicate families** `<relation>.<index>` — raw writes against the public name
  are routed onto them by `RewriteFilter`s (every matching filter fires: fan-in), and
  `Computed`/`TTU` references inside boolean-free subtrees become ordinary rules
  targeting the leaves;
* an **executable plan** per relation (closure-composed callables, short-circuiting; the
  star fold is lifted rule-for-rule from the set engine's `MemberSet` algebra);
* **strata** — a topo order over derived dependencies (a positive recursive group of
  derived relations is one unit solved as a least fixpoint; recursion through a `but not`
  subtrahend is a compile error).

The **delta processor** (`src/zanzibar/graphindex/processor.py`) takes what the transaction's writes
changed in the closure, which is kept in memory, and maintains, per derived relation: materialised **derived
edges** for concretely-supported members (only the processor writes them) and a per-object
**residue** row (`Residue`: `stars` = intensionally covered subject shapes, `neg` =
star-covered-but-excluded concrete ids). Star-covered members hold **no** edges — they
are answered by the residue, which is what keeps `[user:*] but not banned` costing one
row instead of a universe. `check` on a derived relation is an edge probe + a residue
read; symbolic (`'*'`) queries read the residue intensionally; ghosts ride the stars.

**Honesty notes** (accepted prices, not bugs):

* **Write amplification is multiplicative in strata depth.** A leaf flip re-reconciles
  every dependent derived relation up the strata, inside the writing transaction
  (synchronous v1). Hearing changes in chunks bounds memory, not amplification — a root-folder grant
  still writes O(fan-out) closure rows; that price was accepted when the closure was.
* **Symbolic writes cost a full-object reconcile**: adding/removing a `T:*` grant that
  feeds a derived relation re-derives every concrete member *with state on that object*
  (data-bounded, never universe-bounded) — the §5.4 rule that prevents silent corruption
  of concrete edge-holders when only symbolic state changed.
* **TTU parents are stored tuples**, never computed membership (the oracle's — and
  Zanzibar's — semantics). A TTU over a derived relation with no direct restrictions is
  constantly empty, exactly as the oracle answers.
* **Paranoia mode** runs the invariant checker (I1–I7, I10, I13) pre- and post-commit
  plus delta-scoped verification per transaction. It is **ON by default in the TEST
  helper** (`tests/wildcard_helpers.make_wildcard_index`; pass `paranoia=False` for
  benchmarks or when a test corrupts state deliberately) and **OFF by default in
  `Store`**, which is the deployment-facing class.

  **If you are deploying this, turn it on: `ZANZIBAR_PARANOIA=residue`.** At each commit that
  tier checks what the transaction wrote and deleted of the extra state behind `and` /
  `but not`, to refuse a write that would leave such a record naming a deleted index row
  (`ZT-P0-1`: a residue entry vouching for a recycled node rowid, an authorization
  escalation this project has shipped). It does not find damage already stored in
  rows a write does not touch, damage made past the library, or every faulty write. `full`
  reads everything, but it checks that the index is consistent, not that its answers are
  right. The cost of `residue` goes with the size of the exclusion sets the write touches, not
  with the size of the store. The default is OFF so that no write cost is imposed without
  consent, not because the checking is optional for security-sensitive use.

Scope hooks (loud compile errors, `UnsupportedByGraphIndex`): object wildcards on
derived relations, and wildcard userset restrictions over derived relations (both need
symbolic composition through residues — a symmetric subject-keyed residue is the
documented hook).

### Non-goals (documented hooks only)

Cross-query caching / version-counter invalidation; persistence for the set engine (its state
is in memory, rebuilt from `RelationTuple` on open; the bitmap engine is the one that stores its
bitmaps); deltas from the set engine; wiring the graph backend through `RelationTuple`
(harness-level fan-out only — `WildcardIndex` is finished code); an asynchronous delta processor, i.e. a boolean cascade
run outside the write transaction (the replay property keeps the seam viable;
SAVEPOINT-per-delta noted in the spec; index catch-up itself IS async-capable, via
`Store(sync=False)` + a caller-scheduled `catch_up()`); exposing derived-relation deltas
to external consumers; automatic outbox pruning (a MANUAL `zanzibar.graphindex.outbox.prune_outbox`
now exists — retention is the operator's call, and it deliberately keeps the head row so
SQLite cannot recycle ids out from under a held cursor); residue GC beyond empty-row deletion;
lenient ∀⇒∃; 64-bit id space; any query-time node interning.

# TODO

> Live/open tracking now lives on the board (`context-engine task list`;
> [`HANDOFF.md`](HANDOFF.md) is the one-hop note) — ranked tasks, not a narrative status
> file; the list below is the
> record of what shipped (struck = done) plus a few deliberately-deferred items.

* ~~re-introduce invariant checks for the index v3, and think of more checks~~
  v4 has I1–I13 + paranoia mode now (`src/zanzibar/graphindex/invariants.py`); v1-v3 were deleted when the code was re-laid-out without version suffixes (git history keeps them)
* ~~re-introduce randomized testing for v3~~ superseded by the validation matrix,
  the ParityEngine walks, and the hypothesis campaign (`tests/test_hypothesis.py`)
* ~~support tracking user-triples and rule-triples in the index~~ resolved by
  decision (2026-07-17): raw tuples live exactly once in `RelationTuple`/`TupleLog`;
  the index's direct edges are its own materialization, not a second tuple store,
  and `TupleSource.remove` already guards the remove hazard at the source layer
  (full rationale in `docs/history/handoff-status-2026-07.md` "Deferred / backlog"
  (archived from `HANDOFF.md` 2026-07-29), item "Track user-triples vs rule-triples
  in the index"; the boolean storage-leaf vs routed-leaf split
  is for TTU semantics, not provenance)
* ~~parse the fga schema (json) into filters and rewrite rules~~
  `parse_openfga_json` (OpenFGA 1.1 authorization-model JSON → the same AST)
* ~~store the filters and rewrite rules in the database~~ resolved by decision:
  the schema *source* is stored (`SchemaRecord`, write-once); compiled rules are a
  deterministic cache, recompiled on open (persisting them would be a drift surface)
* ~~support namespacing within the database~~ every table is `store_id`-scoped from
  the start (`Store`); see `TestMultiStoreIsolation`
* ~~output the new edges and newly removed edges for external indexing~~
  `DeltaOutbox` + `src/zanzibar/graphindex/outbox.py`'s `drain_deltas` (transactional, replayable)
* ~~async outbox worker~~ `Store(sync=False)` + `catch_up()` — the worker
  body exists and is tested (lag, crash-retry exactly-once, convergence); a daemon
  would just call it on a timer
* symmetric subject-keyed residues, to lift the two remaining scope rejections
  (object wildcards on derived relations; wildcard usersets over derived relations)
  — low priority: no concrete need has appeared and the refusal is loud at compile time.
  (OpenFGA has neither construct: a tuple's object may not be `<type>:*`, and
  `<type>:*#<relation>` is not a valid subject. Both are this repo's own extensions, so
  "OpenFGA lacks it" is not a reason to leave them unfinished; see `formal/FINAL_REVIEW.md`.)
* a real service wrapper (deliberately skipped: the store is a plain callable API)
* log compaction, if the tuple log ever outgrows "humans wrote this"
