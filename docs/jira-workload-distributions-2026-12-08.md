# Jira workload distributions for TK-325 (ACTIVE-PLAN, 2026-12-08)

Status: ACTIVE-PLAN for TK-325; FROZEN when that row closes. Corrections go dated at the top.
Notes: `.scratch/2026-12-08b/jira-research-notes.md` (untracked). The raw Apache counts used in section 1 are in
`.scratch/2026-12-08b/apache/counts.txt` (untracked, so the summary below is the record).

Labels: READ = fetched this session (URL); MEASURED = first-hand probe by this agent; REASONED = arithmetic or inference; UNVERIFIED = recalled or not found.

**Caveat that governs everything:** public open-source Jira instances are browse-by-anyone. They inform issue counts, creation rates and
contributor counts. They say nothing about permission structure (who can see what). Permission-shape parameters come from the
owner's words and Atlassian's sizing guide only.

## 1. Issues per project

- MEASURED 2026-12-08, `https://issues.apache.org/jira/rest/api/2/project` plus `/search?jql=project="K"&maxResults=0` (`total`), 674 project keys, 661 returned a count
  (13 timed out or failed, dropped): total issues 1,194,897.
  Median 312 (322 of 661 nonzero projects have median 320), mean 1,773, p75 1,128, p90 4,178, p95 7,988, p99 28,097, max 62,316 (SPARK). 27 projects exceed 10,000.
  Share of projects at or under 2,000 issues: 81%; at or under 3,000: 86%.
  Caveat: ages differ (Apache projects run up to 25 years; many are tiny or dead), so this is a lifetime count, not a 5-year count.
- READ, `https://ar5iv.labs.arxiv.org/html/2201.08368` (Montgomery, Luders, Maalej, MSR 2022, DOI 10.1145/3524842.3528486): 16 repositories, 1,822 projects, 2,686,282 issues,
  so mean ~1,474 per project. Per-repo mean issues per project (ratio calculated by the fetch tool, not in the paper): Apache 1,545 (657 projects),
  RedHat 748 (472), Spring 854 (81), MongoDB 1,444 (95), JIRA (Atlassian's own) 2,232 (123), Qt 3,910 (38), Sonatype 5,134 (17), Mojang 26,301 (16, a bug-report firehose).
  Means only; the paper gives no per-project distribution. Note it counts 657 Apache projects where the live REST list has 674 keys (the dataset is from 2021-22).
- Comparison to the owner (1-2k typical, at most 3k at 5 years for 90%+, one 10k+ outlier): REASONED, consistent. Apache's median is lower (312), the mean of 1.5-1.8k is
  in the owner's range, and the owner's "90% under 3k" sits near Apache's 86% (a lifetime figure, so Apache is if anything the harsher test). The tail is heavier in public data (p99 28k, 4% over 10k) than the owner's single outlier.

## 2. Creation rate

- MEASURED 2026-12-08 (same probe, `created>=-365d`): 47,545 issues created in the last year across 661 projects; only 197 projects created any. Among active projects:
  median 19 per year, p90 540, p99 (over all 661) 1,371.
- The owner's "3k after 5 years" = 600 per year = 1.6 per day. That is about the Apache p90 of active projects (540 per year). REASONED: plausible for a busy team project, high for the median.
- Users per project and distinct contributors: NOT FOUND. The MSR paper reports no user counts (READ above, per the fetch). The anonymised dataset could give reporters/assignees per project; not computed.
  UNVERIFIED. Treat browsers-per-project as set by permissions, not by public data.

## 3. Teams

- READ, `https://www.atlassian.com/blog/2016/08/build-an-agile-team`: Atlassian teams of ideally 5-7. READ (search summary), `https://www.mountaingoatsoftware.com/scrum-team`: 5-9 for Scrum. The owner's 5-20 is wider; REASONED: 5-9 is the core, 10-20 the tail.
- People per team count, teams per person, projects per team: no public distribution found. UNVERIFIED; use the owner's numbers (1-3 teams per person, 1-2 projects per team).

## 4. Instance size (Atlassian DC size profiles)

READ, `https://confluence.atlassian.com/enterprise/jira-data-center-size-profiles-955171062.html` (upper bounds; above Large is XLarge):

| Metric | Small | Medium | Large |
|---|---|---|---|
| Issues | 150,000 | 600,000 | 2,000,000 |
| Projects | 200 | 800 | 2,500 |
| Users | 1,000 | 10,000 | 100,000 |
| Groups | 2,000 | 10,000 | 50,000 |
| Comments | 250,000 | 1,000,000 | 4,000,000 |
| Permission schemes | 25 | 100 | 400 |
| Issue security schemes | 50 | 200 | 800 |

READ, `https://confluence.atlassian.com/display/ENTERPRISE/Confluence+Data+Center+load+profiles` (as extracted by the fetch tool; the column labelling "Total spaces" vs content may be mis-parsed, re-check before quoting):
S: content up to 500k, spaces up to 1,000, local users up to 1,000; M: 500k-2.5M, 1,000-2,500, 1,000-10,000; L: 2.5M-10M, 2,500-5,000, 10,000-100,000; XL: 10M-25M, 5,000-50,000, 100,000-250,000.

Derived ratios (REASONED from the table): Small-to-Medium instances run about 750 issues per project at the Medium upper bound (600k/800) and 750 at Small (150k/200), about 150 issues per user (150k/1,000) at Small and 60 per user at Medium.
Projects per user: 0.2 at Small, 0.08 at Medium. The owner's tenant (1,000 users, ~140 projects, ~200k issues) is at the Small/Medium edge on issues and Small on projects; consistent. Atlassian advises few permission schemes
(it says there is little reason to grow beyond Small), so many projects share one scheme; the permission structure is team-based groups, as the owner describes.

## 5. Public versus restricted projects, security levels

No public data found. UNVERIFIED. The Atlassian guide's 25-scheme Small bound suggests few distinct schemes, not the share of public projects. Use the owner: most projects are seen by a few teams, plus
one public-to-everyone project in the benchmark to measure the tail.

## 6. Jira Service Management request participants

Searched 2026-12-08; no public figure for participants per ticket exists in what was found. READ (search summary): participants must have project access, who can be added depends on customer permissions
(`https://confluence.atlassian.com/servicemanagementserver106/adding-request-participants-1573492153.html`); a community post reports a limit of 50 organisations per request type
(`https://community.atlassian.com/t5/Jira-Service-Management/Any-known-work-around-for-request-type-permission-limits/qaq-p/2895426`), which bounds organisations, not participants. The only number is the owner's: 10-15 maximum per issue (owner, 2026-12-08, TK-325 log).

## 7. Proposed parameters for TK-325

| Parameter | Value | Source | vs owner |
|---|---|---|---|
| Team size | 5-20, mean ~10-12 (skewed to 5-9, tail to 20) | owner; Atlassian 5-7, Mountain Goat 5-9 | same |
| Teams per person | 1 (~65%), 2 (~25%), 3 (~10%); mean ~1.45 | owner range; split is REASONED | same range |
| Projects per team | 1 (~70%), 2 (~30%); mean 1.3 | owner range; split REASONED | same range |
| Projects per 1,000 users | ~110-140 (follows from the above); within DC Small (<=200) | REASONED; DC table | owner implies it |
| Issues per ordinary project | lognormal-ish, median ~800, mean ~1.5k, 90% under 3k | owner; Apache mean 1.5-1.8k, 86% under 3k | same |
| Heavy tail | optional 1% of projects at 5-10k (Apache p99 28k) | MEASURED Apache | beyond owner; sensitivity only |
| Issue creation | ~600/yr for a busy project (3k at 5 yr); median far lower | MEASURED Apache p90 active 540/yr | same |
| Helpdesk outlier | 1 project, 10-12k issues; per-issue visibility = helpdesk team (~8) + submitter + 1-5 manually added; max 15 | owner (2026-12-08, TK-325 log) | per owner; not visible to everyone |
| Public project | 1 project, ~3k issues, visible to all U users | owner (TK-325 says include one) | tail probe |
| Permission schemes | few, shared (<=25) | READ DC guide | not in owner words |

## 8. Implied closure rows (REASONED arithmetic)

Rows ~ sum over issues of (users who can see the issue). Per-issue visible users V for an ordinary project: 1.3 teams x ~11 people, less overlap = ~14 (take 14).
Teams T = U x 1.45 / 11 = 0.132 U. Projects P = 1.3^-1 x ... simplified: each team owns 1.3 projects, each project seen by 1.3 teams, so P ~ T (take P = 0.132 U).

| | U = 1,000 | U = 10,000 |
|---|---|---|
| Teams / ordinary projects | 132 | 1,320 |
| Ordinary issues (x 1.5k mean) | 198,000 | 1,980,000 |
| Rows, ordinary (x 14) | 2.8M | 27.7M |
| Helpdesk: 11k issues x ~12 visible | 132,000 | 132,000 |
| Public project: 3k issues x U | 3.0M | 30.0M |
| Total rows | ~5.9M | ~57.8M |
| Rows per issue overall | ~29 | ~29 |

Reading: ordinary and helpdesk rows are small (helpdesk is 2% of the 1,000-user total, a rounding error, as the owner's participant model says it should be). At 1,000 users the one public project is as big as the entire team-scoped
tenant; at 10,000 it is about half the total, and it grows linearly with U while the rest also does. Without the public project: 2.9M and 27.8M rows. Compare the TK-314 flat case, quoted in the TK-325 row as ~5k rows per issue (not re-derived here): the owner's shape is ~14 per issue (ordinary), ~12 (helpdesk), U per issue (public), so ~two orders of magnitude fewer rows per issue
on the ordinary part. Absolute rows are still millions, so the SQLite and PG builds, not the per-check cost, are where size shows. UNVERIFIED: whether the index stores one row per (issue, user) or goes through group nodes; the arithmetic assumes the former, the worse case.

## 9. Most load-bearing sources

1. Atlassian Jira DC size profiles: https://confluence.atlassian.com/enterprise/jira-data-center-size-profiles-955171062.html
2. Montgomery et al., Public Jira Dataset: https://arxiv.org/abs/2201.08368 (table via https://ar5iv.labs.arxiv.org/html/2201.08368)
3. Apache JIRA REST, measured here: https://issues.apache.org/jira/rest/api/2/project
