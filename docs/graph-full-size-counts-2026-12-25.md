# What the graph index must store at full size, counted (2026-12-25)

> **ACTIVE-PLAN**, session 2026-12-23a. Rows: `TK-350`, `TK-351`, `TK-28`. Nothing in `src/`, `tests/` or `tasks/` changed.
> Every number is **RUN** unless marked READ or REASONED. Worlds: `benchmarks/atlassian_scale_gen.py`, seed 20261206, 1,000 people, f=1.0, whole
> worlds, no sampling of projects or spaces. Only the bytes per pair are sampled (800 blocks by object, 180 to 365 by subject, of up to 1.1 million).
> Base `b15243b`, Python 3.13, pyroaring only in the shared-set sizes. Scripts and raw figures: `docs/evidence/graph-full-size-counts-2026-12-25.{py,json}`.

## 1. Answers

1. **The 4.5 billion is right for open Jira, and only for it.** Open 4,527,357,990 pairs; scoped 3,444,316,657; the team tenant 515,221,356;
   Confluence only **87,406,978**.
2. **As 4,096-pair blocks this is small:** 2.1 GB for open Jira with ids in load order, 0.28 to 0.39 GB with similar objects next to each other, 7.3 GB with
   random ids. Confluence: 0.12, 0.04 to 0.09 and 0.29 GB. Payload in both directions, without database row overhead.
3. **After that the pairs are no longer the big part.** Open Jira also needs 21.1 million node rows, 2.6 million residue rows and 9.8 million residue references:
   about **5.0 GB** on PostgreSQL in today's tables (REASONED from 158.5, 177.6 and 122.8 bytes per row, RUN on 10,000 issues).
4. **Path counts are almost all 1.** Above 1: 0.13% (open), 0.05% (scoped), 0.0015% (team), 0.39% (Confluence). The largest count anywhere is 4.
5. **The sets repeat enormously.** 15.4 million nodes of open Jira hold 531,777 different people sets; one set (everybody) carries over 90% of its pairs.
6. **Whole sets can be worked out quickly.** This counter needs 95 CPU s and 797 MB for open Jira, 106 for scoped, 15 for the team tenant, 40 for Confluence, in plain
   Python: evaluate each rule once per object on a set of people, not once per person. It is a counter, not a builder: it writes no rows.
7. **The shipped bulk build cannot build Confluence at any size** (READ, `bulk_build.py::bulk_build`; RUN: the constructor reported is `incremental`): it refuses the recursive
   `page#can_view`, and the fallback goes tuple by tuple. That needs fixing before memory matters there.

## 2. Pairs by kind of node

| | Jira open | Jira scoped | team tenant | Confluence |
|---|---|---|---|---|
| objects | 1,000,000 issues | 1,000,000 issues | 240,397 issues | 600,800 pages, 30,040 posts |
| stored tuples | 3,077,807 | 3,077,785 | 714,773 | 3,674,054 |
| **pairs** | **4,527,357,990** | **3,444,316,657** | **515,221,356** | **87,406,978** |
| answers on issues / pages | 1,162,564,502 | 373,902,357 | 12,171,856 | 44,324,719 |
| other boolean relations there | 1,197,146,385 | 955,571,196 | 12,412,911 | 1,116,470 |
| **leaf nodes there** | **2,157,692,362** | **2,106,108,605** | **489,342,050** | 10,788,409 |
| plain relations there | 3,060,436 | 3,060,442 | 711,450 | 27,859,348 |
| projects or spaces: answers | 1,017,787 | 626,560 | 6,447 | 132,968 |
| - other boolean | 1,481,472 | 1,133,047 | 9,665 | 104,362 |
| - leaf nodes | 3,335,794 | 2,870,478 | 375,895 | 2,940,151 |
| - plain relations | 1,005,530 | 1,004,682 | 185,545 | 134,149 |
| schemes and levels | 50,323 | 35,891 | 3,118 | 0 |
| groups and organization | 3,399 | 3,399 | 2,419 | 6,402 |
| **without people on leaf nodes (`TK-351`)** | 2,379,089,755 | 1,348,097,503 | **28,602,431** | 76,866,800 |
| **only relations somebody asks for, plus groups** | 1,163,585,688 | 374,532,316 | 12,180,722 | 44,464,089 |

- "Without people on leaf nodes" keeps the direct edges into a leaf and drops every other pair there: -47% open, -61% scoped, **-94% team**, -12% Confluence.
- "Asked for" is my choice (REASONED): `can_view` and `can_edit` on issues, pages and posts, `can_manage_restrictions` on pages, `viewer` and `can_create` on projects,
  `can_view_pages`, `can_edit_pages` and `can_edit_blogs` on spaces. Counts for every relation are in the json, so another choice is a sum. It counts what the answers take, not what
  is needed to keep them right on a write.
- Two leaves are 2.0 billion of Jira open and scoped alone: `ticket#browse.0` and `ticket#edit_grantee.0`, both "licensed from project", 1,000 people on every issue.
- Who points: people make 99.6% (open), 99.4%, 99.2% and 90.4% (Confluence) of the pairs. Stars: 3.2, 3.0, 0.55 and 5.2 million. Usersets and bare objects: 16.4, 16.3, 3.7, 3.2 million.
- Pairs per person, median / most: open 4,343,009 / 5,645,534; scoped 3,316,883 / 5,104,205; team 505,244 / 642,700; Confluence 74,622 / 370,954. Asked for only: 1,112,687 / 1,520,579;
  309,414 / 1,291,417; 10,043 / 55,183; 40,562 / 191,835.
- **Confluence is small because the generator hides pages:** nobody can view 420,534 of 600,800 (70%). Same generator, other shares of restricted pages (full size): 5% gives
  163,593,941 pairs, 20% gives 91,091,743, 80% gives 74,637,515. So up to about twice as much, not billions, unless most spaces are open to everybody (20% are here).

**Growth:** open 4.83, 47.3, 452 million and 4.53 billion pairs at f=0.001, 0.01, 0.1, 1.0; scoped 3.64, 35.5, 347 million, 3.44 billion; Confluence 0.22, 1.39, 9.88, 87.4 million.

## 3. Counts, flags, exceptions

| | open | scoped | team | Confluence |
|---|---|---|---|---|
| paths = 1 | 4,521,288,885 | 3,442,745,615 | 515,213,704 | 87,062,584 |
| = 2 | 5,875,485 | 1,539,756 | 7,652 | 342,028 |
| = 3 | 193,618 | 31,284 | 0 | 2,359 |
| = 4 (the most) | 2 | 2 | 0 | 7 |
| pairs with a direct edge | 2,378,051,874 | 1,347,074,874 | 28,415,577 | 55,799,364 |
| residue rows | 2,581,154 | 2,784,151 | 487,519 | 1,833,243 |
| - with a `user:*` star | 217,292 | 30,034 | 0 | 0 |
| - with exceptions (`neg`) / names in them | 30,036 / 3,385,980 | 30,034 / 2,600,463 | 0 | 0 |
| - usersets kept beside the edges (`upos`) | 6,397,070 | 4,790,239 | 974,317 | 3,665,680 |
| node rows | 21,055,304 | 20,959,698 | 4,862,420 | 8,287,561 |
| - of them leaf nodes | 12,715,978 | 12,716,001 | 3,022,562 | 1,898,926 |

- **Counts above 1 sit in few places:** Jira nearly all in `ticket#level_member.1` (6,019,020 of 6,069,105), someone in two developer groups; Confluence in `restricted_viewer` and what copies it.
  A person who is both a restricted viewer and a restricted editor has a direct count of 2, so direct is a number, not a flag.
- **Counts above 1 are never on a boolean relation:** the processor writes one edge per person, count 1. So the 2.36 billion pairs there (open) need no count and no flag of their own.
- **All exceptions are on `ticket#level_blocked`**, an intermediate relation. `can_view` and `can_edit` have none here.

## 4. How the sets repeat (people only)

| | open | scoped | team | Confluence |
|---|---|---|---|---|
| nodes with people | 15,416,622 | 15,506,911 | 3,652,943 | 3,147,931 |
| different sets | 531,777 | 537,603 | 14,393 | 239,612 |
| members if each set is stored once | 60,963,048 | 68,852,232 | 125,611 | 7,010,431 |
| fall against people pairs | 74x | 50x | 4,068x | 11x |
| sets that carry 50 / 90 / 99% of the pairs | 1 / 1 / 148,319 | 1 / 1,963 / 213,148 | 1 / 1 / 67 | 28 / 45,778 / 138,837 |
| **asked-for relations: different sets** | 478,358 | 382,132 | 7,659 | 16,726 |
| - members once / fall | 55,964,056 / 21x | 60,020,251 / 6x | 93,090 / 131x | 334,179 / 133x |
| - used by one node only | 416,918 | 182,475 | 6,099 | 7,375 |
| - as roaring bitmaps, each once | 119.6 MB | 126.1 MB | 0.31 MB | 0.93 MB |

**A base plus exceptions** (base: the same rules without the people named on the issue itself; Jira only):

| | bases | members | issues with exceptions | exceptions |
|---|---|---|---|---|
| open `can_view` / `can_edit` | 7,638 / 4,965 | 879,664 / 398,267 | 85,755 / 679,248 | 106,628 / 1,032,826 |
| scoped | 10,391 / 7,492 | 775,688 / 501,882 | 719,477 / 745,197 | 813,339 / 874,928 |
| team | 161 / 147 | 3,256 / 3,095 | 10,958 / 17,619 | 36,991 / 20,357 |

So the 1.16 billion answer pairs of open Jira are 1.3 million members, 1.1 million exceptions and 2 million pointers. The redesign note's "bases per key" was 14,279 keys; equal
contents bring it to 7,638. This says nothing about the cost of writes.

## 5. Compressed bytes

The codec of `closure_blocks_probe.py::encode` (delta, byte planes, `zlib` 6, counts and flags kept), 4,096 pairs. Cells: bytes per pair by subject + by object = GB for both.

| kept | node ids | open | scoped | team | Confluence |
|---|---|---|---|---|---|
| all pairs | load order | 0.377 + 0.092 = 2.12 | 0.426 + 0.136 = 1.94 | 0.113 + 0.073 = 0.096 | 0.906 + 0.424 = 0.116 |
| | by relation, then load order | 0.165 + 0.076 = 1.09 | 0.169 + 0.128 = 1.02 | 0.025 + 0.041 = 0.034 | 0.785 + 0.536 = 0.115 |
| | random | 0.790 + 0.811 = 7.25 | 0.841 + 1.087 = 6.64 | 0.765 + 0.667 = 0.738 | 1.272 + 2.047 = 0.288 |
| | by relation, then project or space | 0.040 + 0.045 = 0.387 | 0.031 + 0.049 = 0.274 | 0.024 + 0.042 = 0.034 | 0.621 + 0.379 = 0.087 |
| | by relation, project, equal sets together | 0.025 + 0.036 = 0.277 | 0.025 + 0.043 = 0.233 | 0.022 + 0.040 = 0.032 | 0.264 + 0.222 = 0.042 |
| no people on leaves | load order | 1.13 | 1.01 | 0.009 | 0.110 |
| | random | 3.61 | 3.17 | 0.091 | 0.252 |
| | equal sets together | 0.158 | 0.118 | 0.003 | 0.034 |
| asked for only | load order | 0.721 | 0.450 | 0.002 | 0.061 |
| | random | 1.82 | 1.10 | 0.035 | 0.118 |
| | equal sets together | 0.071 | 0.042 | 0.001 | 0.005 |

- **Numbering by relation and project gets nearly all of the gain, and it is a fixed place:** it does not need set contents. Putting equal sets together makes it 1.1 to 2.1 times smaller again, but a node's place then moves with its set.
- "Load order" numbers all nodes of an issue together, as single writes do. "By relation" is what the shipped bulk build does, except that it sorts names as text (READ).
- **Add the row a block sits in.** Open Jira has 1,105,312 blocks per direction; at about 100 bytes each with its index (REASONED) that is 0.2 GB, as much as the best payload. Larger blocks help there.
- Sampling error: two draws (120 and 800 blocks) differ by at most 5% for all pairs in load order; for the smallest figures up to 20%.

## 6. How far to trust the counter

- **Equal to the shipped builder, row by row** (subject, object, direct, paths, derived flag, node set, every residue), in 21 small worlds, seeds 1 to 3 and the default. Largest: Jira open 574,055
  pairs, scoped 1,146,632, team 1,222,223, all with 1,000 people; Confluence 217,746.
- Confluence: 2 worlds against the incremental builder (9,657 and 12,187 pairs); 5 more against the bulk builder with its recursion refusal lifted and pages in parent-first order. On the 12,187-pair world both gave the same.
- **At full size:** 136 sampled objects, 3,556 checks against `tests/oracle.py`, 760 allowed, 0 differences.
- The numbers another agent took from the set engine come out the same: 2,927,804 / 767,183 / 586,668 / 61,945 / 421,940 pairs and 78 / 2,241 / 1,620 / 269 / 418 sets (they count the empty set too).
  A separate builder being written beside this one also got 4,527,357,990 and 87,406,978 (READ, its note).
- **Seen to fail:** ignoring an exclusion gave 192 wrong rows, counting one path per arm 2,789, a direct count held at 1 gave 36 wrong rows on Confluence. That last break stays green on Jira: no Jira pair here has a direct count above 1.
- The codec gave 50 random blocks byte for byte equal to the probe's. On 3.6 million pairs the sample said 0.455 bytes, the whole encoding 0.443.
- **Limits:** synthetic worlds; flat groups; no measured database size, only payloads; no write was counted.

## 7. What this suggests (REASONED)

1. **A full-size graph index is feasible as blocks.** Even random ids cost 7.3 GB, against 548 GB as rows.
2. **The next cost is nodes and residues, about 5 GB for open Jira.** 12.7 of 21.1 million nodes are leaves. A node number computed from (relation, object number) would remove most of the table and
   give the "by relation" order for free; ordering objects by project brings the rest.
3. **`TK-351` is not needed for size once pairs are in blocks** (2.1 to 1.1 GB in load order). It still matters for writes: about 2,100 pairs per new Jira issue are leaf pairs.
4. **Do not store counts on every pair.** Keep a list of the counts above 1 (at most 6.1 million entries here). Pairs of boolean relations are always direct 1, paths 1;
   the direct mark matters only on about 16 million leaf and plain pairs.
5. **The builder should work per object on sets,** remembering each distinct input. Confluence needs parent-first order over pages, and today has no bulk path at all.
