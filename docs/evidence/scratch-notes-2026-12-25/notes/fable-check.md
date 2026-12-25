# Independent check of docs/graph-index-redesign-2026-12-24.md at 1bc117c
Scripts: /tmp/claude-0/s/625499367457/scratchpad/fchk/{ev,r1,r2,r3,full,db,lost,lost2,selfrel,leafplug}.py. Own evaluator = ev.py (python sets, no engine).
## 1 Leaf sinks: SOUND WITH CONDITIONS
- RUN: closure rows whose subject is a leaf: 0 of 574,055 (open), 0 of 1,222,223 (team); 0 at 1,327 commits of 4 pytest groups (matrix, bulk_build, tk312, wildcard_property/i14/unproven; 114 tests passed). READ: wildcard.py::lookup says "a leaf node is never a closure SUBJECT today"; admission refuses '.' predicates, rules rewrite only the relation, TTU subjects and bridges use public names.
- RUN: into leaves 986,503 team (80.7%) / 246,182 open (42.9%); removable (non-direct) 979,641 / 244,763; direct edges that stay 6,862 / 1,419.
- RUN lost delta (lost2.py): `viewer: [user, group#member] but not banned`, u in g, g granted. Remove the grant: the only row left is `group:g#member -> viewer.0`; nothing names u. Today u is named by his own leaf row. Same when membership+grant go in one catch_up batch, either order: at map time the edge/membership is already gone, so u cannot be found by walking. Re-checking only named subjects leaves u's derived edge = stale ALLOW. Condition: a direct edge change into a leaf => whole-object reconcile (its audit set holds current members).
- READ, "only the processor reads leaf rows" is wrong: public check of a USERSET subject on a derived relation (wildcard.py::_check_derived -> _derived_read_eval -> leaf_check) and public lookup_reverse (_self_reverse_derived -> _derived_reverse_candidates -> _untainted_reverse_userset_keys(leaf)) read them.
- READ/REASONED other readers: leaf_check/leaf_stars become a join over the leaf's direct subjects (1 probe -> 1+k; k 1 to 6 on Jira, unbounded for direct grants because a computed leaf copies the raw grants); _leaf_concretes = union of k reverse lookups; _fan_out via='userset' uses lookup_reachable(us_node), needs the w_any bridge hop added; I1 checker, verify_outbox_deltas, bulk_build/backfill need the exemption.
- REASONED: rows fall, checks do not: a new team issue still has 1,000 licensed people as positive leaf concretes, each re-checked.
## 2 Audiences
RUN r1.py: 78 / 11,238 / 2,927,804; 1,620, 39 bases, 2,572, 2,297; team 269 / 4,484 / 61,945; Confluence 418 / 8,347 / 421,940; can_edit rows too: all identical. selfrel.py: _self_relation_corrected on == off for people, 150 objects x 3 worlds; engine check vs own sets 0 mismatches of 4,500.
RUN: 3,617 of 6,080 Confluence pages (59%) are visible to NOBODY; full size 420,534 of 600,800 (70%); 242,893 of 284,365 keys empty.
RUN full size: Jira open by key 1,877,073 members (481x). Confluence by content 15,301 sets, 318,824 members (87x), by key 594,952 (47x), 27.9M pairs. Team 7,144 sets, 92,136 members, 6,190,506 pairs = 67x, not "about 100 times larger" than 14x. Team exceptions up to 16 per issue (helpdesk), 36,991 in all.
RUN sensitivity f=0.003 (distinct can_view / fall): see r3 output: open 78/260x; 30% issues on 8 shared levels 720/27x; 100% 2,134/1.9x; own level on 3% 151/190x, 30% 940/41x, 100% 2,996/1.0x with 3,000 keys. Scoped, reporter+assignee flag on every scheme: 2,646/1.1x raw, 39 keys + 4,451 exceptions.
Confluence f=0.01 restricted share 5/20/50/80%: 198/324/418/324 sets, fall 240x/65x/51x/3.9x.
Provenance READ: distributions doc backs the TEAM profile only (team sizes, issues per project, helpdesk). Section 5: no public data on levels/restrictions. Guesses: 3% leveled, 150 levels, 70% org browse_grant, 0.7/0.5 reporter flags, uniform reporter, 5 projects at f=0.003, Confluence 50% restricted, overlap 0.6, 1-4 principals.
## 3
RUN rebuild: 574,055 and 1,222,223 rows; one cut 53.55% / 5.99%; edge 35,762,176 B, outbox 46,678,016 B (team 76.5/100.7 MB). Per-issue table reproduced. 22M: four answer relations alone 24,343,712 exact at full size; plus 16.4 other kept rows per issue (32,306 kept ticket rows / 300 = 108, not 91) = about 28M (REASONED sum).
## 4
RUN: page 1397, unrestricted, already had an EMPTY audience: ancestors 872 [u633] ... 294 [u7], 804 [u7] vs 805's list, in a space of 84 viewers.
## 5
READ apply.py::advance_index: `for row in rows: _apply_row`, then one run_cascade. A cascade is several stratum rounds.
## 6
RUN: insert removed from bulk_build: 12 failed 64 passed in the outbox/bulk/rebuild tests, all pins on the rows themselves (test_bulk_build identity x8, tk121 x1, tk339 x3), no wrong answer. READ: in-tree consumers read above a watermark; HA replicas tail TupleLog. An external drain_deltas consumer starting at 0, or living through rebuild_index, would see nothing.
READ tk333-probe: 0.02 to 0.5 s are PREDICTED on SQLite; 55 MB is the open 1M-issue Jira object side, payload only, not the team tenant; Confluence missed its 0.25 s goal.
