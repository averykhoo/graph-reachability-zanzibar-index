FROZEN 2026-12-31: verifier's report for TK-384

## Finding 1 (BLOCKER, regression, wrong ALLOW): a userset nobody mentions, and a stored `T:*` parent
`selfsets.py::SelfSets._node` (the `from` arm) adds the star parent `T:*` when `held` is non-empty, but `held` contains
the SUBJECT's own name even if `T:x` occurs in no tuple. The oracle, `check`, the set engine and the base's lookup expand
`T:*` over mentioned instances only. Repro ghost.py: schema `team.ok: member`, `doc.src: [org, team:*]`,
`doc.view: ok from src but not banned`; tuples `team:* src doc:1`, `user:u member team:t`;
`lookup('member','team','ghost')` lists `doc:1#view`; check False, oracle False, set engine no; base da656ab: not listed.
A complete rule for the star arm: `T:*` counts when the target is the subject's own shape (any name, also an unknown one), or
when some held name is an instance (a concrete node of the type exists). My first patch lacked the first half: 2 of 205
biased worlds MISSING. The author's code: 2 of 205 worlds EXTRA ALLOW (seeds 103, 239), base: 0.

## Finding 2 (minor): statements are not constant
One closure read per held parent (`SelfSets._reached`): 1,000 spaces 1,032 statements, 3,000 spaces 3,051 (0.6 s SQLite, 1.4 s PG);
chain of 200 levels 1,421. Constant in the number of leaves only. userdocs/CHANGELOG wording ("follows the answer") holds.

## Speed f=0.05: before 128-144 s, 339,274 statements, peak 229 MB; after 0.10 s, 38 statements, 67 MB; same 67 answers.
## Finding 3 (test gap): dropping `implicit_keys.update(... unmade)` in `_self_lookup` stays green in test_tk384, test_tk356,
test_lookup_oracle, test_tk386 (my campaign: red). A wrong DENY. Repro: camp.py seed 50257.
Nor does a shipped test see Finding 1.
## Finding 4 (benchmark): the new row is asked the same way of all three and compared between engines by digest; unlike
"what can X see" no `check` referees it, and a run of one engine alone has no referee. Graph = set engine at f=0.05 (67).

## Runs (first patch for camp.py unbiased, PG, mutants, and possibly camp2 long; final fix.patch for the biased runs and the re-run alarms)
camp.py: 2,078 + 2,041 worlds SQLite, 205 PG; biased 1,565 worlds: 0 differences with the final patch
(50 alarms were re-run clean: 49 mine, an object-star marker misread in reverse lookups, and 1 from my first patch).
camp2.py (transactions, savepoints, second session, inside a write call): 1,200 + 300 biased SQLite, 120 PG: 0.
Unpatched branch: biased 2 EXTRA ALLOW of 205; unbiased 1,017 worlds 0; base biased 0.
Mutants: see rc-sab.txt. Shipped tests: rc-sq.txt, rc-camp.txt.
## Verdict: NO GO until Finding 1 is fixed (GO AFTER FIXES).
