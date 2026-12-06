# TK-311 verification: docs/tk311-atlassian-semantics-2026-12-05.md (2026-12-05)

FROZEN 2026-12-06 (session 2026-12-05c, TK-307): a verifier report on a landed doc, as-of 2026-12-05. Corrections are appended dated at the top, never edited into the body.

Independent verifier (claude-opus-5-5), session 2026-12-05a's coordinator's verifier. Did not
write the doc under review. Labels: READ (first-hand), REASONED, UNVERIFIED.

## 1. Citations re-fetched

READ 2026-12-05 by WebFetch (S13 by `curl` into `%TEMP%/tk311-verify/dl`, then `grep -o | wc -l`).
16 of 24 sources re-fetched: S1, S2, S3, S4, S5, S6, S7, S8, S9, S10, S11, S12, S13, S14, S15,
S16, S17, S18, S23 (19 URLs). Not re-fetched: S19, S20, S21, S22, S24 (search-snippet / title
sources, and the doc already labels them UNVERIFIED or title-only).

| src | quotes checked | result |
|---|---|---|
| S1 (DC page restrictions) | "View restrictions are inherited..."; "Edit restrictions are not inherited..."; "Restrictions don't override a person's space permission."; "If you restrict viewing to a person or group, only they will be able to see that page and all its child pages"; "You can add restrictions for individuals or for Confluence groups."; "Parent pages (higher up ...) can have their own view restrictions"; "Blog posts don't have parents and can't inherit restrictions" | all present verbatim. R-C16's "able to see and edit that page, plus see its child pages" present ("If you restrict editing to a person or group, they'll be able to see and edit that page, plus see its child pages."). |
| S1, missed / under-claimed | R-C9 "even if the page restriction prevents them from viewing the page" | present VERBATIM ("Users with "Admin" permissions in a space, or users with the System Administrator global permission can remove restrictions from pages, even if the page restriction prevents them from viewing the page.") - doc labels it paraphrase/REASONED; it is DOC. Under-claim, harmless. |
| S1, missed | R-C12 intersection | S1 says "(unless there are further restrictions on the child pages)" - supports intersection; together with the "only they will be able to see that page and all its child pages" sentence, C8 and C9 follow from DOC alone (see § 2). Q-C1 is weaker than the doc says. |
| S1, missed | R-C20 drafts | "You can apply page restrictions to published and unpublished (draft) pages." is DOC; doc labels REASONED/UNVERIFIED. Under-claim, out of scope anyway. |
| S2 (Cloud restrictions) | all 10 quoted fragments | all present verbatim. No sentence lets a child grant what a parent excludes. |
| S3 (Cloud space perms) | "four default roles..."; "No one can view content they're restricted from viewing." | present. "Manage user access to content": the page's text as returned describes the permission as "Manage content-level permissions - restrict content, open content up, and grant people specific access to content" and elsewhere names "Manage access to individual content"; the exact permission label the doc uses was not confirmed. Minor naming UNVERIFIED. |
| S4 (user classes) | "The All Confluence users class represents all users who have access to Confluence."; "if users have multiple sources of access, the permissions add together." | present. Guests not mentioned (doc says silent: correct). |
| S5 (role FAQ) | "Space access is additive."; "A person can receive access directly and through groups, teams, or user classes."; four role descriptions | present. Overreach (minor): R-C5 "Roles can be assigned to users, groups and user classes (S5, DOC)" - the page as fetched confirms groups and user classes, not individual users in so many words. |
| S6 (anonymous) | site-level sentence; "start with no access"; Viewer/Collaborator roles; "have access to all open content within the space"; "restricted from viewing content when its General access setting is Restricted" | present. The site-level requirement is stated for new sites (doc says so). |
| S7 (DC global perms) | Can Use sentence; confluence-administrators "access all spaces" / "access all pages, including pages with view restrictions"; Personal Space | present. Under-claim: C35's basis "REASONED ... UNVERIFIED wording" - S7 says verbatim "Members of the `confluence-administrators` group can't edit pages by default." C35 is DOC. |
| S8 (DC space perms) | "Space permissions are additive."; "View gives you permission to access the content in this space"; "Add page gives you permission to create new pages and edit existing pages"; "manually remove page restrictions (including on pages they can't see)" | present. |
| S9 (admin key) | "allows organization admins to access restricted content" | present; temporary ("lose access ... after a few minutes of inactivity"), audited, Premium/Enterprise: present. |
| S10 (guests) | three quoted sentences | present. Missed (not contradicting any row): "Guests can't use Confluence at all without space access." The draft's `space.public_view` is two `user:*` wildcards with no `can_use` term, so a guest with no space, or frank (no product access), gets public spaces in the draft. No row tests it; flag for Q-C2. |
| S11 (Jira DC project perms) | Browse description; "Many other permissions depend on this permission."; Work On Issues sentence; Create Issues sentences; "The Anyone group to allow anonymous access" | present. Missed support: Browse covers issues "except for the issues that have been restricted via issue-level security" (supports R-J11/R-J12). Edit Issues section does not mention Browse (doc correctly calls J7 REASONED). |
| S12 (Jira DC issue security) | "the project permissions will then be applied"; level-holder list; "Sub-tasks will also inherit the security level of their parent issue."; "Set issue security" | present. NOT FOUND at this URL: R-J11's "ensures only users who are assigned to this security level may view the issue" - the doc attributes it to "S12 via 11.2 page"; the 11.3 page S12 lacks it (closest: "...let you control which user or group of users can view an issue."). Citation imprecision; the rule stands on S18 and S11. |
| S13 (REST holder types) | 8 holder strings | each found (2 occurrences each in the page's embedded OpenAPI text). |
| S14 (Cloud interactions) | "Almost all work item permissions"; "most specific applicable permission" | present. Also "only users who have been explicitly granted permission can perform an action" supports R-J6. |
| S15 (Jira Core perms overview) | four quoted fragments | present. Under-claim: R-J12's "(within the bounds of the project's permissions)" came back as a quotation, so R-J12 has DOC support, not only REASONED. |
| S16 (Cloud classic perms) | Browse description; "unless work items have been hidden..."; "Jira admins automatically inherit the Administer spaces permission"; the issue-dependent-holder passage | present. **OVERREACH / missed contradicting sentence (defect D1):** the same passage ends "This is a known bug." with a link to JRACLOUD-71397. R-J10 presents the space-name leak as documented semantics ("So project-level visibility and issue-level Browse differ") and row J27 pins it as an ALLOW. |
| S17 (Cloud level holders) | holder list; space lead "is not the same as the Administer spaces permission" | present. "Public" is not defined as anonymous on the page (doc says UNVERIFIED mapping: correct). |
| S18 (JSM levels) | "won't be able to view those work items, even if they can access the rest of the space" | present (core clause). |
| S23 (KB) | both quoted sentences | present. |

No misquote found among the sentences the doc marks DOC, except the S12 "11.2 page" attribution.
Overreach: R-J10 (D1), R-C5 "users" (minor). Under-claims (REASONED where DOC exists): R-C9,
R-C12 (partly), R-C20, R-J12, C35.

## 2. Scenario rows sampled

55 of 82 rows reasoned against the fetched docs (REASONED by this verifier, from § 1's
quotes), including all 11 REASONED-backed rows (C3, C9, C19, C24, C25, C35, J7, J13, J19, J25,
J33), every nested-restriction row (C7-C11), edit-without-view (C15, C24), space admin vs
restricted page (C12, C13), and every security-level row (J10-J17, J21-J23, J35, J36, J41, J42).
All 82 were also checked mechanically against `scen.py` (§ 3).

| rows | verdict | note |
|---|---|---|
| C7, C8, C10, C11 | follow from DOC | S1 "only they will be able to see that page and all its child pages" + S2 "If someone can't view a parent..." |
| C9 | follows from DOC, not REASONED | C's own restriction lists {alice, bob}: R-C10 alone denies carol; intersection reasoning not needed |
| C12, C13 | follow from DOC | S1 verbatim "even if the page restriction prevents them from viewing the page"; S8 "(including on pages they can't see)" |
| C14, C16, C22, C23 | follow from DOC | R-C14/R-C15 sentences |
| C15 | follows from DOC | S2 "if someone lacks space-level permission to edit content..." |
| C19, C20, C21 | follow from DOC | S1 "they'll be able to see and edit that page" (C19 is DOC, not REASONED) |
| C24 | follows (REASONED, sound) | C is view-restricted to {alice, bob}; carol not listed, cannot view, cannot edit |
| C3, C25, C37 | follow (REASONED from Can Use / "users who have access to Confluence") | sound |
| C26 | follows from DOC | "Restrictions don't override a person's space permission." |
| C27-C30 | follow from DOC | S6 (C30 for new sites with site-level enforcement, as the doc says) |
| C31, C32 | follow from DOC | C32 is non-discriminating in the draft: `public_view` is `user:*`-wide, so ANY user (eve too) passes; the row cannot tell guest semantics from "everyone" |
| C34, C35 | follow from DOC (S7) | C35 is DOC ("can't edit pages by default"), labelled REASONED |
| C36 | follows from DOC | S4/S5 |
| J3, J5, J6 | follow | S14 "only users who have been explicitly granted permission" |
| J7 | REASONED, label correct | S11 Edit Issues does not cite Browse; S14 "Almost all" |
| J10-J12, J14, J15, J22, J23, J35, J36, J41, J42 | follow from DOC | S18 + S11 "except for the issues that have been restricted via issue-level security" + S12 holder list |
| J13 | follows; better supported than labelled | S15 "(within the bounds of the project's permissions)" |
| J16, J17 | expectation correct, but **non-discriminating** (D4) | ST1 carries no link to I3 in the tuples; the rows are J14/J15 again on a second ticket. They test the app's copy-the-level write convention (§ 5.2), not R-J16 |
| J19, J25, J33 | REASONED, labels correct | product-access gating of named grants / Anyone; Q-J5 covers J25 |
| J21 | follows from DOC (S12 "'Anyone' (eg. to allow anonymous access)") | S21 bug flagged by the doc: fine |
| J24, J28, J29 | follow | J29 is DOC ("They cannot view the work items inside the space") |
| **J27** | **encodes a documented BUG (D1)** | S16: "...any user who is logged into your site can see the name of the space ... This is a known bug." (JRACLOUD-71397). The ALLOW pins bug behaviour as semantics, and the draft's `project.can_see_project` second arm exists only to reproduce it. Also the draft gates it on `licensed` (Jira product access) where the doc says "logged into your site" |

No row's expected value was found to be derived from the draft rather than the docs, except
J27 (bug encoded as semantics) and the non-discriminating J16/J17/C32. Observation (no row
affected): B, C, G, H, P2, BL1 are written with `view_restricted` only (DC "view restriction",
editing open to anyone who can view). Cloud has no such mode: its "Restricted" general access
makes "Can view" people non-editors. The fixture mixes the two products' restriction modes
silently; no row tests a view-listed user editing a view-restricted page, so nothing is wrong
yet, but it belongs under Open call 4.

## 3. Evidence re-run + own sabotage

READ 2026-12-05, env `graph-reachability-zanzibar-index`, `PYTHONPATH=<repo>;<repo>/src`, cwd
`%TEMP%/tk311-draft`, each run to its own log, rc captured without a pipe.

- `check.py confluence.fga jira.fga`: rc=0. Both drafts: product `parse_schema_ast OK`,
  `oracle parse OK`. Confluence: `graph compile REFUSED: CyclicDerivedDependency derived
  relations form a dependency cycle: [('page', 'can_view')]`. Jira: `graph compile OK;
  warnings: []`. w4 for both: `computedOrDirect=False, computedOnlyOperands=False,
  twoStrata=False`. Matches doc § 4.
- `scen.py`: rc=0, `confluence.fga 40 rows, 0 mismatches` / `jira.fga 42 rows, 0 mismatches`.
  Matches doc § 6.4.
- Transcription check (own script `%TEMP%/tk311-verify/cmp.py`): the doc's § 6.3 tuple blocks
  equal `scen.py`'s `CONF_TUPLES` and `jira_tuples.txt` as sets (no doc-only, no scen-only
  lines; scen has two harmless duplicate lines, gina member / gina restricted_viewer H). All 82
  row ids, subjects, relations, objects and expected values in the doc tables equal `scen.py`'s
  `CONF`/`JIRA` lists; 42 ALLOW confirmed. `jira.fga` in the temp dir is byte-identical to the
  doc's § 5.4 block.
- Instrument weakness: `scen.py::run` prints mismatches but always exits 0 (my sabotage runs
  with 1, 3 and 8 mismatches all returned rc=0). The doc's "rc=0" therefore says nothing about
  the mismatch count; only the printed line does. Not a wrong claim, but a test built from it
  must assert.

Own sabotages (not in doc § 6.4), Confluence draft copied to `%TEMP%/tk311-verify/`:

| variant | edit | literal result |
|---|---|---|
| base | none | `base.fga 40 rows, 0 mismatches` |
| v1 edit restrictions inherit (page only) | `edit_blocked: (edit_restricted or edit_blocked from parent) but not restricted_editor` | `MISMATCH C23 user:carol can_edit page:E1 expected True oracle False`; `v1.fga 40 rows, 1 mismatches` |
| v2 listing lifts restrictions / bypasses space floor | `can_view: (... but not view_blocked) or view_listed or super_admin from home_space` | `MISMATCH C8`, `MISMATCH C25`, `MISMATCH C26`; `v2.fga 40 rows, 3 mismatches` |
| v3 listing ignored (flag alone blocks) | `... but not view_restricted ...` | C4 C5 C7 C10 C19 C20 C21 C33 red; `8 mismatches` |

All three go red as expected. Coverage note: R-C14 (edit does not inherit) is guarded by ONE
row (C23); a single-row guard on a documented DOC rule is thin but sufficient to be seen to fail.

## 4. Open call 2: fail-closed encoding

READ 2026-12-05, `%TEMP%/tk311-verify/oc2.py`, oracle only, rc=0. Marker form built from the
draft: `open: [user:*, anonymous:*]` on every unrestricted page, `can_view: ((can_view from
parent or can_view_pages from space) and (open or view_listed)) or super_admin from home_space`.
It passes the same table: `marker form 40 rows, 0 mismatches`. Literal probe output:

```
draft baseline bob view B: False
draft, B flag write missed -> bob view B: True
draft, P2 anonymous:* flag missed -> anon view P2: True
draft, parent tuple B->D missed -> carol view D: False
marker baseline bob view B / alice view A / carol view D: False True True
marker, A open marker missed -> alice view A: False
marker, restricting B but stale open marker NOT deleted -> bob view B: True
```

Judgement (REASONED from that output): the doc's claim is right AS STATED (a missed flag write
fails open in the `but not` form; a missed marker write fails closed in the `and` form), but it
is half the picture. Each form fails closed in one write direction and open in the other:

- `but not` form: restricting = ADD the flag. A missed add fails OPEN (shown, also per subject
  type: missing only `anonymous:*` opens the page to anonymous). Unrestricting = DELETE the flag;
  a missed delete fails closed.
- `open`-marker form: page creation = ADD the marker; missed fails CLOSED (shown). Restricting an
  existing page = DELETE the marker; a missed delete fails OPEN (shown).

So for the security-relevant transition (restricting an existing page), BOTH forms fail open on
a missed op. The marker form's real advantage is narrower: a new page created without its
marker is invisible rather than visible, i.e. it fails closed on the most frequent write
(creation), and a restriction is never in effect "by absence". Recommendation: the doc should
state both directions; the choice then rests on the creation-path argument and the per-page
tuple cost, not on a blanket "fails closed". Also note (READ): in the draft, a missed `parent`
tuple fails closed, because non-top-level pages deliberately carry no `space` tuple.

## Defects

- **D1 (major) R-J10 / row J27 / draft `project.can_see_project`.** S16's passage ends "This is a
  known bug." (JRACLOUD-71397). The doc presents the space-name leak as semantics and J27
  expects ALLOW. Fix: relabel R-J10 as documented bug behaviour; drop J27 or mark it
  bug-compatibility, and drop or flag the `issue_dependent_browse` arm. J29 (cannot view the
  issues) stands.
- **D2 (major) § 5.3 is empty.** The "Draft `confluence.fga`" block contains only `model`. The
  Confluence draft that § 4's probe, § 5.1's trap, § 6.4's runs and § 4's labels all rest on
  exists only in `%TEMP%/tk311-draft/confluence.fga` (READ: 66 lines, parses, graph-refused).
  § 6.4's "the tuples and rows above are the whole input" is false until it is pasted in.
- **D3 (minor) R-J11 citation.** "ensures only users who are assigned to this security level may
  view the issue" is not on the S12 (11.3) URL; cite the page it came from or drop it (the rule
  stands on S18 and S11).
- **D4 (minor) J16/J17** do not exercise R-J16: ST1 has no link to I3; they test the copy
  convention. Relabel.
- **D5 (minor) Open call 2 / § 5.2** state only one direction of failure; see § 4 (both forms fail
  open on a missed restrict op; the marker form fails closed only on creation).
- **D6 (minor, labels)** Under-claims: R-C9, R-C20, R-J12, C9, C19, C35 have DOC support the doc
  labels REASONED; Q-C1 is weaker than stated (S1 "(unless there are further restrictions on the
  child pages)"). Overreach: R-C5 "assigned to users" (S5 confirms groups and user classes);
  S3 permission name "Manage user access to content" not confirmed verbatim.
- **D7 (observation, no row)** Draft `space.public_view` has no `can_use` term, against S10
  "Guests can't use Confluence at all without space access"; C32 is non-discriminating because
  of it. The fixture mixes DC view-only restrictions with Cloud roles/guests (§ 2 note).
- **D8 (instrument)** `scen.py::run` exits 0 with mismatches; a test built on it must assert.

## Verdict

**SOUND-WITH-FIXES.** Citations are accurate where marked DOC (one misattributed quote, D3);
the scenario expectations follow from the documentation except J27, which pins a documented bug
(D1); the evidence re-runs exactly as reported; three own sabotages turn rows red; but § 5.3's
missing Confluence draft (D2) must be restored before the doc can be the tracked home of the
work. Counts: 19 URLs re-fetched (16+ source keys), 55 rows reasoned (82 mechanically matched to
the script), 3 own sabotages + 1 encoding probe.

Restore status: no repo file other than this one was edited; all probes ran in
`%TEMP%/tk311-verify/` on copies.
