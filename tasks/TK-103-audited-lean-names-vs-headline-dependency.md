---
type: Task
id: TK-103
aliases: [TK103]
title: 'audited Lean names vs headline dependency closure: which audited theorems does no headline rest on?'
brief: P14 probe measures headline closures; intersect with audited_theorems.txt so the load-bearing split is stated
pri: NEXT
state: closed
size: S
deps: []
related: [P14]
parent:
labels: [formal]
source: hand
source_hash:
created: 2026-09-23
taskpy_created: 2026-09-23c
taskpy_moved: 2026-09-23c
taskpy_updated: 2026-09-23c
moved: 2026-12-10a
updated: 2026-12-10a
status: deprecated
closed: 2026-12-10a
---

Goal step 3 (`docs/goal-census-2026-09-22.md`): **say which audited Lean names the headline theorems actually rest on.** `formal/audited_theorems.txt` pins every audited name, but nothing in the repo says which of them are in a headline theorem's dependency closure and which only prove the staged W3a/W3d ladder. A reader can't tell "proved and load-bearing for the shipped claim" apart from "proved, historical".

Measured starting point (`P14`, 2026-09-23c): `formal/probes/p14_collapse_closure_2026-09-23.lean` computes the transitive `ConstantInfo.getUsedConstantsAsSet` closure of the eight headline theorems (`2113`-`2363` project constants each, with positive and negative controls). On the collapse family alone, every narrow and W3a/W3d lemma is OUT, and `ReconcileCorrect.lean::reachedByW3a_reach_collapse_root_d` has zero consumers outside `Audit.lean`. The generalisation: take the union closure and intersect it with `audited_theorems.txt`, then report or pin the split. Map: `docs/p14-reach-collapse-absorbed-2026-09-23.md` sec 6.

## Log

- 2026-12-10a (claude-code/claude-opus-5-5): closed: Split measured: 218 of 745 audited names are load-bearing for the 26 headline roots, 527 are not (union closure 2846). Pinned by formal/audited_closure.txt + closure_split_pin.py, verify.sh step 4a2 (PROVISIONAL placement). Doc docs/tk103-audited-vs-headline-closure-2026-12-10.md. Commit ff18f19; gate green 29c9922.
  residual risk: none
