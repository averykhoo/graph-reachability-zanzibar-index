# Counting bitmaps for the graph index closure: the count and the verdict (TK-345, stage C1)

FROZEN 2026-12-24 (session 2026-12-23a): TK-345 closed; below, the plan as it stood

**Correction 2026-12-24.** Section 1's "the third test settles it alone" is wrong. Most statements outside the closure update are reads OF the
closure (RUN: 608,220 of 613,518 in the widest team add at 200 issues), so a closure that cost nothing would remove them. New storage under
unchanged code would not. The NO-GO stands: GO needed all three tests, and the first two failed as well. See `docs/graph-columnar-2026-12-24.md`.

> **ACTIVE-PLAN**, opened 2026-12-23. Row: `TK-345`. Freeze when it closes. Corrections are appended dated at the top.
> Design and thresholds: `docs/tk335-roaring-index-plan-2026-12-23.md` section 4.2, not changed after a number was seen.
> Script: `benchmarks/tk345_closure_blobs.py`; its controls: `tests/test_tk345_closure_blobs.py`. Counts and bytes only, no times.

Labels: **RUN** (from the raw counts), **REASONED**. All numbers are RUN: SQLite 3.55, Python 3.13, pyroaring 1.2.0, seed 20261206,
paranoia off. Raw counts of every write, the non-routine ones included: `benchmarks/results/tk345_closure_blobs_2026-12-23.json`.

## 1. Verdict: NO-GO

GO needed all three of these, for every routine write, at the two largest completed worlds. All three failed for every
one of the five writes there (`team-f0.01-m0.3` and `team-f0.02-m0.3`).

| test | needed | measured at those two worlds, worst to best write | best single routine write in any world |
|---|---|---|---|
| gross closure rows / blobs written | at least 10 | 0.34 to 1.70 | 2.83 |
| changed blob bytes / row bytes replaced | at most 1 | 65 to 1.55 | 0.59 |
| statements outside the closure update | at most 0.20 | 0.93 to 0.37 | 0.35 |

- **It is not close.** Counting only the `exist` blobs, the reading kindest to GO, the best routine write of any world reaches 5.89.
  Among the writes that are not judged, sharing a project with a team does best: at most 5.44, or 11.17 on `exist` alone, always in one target of three.
- **The third test settles it alone** (REASONED): with a closure that cost nothing, the best routine write would issue 2.8 times fewer
  statements, and adding or revoking a team member about 1.1 times fewer. The cascade is the cost.
- **A person joining or leaving a team gains nothing from this shape**, as the plan expected: one blob on the person's side, one per
  object on the other (3,137 rows, 1 + 3,137 `exist` blobs), and `direct` blobs on top.
- **STORAGE ONLY fails too.** It needed 10 times less at every world; the closure on disk falls by 2.1 to 9.9 times. Payload alone, without any
  table or index overhead, falls by only 7.0 to 7.6 times in the plan's team worlds, so a leaner blob table cannot rescue it.

Next action: close `TK-345` as NO-GO with this table. Build nothing from section 4.3 of the plan.

## 2. What limits this result

- **One world of the plan is missing:** `team-f0.003-m1.0` was stopped by the 20 minute limit in its second round of writes. It is not
  judged. What it finished points the same way (table below). Memory never stopped a run.
- **The two judged worlds are nearly the same tenant.** The generator has a floor of 30 people (`atlassian_scale_gen.py::TEAM_MIN_USERS`), so f = 0.003, 0.01 and
  0.02 all have 30 people and the same teams; only the helpdesk and public projects grow. The plan's "grow people" is therefore done by
  the open worlds (40, 120, 360 people) and by one extra team world with 60, which the script marks as extra and never judges. Every world fails
  the first and third tests for every routine write, so the choice of worlds does not carry the verdict.
- Every world is far under tenant size (at most 764,629 closure rows). REASONED: size does not help. From 318 to 1,900 issues the
  row-to-blob ratios stay the same or fall, and past 65,536 node ids each node needs more blobs.
- The blob side is worked out from the rows before and after, not run. A real blob write path would also have to read each blob first.

## 3. Choices the plan left open

Fixed before the first large run; agent's calls, PROVISIONAL.

- A kind is judged by its **worst** of three targets; `blobs` is the sum over both directions and all kinds of bitmap.
- `set_level` is not among the team writes of the bench, so the open worlds' operation is used in both. In an open world a
  "public" issue is one in a project whose scheme grants browse to the whole organization.
- Gross row-writes come from temporary triggers, not from statement text: one batched INSERT carries many rows. No pair changed twice in any write.
- Bytes per row are measured with `dbstat` right after the bulk build: 57 to 62, table and indexes, not the plan's upper bound of 162.
  With 162 the bytes test would pass for a few writes; the other two tests do not use it.
- `Edge.derived` is not in the blobs. Keeping direct edges as rows for it (plan, section 4.3) would only add writes.

## 4. The routine writes

"Worst fall" is gross rows / all blobs; "`exist` only" ignores every other bitmap; "bytes ratio" is changed blob bytes / row bytes replaced;
"rest" is the share of statements outside `ReachabilityIndex._add_direct_edge_unsafe`. Each is the worst of the targets.

| world | people / issues | closure rows | write | gross rows, each target | blobs, each target | worst fall | `exist` only | bytes ratio | rest |
|---|---|---|---|---|---|---|---|---|---|
| open-u40 | 40 / 10 | 9,901 | add_ordinary_issue | 225 / 305 / 301 | 164 / 178 / 174 | 1.37 | 3.00 | 1.30 | 0.47 |
|  | |  | add_public_issue | 228 / 225 / 304 | 147 / 164 / 181 | 1.37 | 3.00 | 1.30 | 0.48 |
|  | |  | add_team_member | 1 / 3 / 5 | 4 / 6 / 14 | 0.25 | 0.50 | 6.95 | 0.55 |
|  | |  | revoke_team_member | 3 / 3 / 2 | 7 / 6 / 6 | 0.33 | 0.75 | 3.81 | 0.68 |
|  | |  | set_level | 79 / 80 / 80 | 111 / 115 / 115 | 0.70 | 1.40 | 3.15 | 0.64 |
| open-u120 | 120 / 10 | 24,004 | add_ordinary_issue | 724 / 793 / 793 | 318 / 311 / 312 | 2.28 | 4.64 | 1.01 | 0.42 |
|  | |  | add_public_issue | 793 / 728 / 812 | 311 / 318 / 350 | 2.29 | 4.67 | 0.98 | 0.42 |
|  | |  | add_team_member | 14 / 2 / 1 | 24 / 6 / 4 | 0.25 | 0.50 | 4.48 | 0.95 |
|  | |  | revoke_team_member | 1 / 1 / 1 | 4 / 4 / 4 | 0.25 | 0.50 | 8.80 | 0.52 |
|  | |  | set_level | 250 / 250 / 250 | 277 / 277 / 277 | 0.90 | 1.81 | 2.78 | 0.49 |
| open-u360 | 360 / 10 | 55,869 | add_ordinary_issue | 1,579 / 1,596 / 1,654 | 799 / 786 / 791 | 1.98 | 3.99 | 1.21 | 0.46 |
|  | |  | add_public_issue | 1,654 / 1,579 / 2,338 | 791 / 799 / 825 | 1.98 | 3.99 | 1.20 | 0.45 |
|  | |  | add_team_member | 1 / 7 / 2 | 4 / 11 / 5 | 0.25 | 0.50 | 7.68 | 0.46 |
|  | |  | revoke_team_member | 23 / 1 / 3 | 40 / 4 / 6 | 0.25 | 0.50 | 7.87 | 0.99 |
|  | |  | set_level | 395 / 395 / 392 | 559 / 559 / 753 | 0.52 | 1.04 | 4.71 | 0.58 |
| team-f0.003-m0.05 | 30 / 318 | 40,663 | add_ordinary_issue | 142 / 121 / 122 | 104 / 100 / 100 | 1.21 | 1.86 | 3.26 | 0.55 |
|  | |  | add_public_issue | 202 / 202 / 202 | 119 / 119 / 119 | 1.70 | 3.26 | 2.80 | 0.37 |
|  | |  | add_team_member | 45 / 314 / 144 | 81 / 563 / 257 | 0.56 | 0.98 | 2.68 | 0.89 |
|  | |  | revoke_team_member | 536 / 236 / 303 | 890 / 420 / 541 | 0.56 | 1.00 | 1.60 | 0.93 |
|  | |  | set_level | 31 / 23 / 15 | 54 / 46 / 38 | 0.39 | 0.79 | 13.62 | 0.53 |
| team-f0.003-m0.3 | 30 / 1,900 | 231,281 | add_ordinary_issue | 142 / 121 / 122 | 104 / 100 / 100 | 1.21 | 1.86 | 12.83 | 0.55 |
|  | |  | add_public_issue | 202 / 202 / 202 | 119 / 119 / 119 | 1.70 | 3.26 | 11.42 | 0.37 |
|  | |  | add_team_member | 225 / 1,779 / 759 | 405 / 3,200 / 1,364 | 0.56 | 1.00 | 2.44 | 0.89 |
|  | |  | revoke_team_member | 3,137 / 1,333 / 1,711 | 5,213 / 2,365 / 3,064 | 0.56 | 1.00 | 1.55 | 0.93 |
|  | |  | set_level | 13 / 23 / 31 | 38 / 46 / 54 | 0.34 | 0.68 | 65.19 | 0.53 |
| team-f0.01-m0.3 | 30 / 1,929 | 235,878 | add_ordinary_issue | 142 / 121 / 122 | 104 / 100 / 100 | 1.21 | 1.86 | 13.38 | 0.55 |
|  | |  | add_public_issue | 202 / 202 / 202 | 119 / 119 / 119 | 1.70 | 3.26 | 11.91 | 0.37 |
|  | |  | add_team_member | 225 / 1,779 / 864 | 405 / 3,200 / 1,551 | 0.56 | 1.00 | 2.44 | 0.89 |
|  | |  | revoke_team_member | 3,137 / 1,333 / 1,711 | 5,213 / 2,365 / 3,064 | 0.56 | 1.00 | 1.55 | 0.93 |
|  | |  | set_level | 13 / 23 / 31 | 38 / 46 / 54 | 0.34 | 0.68 | 65.22 | 0.53 |
| team-f0.02-m0.3 | 30 / 1,971 | 242,217 | add_ordinary_issue | 142 / 121 / 122 | 104 / 100 / 100 | 1.21 | 1.86 | 14.05 | 0.55 |
|  | |  | add_public_issue | 202 / 202 / 202 | 119 / 119 / 119 | 1.70 | 3.26 | 12.55 | 0.37 |
|  | |  | add_team_member | 225 / 1,779 / 1,015 | 405 / 3,200 / 1,820 | 0.56 | 1.00 | 2.43 | 0.89 |
|  | |  | revoke_team_member | 3,137 / 1,333 / 1,711 | 5,213 / 2,365 / 3,064 | 0.56 | 1.00 | 1.55 | 0.93 |
|  | |  | set_level | 13 / 23 / 31 | 38 / 46 / 54 | 0.34 | 0.68 | 65.09 | 0.53 |
| team-f0.003-m1.0 | 30 / 6,326 | 764,629 | add_ordinary_issue | 142 / 121 | 109 / 104 | 1.16 | 1.75 | 14.47 | 0.55 |
|  | |  | add_public_issue | 202 / 202 | 121 / 121 | 1.67 | 3.16 | 11.18 | 0.37 |
|  | |  | add_team_member | 720 / 5,874 | 1,298 / 10,573 | 0.55 | 1.00 | 1.89 | 0.89 |
|  | |  | revoke_team_member | 10,449 | 17,379 | 0.60 | 1.00 | 0.59 | 0.93 |
|  | |  | set_level | 14 | 42 | 0.33 | 0.67 | 59.03 | 0.53 |
| extra-team-f0.06-m0.05 | 60 / 1,364 | 265,536 | add_ordinary_issue | 210 / 208 / 175 | 145 / 147 / 127 | 1.38 | 1.86 | 12.08 | 0.60 |
|  | |  | add_public_issue | 382 / 382 / 382 | 179 / 179 / 179 | 2.13 | 4.15 | 8.12 | 0.35 |
|  | |  | add_team_member | 403 / 70 / 182 | 691 / 126 / 325 | 0.56 | 0.99 | 1.76 | 0.93 |
|  | |  | revoke_team_member | 1,066 / 122 / 344 | 1,799 / 218 / 565 | 0.56 | 0.99 | 1.55 | 0.95 |
|  | |  | set_level | 37 / 31 / 33 | 60 / 72 / 76 | 0.43 | 0.86 | 54.88 | 0.48 |

Never judged: `team-f0.003-m1.0` (stopped) and `extra-team-f0.06-m0.05` (not in the plan). Outbox rows, residue writes and
`_reconcile_subject` calls per write are in the raw file; for the largest revoke completed they are 3,137, 0 and 56,158, and a blob closure removes none of them.

## 5. Size, path counts and id order

| world | status | people | issues | closure rows | direct | max paths | row bytes each | rows on disk | blobs on disk | fall |
|---|---|---|---|---|---|---|---|---|---|---|
| open-u40 | complete | 40 | 10 | 9,901 | 4,537 | 4 | 57 | 565,248 | 163,840 | 3.5x |
| open-u120 | complete | 120 | 10 | 24,004 | 9,877 | 4 | 57 | 1,372,160 | 208,896 | 6.6x |
| open-u360 | complete | 360 | 10 | 55,869 | 19,650 | 3 | 60 | 3,358,720 | 339,968 | 9.9x |
| team-f0.003-m0.05 | complete | 30 | 318 | 40,663 | 14,876 | 1 | 58 | 2,355,200 | 1,085,440 | 2.2x |
| team-f0.003-m0.3 | complete | 30 | 1900 | 231,281 | 83,829 | 1 | 60 | 13,787,136 | 6,119,424 | 2.3x |
| team-f0.01-m0.3 | complete | 30 | 1929 | 235,878 | 86,259 | 1 | 60 | 14,061,568 | 6,225,920 | 2.3x |
| team-f0.02-m0.3 | complete | 30 | 1971 | 242,217 | 89,463 | 1 | 60 | 14,483,456 | 6,373,376 | 2.3x |
| team-f0.003-m1.0 | STOPPED (20 min) | 30 | 6326 | 764,629 | 276,815 | 1 | 62 | 47,456,256 | 22,577,152 | 2.1x |
| extra-team-f0.06-m0.05 | complete | 60 | 1364 | 265,536 | 69,158 | 2 | 59 | 15,740,928 | 4,505,600 | 3.5x |

Path counts: all 1 in the 30-person worlds, up to 4 in the open worlds, up to 2 in the extra one. No pair of a built world had more than one direct edge.
Half of the `exist` blobs hold at most two pairs in every world but `open-u360` (median 28), which is why the overhead eats the saving.

Number of blobs / payload bytes, by the order the node ids are handed out:

| world | blobs / payload bytes as built | grouped by project | grouped, 10% moved | scattered |
|---|---|---|---|---|
| open-u40 | 1,880 / 54,155 | 1,880 / 62,671 | 1,880 / 62,848 | 31,496 / 566,928 |
| open-u120 | 2,071 / 89,295 | 2,071 / 106,516 | 2,071 / 105,738 | 70,058 / 1,261,044 |
| open-u360 | 2,658 / 179,384 | 2,658 / 206,599 | 2,658 / 207,605 | 153,376 / 2,760,768 |
| team-f0.003-m0.05 | 14,246 / 334,427 | 14,246 / 328,798 | 14,246 / 337,868 | 111,078 / 1,999,404 |
| team-f0.003-m0.3 | 78,828 / 1,827,948 | 90,189 / 1,956,137 | 90,335 / 1,986,107 | 630,220 / 11,343,960 |
| team-f0.01-m0.3 | 80,060 / 1,861,796 | 91,421 / 1,989,446 | 91,567 / 2,017,245 | 644,274 / 11,596,932 |
| team-f0.02-m0.3 | 81,818 / 1,908,738 | 93,179 / 2,033,826 | 93,343 / 2,064,120 | 663,360 / 11,940,480 |
| team-f0.003-m1.0 | 290,261 / 6,370,201 | 291,189 / 6,274,127 | 304,334 / 6,542,008 | 2,029,323 / 36,634,944 |
| extra-team-f0.06-m0.05 | 56,240 / 1,433,349 | 56,240 / 1,365,579 | 56,240 / 1,407,855 | 670,726 / 12,073,068 |

- **Ranges per project ("IP addresses") buy nothing here**: between 5% smaller and 19% larger than the ids as built. The bulk build already
  hands out neighbouring ids, and rounding ranges up pushes some worlds past one block of 65,536.
- After 10% of issues change project the grouped ids cost at most 4.5% more. Scattered ids cost 6 to 15 times more.

## 6. Controls

All seen red; the literal output is in the test module's docstring (M1 to M12). In every run of the script itself, before and after each
write: the blobs decode to exactly the closure rows in both directions, inserts minus deletes explain the row count, and scattered ids give
1.0 to 1.1 rows per blob. Each world's first write changes nothing and is counted as 0 in every column (it reads with 3 statements).

The closure sizes, the `exist` payloads (87,502 and 870,011 bytes) and the public issue's 202 rows and 42 + 20 blobs equal
the plan's section 4.1, which came from a separate scratch probe.
