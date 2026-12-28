# TK-43 candidate text for the two README.md TODOs

**ACTIVE-PLAN** (TK-43, open). A DRAFT for the owner to approve; nothing here is in `README.md`.

Drafted 2026-11-25 (session 2026-11-25a) on the owner's "yes to all" (ASK-13), copied here 2026-12-28 from
`.scratch/s25a/tk43-drafts.md`. The text below the line is verbatim. Both markers are in the owner's voice
(TK-43 trap: do not resolve by deleting them). Pick a variant, edit freely, or reject; an agent applies only
what the owner approves.

---

Where they sit (READ 2026-11-25, line numbers rot): README.md:145 `todo: continue story another day`
(end of § "Overcomplicating things"), README.md:153 `todo: either write something or reference`
(end of § "A trick from working with MAFSAs"). The next section is § "Reference counting", so both
drafts aim to hand the reader from "track every path" to "count the paths".

The drafts try to match the README's tone there (informal, first person, short sentences). They are
REASONED from the README's own tables and the shipped design (ReachabilityIndex keeps ref-counted
closure edges; README § "Maintaining the invariant" already says "multiply by the incoming path
count" and "the graph must remain acyclic"). Nothing here is a new claim about the code.

---

## 1. Replaces `todo: continue story another day` (§ Overcomplicating things)

### Variant 1a (short)

> So for every reachable pair you'd keep the set of paths between them, and an edge deletion would
> drop every path through that edge; a pair stays reachable while its set is non-empty. It works,
> but the number of paths can grow exponentially with the depth of the graph, and most of the
> bookkeeping is just remembering *which* paths exist when all a deletion really needs to know is
> whether *any* are left.

### Variant 1b (longer, walks the example)

> Take the graph above. `A` reaches `E` three ways: `A -> E`, `A -> B -> C -> E` and
> `A -> B -> D -> E`. If we stored all three, deleting `B -> C` would remove exactly one of them and
> leave `A -> E` standing, which is the right answer, and the table alone could never have told us
> that.
>
> The trouble is that the paths multiply. Every diamond in the graph doubles the paths through it,
> so a modestly deep graph has more paths than anyone wants to store, and every new edge has to
> splice itself into all of them. But look at what a deletion actually asks: not *which* paths go
> from `A` to `E`, only *whether any are left*. That question only needs a number.

---

## 2. Replaces `todo: either write something or reference` (§ A trick from working with MAFSAs)

### Variant 2a (short, write something)

> If every node stores the number of word ends reachable below it, you can number the words without
> storing them: walk the string, and each time you take a branch, add the counts of the branches you
> skipped. The words were never in the automaton, only the counts.
>
> The same move works here. We don't need the paths between two nodes, only how many there are, and
> counts compose: the paths from `X` to `Y` through a new edge `B -> F` are (paths from `X` to `B`)
> times (paths from `F` to `Y`). Adding an edge adds that product, deleting it subtracts it, and a
> pair stops being reachable exactly when its count reaches zero.

### Variant 2b (reference instead of writing)

> This is the standard way to get a perfect hash out of a minimal acyclic automaton (each state stores
> how many accepting paths leave it, and a word's index is the sum of the counts of the transitions it
> skips): see Lucchesi & Kowaltowski, "Applications of finite automata representing large
> vocabularies" (1993), or Daciuk et al., "Incremental construction of minimal acyclic finite-state
> automata" (2000). The bit that carries over: you can count paths without enumerating them, and the
> counts compose by multiplication.

(2b's citations are from memory, UNVERIFIED: check the titles and years before it goes in.)

### Combined option

1a or 1b, then 2a, reads as one argument: "paths are too many" -> "but you only need how many" ->
"MAFSAs already do that" -> § Reference counting. Variant 2b can follow 2a as a footnote.
