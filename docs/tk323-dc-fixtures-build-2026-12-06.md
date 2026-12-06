# TK-323 build plan: the Atlassian fixtures switch from Cloud-shaped to Data Center semantics (2026-12-06)

FROZEN 2026-12-06 (session 2026-12-05c): below, the doc as it stood

**Correction 2026-12-06 (builder, fix round 1):** the plan is built; see the "Build record" section. Fix round 1 (verifier findings B1, N1-N4, N6) is applied and listed at the end of the build record.

**Status: ACTIVE-PLAN** (docs/README.md §3), for `TK-323`; freeze when TK-323 closes. Written by the
planner agent of session 2026-12-05c (claude-opus-5-5), read-only on the repo except this file.
Corrections are appended dated at the top. (Status as of 2026-12-06: BUILT, see the correction below and "Build record".)

**Provenance legend.** **READ** = first-hand, read or run by the planner this session in the named
file or command. **REASONED** = the planner's inference. **UNVERIFIED** = not checked. Source labels
for a rule: **DOCUMENTED** (an Atlassian DC doc or KB sentence), **BUG-REPORT** (a JRASERVER /
CONFSERVER issue), **REASONED** (no sentence; inferred), **UNCERTAIN** (sources conflict or are
missing; the research doc's "Still uncertain" list). Every source quote below is taken from the
appendix "First-hand re-fetch" of `docs/tk323-dc-permission-research-2026-12-06.md`, which is
WebFetch tool output re-fetched by a reader agent (claude-sonnet-5-5), NOT browser-verified and NOT
re-fetched by this planner: so each DOCUMENTED / BUG-REPORT label here means "documented per the
re-fetch appendix" (UNVERIFIED by the planner).

**Brief.** DEC-31 (model Data Center) and DEC-32 (build intended DC behaviour, not bug-for-bug; note
deviations with the JRASERVER / CONFSERVER link in a comment). The build brief is the research
doc's "Fixture-relevant decisions" list (items 1-10); its "Still uncertain" list stays labelled
UNCERTAIN in the fixture comments. Owner words on TK-323's log (2026-12-06): logged-in-anyone is a
principal distinct from fully unauthenticated; pin BOTH directions with world rows (a grant to
unauthenticated also covers authenticated users; not the reverse); AD with nested groups used in
page restrictions; recent DC; anonymous off by default but supported per space; archiving supported.

**Owner questions open, defaults used (the task's instruction; the planner did not decide them):**
- `ASK-15` (archiving): model Confluence **space** archiving only (documented DC behaviour); page
  archiving is noted in a comment as unsourced on DC (the DC page is a 404; Cloud-only docs).
- `ASK-16` (super-user edit): members of `confluence-administrators` get **no** edit via the group
  (inspect-permissions; CONFSERVER-10214); row C35 keeps `False`.

## 0. What the planner measured (READ, 2026-12-06, session 2026-12-05c)

Throwaway files (gitignored; the result is copied here, which is the tracked home):
`.scratch/2026-12-05c/tk323-planner/confluence_dc.fga`, `jira_dc.fga` (the drafts of §3, byte for
byte), `check_plan.py` (builds the DC worlds from `tests/atlassian_worlds.py` by the deltas of §3.3 and
§3.5, then compares every planned row to the backends), run with
`PYTHONPATH="$PWD;$PWD/src" <env>/python.exe .scratch/2026-12-05c/tk323-planner/check_plan.py`, rc=0,
log `run2.log`. Expected values were written into `check_plan.py` from the sources in §2 BEFORE the
run; the run is an instrument check of the drafts, not the source of any expected value.

- Both drafts parse in the product parser (`src/zanzibar/schema/parser.py::parse_schema_ast`) AND the
  oracle's (`tests/oracle.py::parse_schema_ast`): no ASK-1 dangling reference, no TK106/TK108
  tupleset refusal (every `from` walks `organization` / `home_space` / `space` / `project` /
  `security_level` / `scheme` / `parent`, each a direct-only tupleset), no unparenthesised `but not`.
- `parse_openfga_schema(confluence_dc.fga)` still raises `CyclicDerivedDependency` naming
  `[('page', 'can_view')]`: the positive refusal pin (`tests/test_tk311_atlassian_fixtures.py::
  test_confluence_graph_refusal_is_a_positive_pin`, `tests/fga_graph_refused.py::GRAPH_REFUSED`) stays
  correct unchanged.
- `parse_openfga_schema(jira_dc.fga)` compiles for the graph; `('ticket','can_view')` and
  `('ticket','can_edit')` are derived families. So Jira stays 4-way (graph is a backend).
- Every planned row (§3.4, §3.6) equals the oracle, `set:py`, `set:roaring` and (Jira) the graph:
  `MISMATCHES 0`; Confluence world 123 tuples, 53 rows, all run; Jira world 91 tuples, 45 rows, 44 run
  (J27 excluded). (Flags in that run had J43 as DOC; this plan files J43 as REASONED, §3.6; the answer
  is the same.)
- `w4_fragment_report`: **confluence moves** from failing `['computedOnlyOperands', 'computedOrDirect']`
  to failing `['computedOnlyOperands', 'computedOrDirect', 'twoStrata']` (schema-only and with the
  world). Cause, READ by a probe (`w4probe.py`): the new `page.can_add_restrictions` /
  `can_remove_restrictions` read `can_edit` (a third stratum above `can_view`); dropping `can_edit`
  from both restores the old pair. The `can_edit` arm is the sourced DC rule ("You need edit access to
  the page plus 'Restrict' or 'Admin' permission in the space", page-restrictions-139414), so the pin
  `test_w4_fragment_report_for_both_fixtures` changes deliberately (§3.7). Jira unchanged (all three).
- Sabotage pre-run (READ, `sab/run.log`): with `logged_in_via_anonymous` given back the site switch
  (Cloud shape), exactly C45 goes red on all three backends; with Jira's `but not archived` dropped,
  exactly J45 goes red on all four. §5 turns this into the build's sabotage.

## 1. Scope

In: research "Fixture-relevant decisions" items 1-7 and 10 for Confluence; items 8 (all but the
out-of-scheme level) and 9 (issue archiving) for Jira; both owner directions for the anonymous /
logged-in principals. DEFERRED, each with its reason in §2: CONFANCESTORS missing-record marker
(C11), write-admission refusals (C10 view-restricted + edit-open, C13 anonymous on Admin/Restrict),
the out-of-scheme security level (J7), custom-field holders (J9), Jira project archiving (J10
project half), the J3 project-name leak (J27), page archiving (ASK-15), comments / attachments (C17),
personal spaces (C20), list-surface quirks (C3 page tree, J2 search).

## 2. DC delta table

Labels as in the legend. "Re-fetch" = the appendix "First-hand re-fetch" of
`docs/tk323-dc-permission-research-2026-12-06.md`, row named. Row ids: `C*` / `J*` in
`tests/atlassian_worlds.py`.

| # | rule | TK-311 (Cloud-shaped) | TK-323 (DC) | source (re-fetch row) | label | rows |
|---|---|---|---|---|---|---|
| D1 | super-user = membership of the group `confluence-administrators` (nested groups allowed) | `organization.admin: [user]` | `organization.admin: [user, group#member]`; world: group `confluence-administrators` holds `admin`, group `ops` nested in it, `oli` in `ops` | KB confluence-admin-permission-levels-explained ("can also see the content of all pages and spaces"); KB unable-to-access-any-restricted-pages-as-administrator ("it must have this exact name"); conf102 managing-nested-groups (C1, C19) | DOCUMENTED. Deviation note: the group NAME is hardcoded (CONFSERVER-4616, CONFSERVER-9382); the fixture models it as a relation the app writes from that one group | C34 kept, C44 new |
| D2 | System Administrator / Confluence Administrator global permission outside the group: no content access; may REMOVE restrictions without gaining view | not modelled | `organization.sysadmin: [user, group#member]`, read only by `space.can_remove_any_restrictions` | KB levels-explained ("neither standalone permission alone grants this"); page-restrictions-139414 (System Administrator holders "can remove restrictions from pages, even if the page restriction prevents them from viewing the page") (C1, C4) | DOCUMENTED | C42, C43 new |
| D3 | super-user does NOT edit via the group | no edit arm | unchanged (no `super_admin` arm on edit) | conf715 inspect-permissions ("While they can't edit existing pages ..."); CONFSERVER-10214 (C2) | DOCUMENTED + BUG-REPORT; UNCERTAIN on an unrestricted page (old sources; ASK-16 default) | C35 kept |
| D4 | no guests on DC | `organization.guest`, `can_use: member or guest` | `can_use: member`; `guest` deleted; world tuples of `gus` deleted | re-fetch C14: OPINION-ONLY (absence claim) | REASONED | C31, C32 RETIRED (ids never reused) |
| D5 | raw additive space permissions replace the four Cloud roles; Admin is not a View grant | `admin_role / manager_role / collaborator_role / viewer_role`, `role_view` includes `admin_role` | `perm_view`, `perm_add_page`, `perm_add_blog`, `perm_add_restrictions`, `perm_delete_restrictions`, `perm_admin` (each `[user, group#member, organization#member]`); `granted_view: perm_view and can_use from organization` | space-permissions-overview-139521 ("Space permissions are additive."); Admin-not-View NOT-FOUND as a sentence (C15) | DOCUMENTED; Admin-not-View REASONED | C48 new (REASONED); C12, C13, C21, C22 kept (dave gets view + add page + admin) |
| D6 | page edit needs Add page | `(admin_role or manager_role or collaborator_role) and can_use` | `can_edit_pages: perm_add_page and can_use from organization` | space-permissions-overview-139521 ("Add page gives you permission to create new pages and edit existing pages in this space") (C9) | DOCUMENTED | C15, C17, C18, C20, C23 kept |
| D7 | blog edit needs Add blog, not Add page | `blogpost.can_edit` reads `can_edit_pages` | `space.can_edit_blogs: perm_add_blog and can_use from organization`; `blogpost.can_edit` reads it | space-permissions-overview-139521 ("Add blog gives you permission to create new blog posts and edit existing blog posts in this space") (C16) | DOCUMENTED | C51, C52 new |
| D8 | restriction management: ADD = page edit + (Add restrictions or Admin); REMOVE = page edit + (Delete restrictions or Admin), or Space Admin / System Administrator without view | `space.can_manage_restrictions: (admin_role or manager_role) and can_use` | §3.1 `space.can_add_restrictions`, `can_delete_restrictions`, `can_remove_any_restrictions`; `page.can_add_restrictions`, `can_remove_restrictions`, `can_manage_restrictions` = either | page-restrictions-139414 ("You need edit access to the page plus 'Restrict' or 'Admin' permission in the space."); space-permissions-overview-139521 ("Delete restrictions gives you permission to remove restrictions from any page or blog post."); conf715 ("Applying a page restriction is considered editing the page, so both permissions are required."); permissions-and-restrictions-139557 (space admin "can see a list of restricted pages in the space and remove the restrictions") (C4, C5) | DOCUMENTED; the Space Admin arm's `can_use` gate REASONED | C13 kept, C43, C54, C55 new |
| D9 | anonymous view = site "Anonymous: Can use" AND the space's anonymous grant; a space's anonymous grant reaches EVERY Can-use user even with the site switch off; a grant to logged-in users never reaches anonymous | `public_view: anonymous_open and anonymous_enabled from organization and can_use_or_anonymous from organization` (logged-in path needed the site switch) | `anonymous_view: anonymous_open and anonymous_enabled from organization and anonymous_visitor from organization`; `logged_in_via_anonymous: anonymous_open and can_use from organization`; `can_use_or_anonymous` and `public_view` deleted | assign-space-permissions-139460 ("allowing anonymous access in a space will allow all logged in users to see that space, even if your site is not Public."); conf100 setting-up-public-access ("Any spaces that grant permissions to anonymous users will still be available to all logged in users."; "Space administrators must grant anonymous users permissions on a space by space basis."); conf715 ("Logged in users can't have fewer permissions than anonymous users.") (C12) | DOCUMENTED; UNCERTAIN for the site-switch-OFF case: CONFSERVER-28946 was filed and Fixed (7.4.10 / 7.12.3 / 7.13.0) as a bug while the docs still state the widening | C27-C30, C41 kept; C45 (switch off, UNCERTAIN), C46 (forward), C47 (reverse) new |
| D10 | restriction modes: the DC UI offers none / edit-restricted / view+edit-restricted; "view restricted, edit open" is not offered | marker form allows it | unchanged schema; a comment states the unreachable state | page-restrictions-139414 ("limit only who can 'Edit', or who can 'View and / or Edit'") (C10) | DOCUMENTED (options); the absence is OPINION-ONLY | none; write-admission refusal DEFERRED (app side, not fga) |
| D11 | anonymous never holds Space Admin / Restrict / Delete Own | n/a | structural: no `anonymous` type on any `perm_*` | conf715 ("some permissions, such as Space Admin, and Restrict are never available to anonymous users.") (C13) | DOCUMENTED | none (an admission-refusal test is optional, §3.7) |
| D12 | nested AD groups in page restrictions | `group#member` already recursive | unchanged schema; world gains `legal-emea` nested in `legal`, `lena` in it, `legal` granted `perm_view` on S | conf102 managing-nested-groups ("... or if they belong to any of its sub-groups") (C19); owner 2026-12-06 (AD, nested groups used in pages) | DOCUMENTED | C49, C50 new |
| D13 | space archiving: archived spaces stay viewable and editable under normal space permissions (search exclusion is a search-surface matter) | not modelled | `space.archived: [user:*]`, a marker NO permission reads; space T archived in the world | archive-a-space-284368719 ("You can edit the content as usual, as determined by the space permissions.") (re-fetch "Archived Confluence SPACES") | DOCUMENTED; page archiving UNCERTAIN (unsourced on DC; ASK-15 default: not modelled) | C36 kept (now on archived T), C53 new |
| D14 | CONFANCESTORS fail-closed on a missing ancestor record | n/a | DEFERRED: an operational data-state of DC's materialised closure, not a permission rule; the fixture reads the live `parent` edge | CONFSERVER-25189 (C11) | BUG-REPORT | none |
| D15 | super-user cannot list restricted pages in the page tree | n/a | non-goal comment (list surface) | CONFSERVER-23075 (C3) | BUG-REPORT | none |
| JD1 | anonymous + level granted to Anyone: check allows, Jira search hides | J18 True | unchanged; comment in `jira.fga` and the world header | JRASERVER-38511 (J2) | BUG-REPORT (deviation noted, not modelled, DEC-32) | J18, J21 kept |
| JD2 | a grant to Anyone covers logged-in users too; a grant to logged-in users never reaches anonymous | J19 (zed, unlicensed), J26 (reverse) | unchanged schema; new row for a LICENSED user on the Anyone project | managing-project-permissions ("The Anyone group to allow anonymous access."); owner rule 2026-12-06 on TK-323 (J5: "Any logged in user" NOT-FOUND in DC docs, COMMUNITY) | REASONED | J26 kept (reverse), J43 new (forward) |
| JD3 | archived issue: read-only; reachable by direct link | not modelled | `ticket.archived: [user:*, anonymous:*]`; `can_edit: (can_view and edit_grantee) but not archived`; `can_view` unchanged | adminjiraserver archiving-an-issue-968669980 ("read-only and accessible only with a direct link, mentions..."; "To browse archived issues, you must be a Jira administrator or have the Browse Archive permission.") (J10) | DOCUMENTED for read-only; who may open it by link is UNCERTAIN (community: plain Browse suffices; "Browse Archive" gates the archive browser, a search surface) | J44 (REASONED), J45 new |
| JD4 | issue whose level is outside the project's issue-security scheme is visible to nobody | n/a | DEFERRED: needs an OBJECT-equality join (the ticket's level's scheme == the project's scheme), which this DSL cannot state; the app should refuse the write instead | KB issue-cannot-be-viewed-and-permission-violation-error-is-thrown (J7) | DOCUMENTED | none |
| JD5 | nested groups do not aggregate across directories | n/a | comment only: the owner runs AD (one directory assumed) | JRASERVER-79262 (J8) | BUG-REPORT ("intentional design") | none |
| JD6 | user / group custom-field holders | n/a | DEFERRED: width, not new semantics | configuring-issue-level-security-938847117 (J1 level holders) | DOCUMENTED | none |
| JD7 | Browse to reporter / assignee exposes the project name to all users | J27 BUG, excluded | unchanged (excluded); the comment's citation moves from JRACLOUD-71397 to the DC KB, which calls it an effect, not a bug | KB allow-assignees-to-browse-issues-without-exposing-project-info-in-jira-data-center (J3) | DOCUMENTED effect, treated as unintended (open call 2) | J27 stays excluded |
| JD8 | Browse AND level; sub-tasks inherit the level | as TK-311 | unchanged; basis now KB-backed | KB jira-permissions-general-overview ("within the bounds of the project's permissions"); configuring-issue-level-security ("Sub-tasks will also inherit the security level of their parent issue.") (J1, J6) | DOCUMENTED | J10-J17 kept |
| JD9 | Jira project archiving ("can't be viewed by anyone") | n/a | DEFERRED: conflicts with "issues reachable by direct link" on the same page, and the fixture has no project-level read besides `viewer`, which every issue read goes through | archiving-a-project-998872297 (J10) | UNCERTAIN | none |

## 3. Edit list, per file

### 3.1 `tests/fga_schemas/confluence.fga` (whole-file replacement; 106 lines)

Write it byte for byte as below (LF endings; sha256 of the planner's copy
`65da13af31dcd8dfb0dc968075ecb44230e57b2403df9eacf5b7dd4fe10b2b40`, file
`.scratch/2026-12-05c/tk323-planner/confluence_dc_final.fga`). READ: parses in both parsers, still
graph-refused naming `('page', 'can_view')`. Comments must stand on their own line: a trailing
`# ...` after a `define` is refused by both parsers (READ, `comment_probe.py`: product `SchemaError
... a comment must be on its own line`, oracle `ValueError ... trailing tokens`).

Relation-level edits against the TK-311 file (11): `organization` drops `guest` and
`can_use_or_anonymous`, `can_use` becomes `member`, `admin` admits `group#member`, `sysadmin` is new;
`space` drops the four `*_role` relations, `role_view`, `public_view` and the old
`can_manage_restrictions`, and gains the six `perm_*`, `archived`, `granted_view`,
`anonymous_view`, `logged_in_via_anonymous`, `can_edit_blogs`, `can_add_restrictions`,
`can_delete_restrictions`, `can_remove_any_restrictions`, with `can_view_pages` / `can_edit_pages`
redefined; `page` gains `can_add_restrictions`, `can_remove_restrictions` and redefines
`can_manage_restrictions`; `blogpost.can_edit` reads `can_edit_blogs`; comments added.

```
model
  schema 1.1

# Confluence DATA CENTER (DEC-31; DEC-32: intended DC behaviour, deviations noted with the issue key).
# Rules and sources: docs/tk323-dc-fixtures-build-2026-12-06.md section 2 (rows D1-D15).

type user

type anonymous

# Directory groups (one AD directory with nested groups, owner 2026-12-06).
type group
  relations
    define member: [user, group#member]

# The Confluence site. "organization" is kept from the old fixture's name.
# member = global "Can use" (a licensed, logged-in user). DC has no guests (D4).
# admin = members of the group confluence-administrators: view every page, restricted or not,
#   but no edit by virtue of the group (D1, D3; CONFSERVER-10214; ASK-16 default). The group NAME
#   is hardcoded in DC (CONFSERVER-4616, CONFSERVER-9382): the app writes only that group here.
# sysadmin = System Administrator / Confluence Administrator global permission outside that
#   group: no content access, may remove page restrictions (D2).
# anonymous_enabled = site "Anonymous: Can use". Only the anonymous path reads it (D9); a user:*
#   tuple here is inert.
type organization
  relations
    define member: [user, group#member]
    define can_use: member
    define anonymous_visitor: [anonymous:*]
    define admin: [user, group#member]
    define sysadmin: [user, group#member]
    define anonymous_enabled: [user:*, anonymous:*]
    define can_create_page: member
    define can_create_project: member

# DC space permissions are raw and additive (D5); Admin is not a View grant (REASONED: no
# sentence either way). No perm_* admits anonymous: anonymous never holds Admin / Restrict (D11).
# anonymous_open = the space's anonymous View grant. It also opens the space to EVERY Can-use
#   user, even with the site switch off (D9; documented in assign-space-permissions). UNCERTAIN:
#   CONFSERVER-28946 was fixed as a bug in 7.4.10 / 7.12.3 / 7.13.0 while the docs still state it.
# archived = space archiving (ASK-15 default): no permission reads it; archived content stays
#   viewable and editable under the space permissions (D13). Page archiving is not modelled:
#   unsourced on DC (Cloud-only docs).
type space
  relations
    define organization: [organization]
    define perm_view: [user, group#member, organization#member]
    define perm_add_page: [user, group#member, organization#member]
    define perm_add_blog: [user, group#member, organization#member]
    define perm_add_restrictions: [user, group#member, organization#member]
    define perm_delete_restrictions: [user, group#member, organization#member]
    define perm_admin: [user, group#member, organization#member]
    define anonymous_open: [user:*, anonymous:*]
    define archived: [user:*]
    define granted_view: perm_view and can_use from organization
    define anonymous_view: anonymous_open and anonymous_enabled from organization and anonymous_visitor from organization
    define logged_in_via_anonymous: anonymous_open and can_use from organization
    define super_admin: admin from organization
    define can_view_pages: granted_view or anonymous_view or logged_in_via_anonymous or super_admin
    define can_edit_pages: perm_add_page and can_use from organization
    define can_edit_blogs: perm_add_blog and can_use from organization
    define can_add_restrictions: (perm_add_restrictions or perm_admin) and can_use from organization
    define can_delete_restrictions: (perm_delete_restrictions or perm_admin) and can_use from organization
    define can_remove_any_restrictions: (perm_admin and can_use from organization) or sysadmin from organization

# Marker form: view_open / edit_open are written on every page whose view / edit is NOT
# restricted, and deleted when a restriction is applied (atomically with the list writes).
# The DC UI offers none / edit-restricted / view+edit-restricted only: a page with view_open
# absent and edit_open present is not reachable through the UI (D10; the app refuses it).
# View restrictions inherit down `parent`, edit restrictions do not. DC evaluates inheritance
# against its CONFANCESTORS table (CONFSERVER-25189); not modelled (D14). Super-users do not see
# restricted pages in the page tree (CONFSERVER-23075): a list surface, not modelled (D15).
# Adding or removing a restriction counts as editing the page; a space admin or a sysadmin may
# remove restrictions from a page they cannot view (D8).
type page
  relations
    define space: [space]
    define parent: [page]
    define home_space: [space]
    define owner: [user]
    define view_open: [user:*, anonymous:*]
    define edit_open: [user:*, anonymous:*]
    define restricted_viewer: [user, group#member]
    define restricted_editor: [user, group#member]
    define view_listed: restricted_viewer or restricted_editor
    define view_ok: view_open or view_listed
    define edit_ok: edit_open or restricted_editor
    define can_view: ((can_view from parent or can_view_pages from space) and view_ok) or super_admin from home_space
    define can_edit: can_view and can_edit_pages from home_space and edit_ok
    define can_add_restrictions: can_edit and can_add_restrictions from home_space
    define can_remove_restrictions: (can_edit and can_delete_restrictions from home_space) or can_remove_any_restrictions from home_space
    define can_manage_restrictions: can_add_restrictions or can_remove_restrictions

# Blog posts have no parent; editing needs the space's Add blog permission, not Add page (D7).
type blogpost
  relations
    define space: [space]
    define view_open: [user:*, anonymous:*]
    define edit_open: [user:*, anonymous:*]
    define restricted_viewer: [user, group#member]
    define restricted_editor: [user, group#member]
    define view_listed: restricted_viewer or restricted_editor
    define view_ok: view_open or view_listed
    define edit_ok: edit_open or restricted_editor
    define can_view: (can_view_pages from space and view_ok) or super_admin from space
    define can_edit: can_view and can_edit_blogs from space and edit_ok
```

### 3.2 `tests/fga_schemas/jira.fga` (3 edits: header comment, `ticket.archived`, `ticket.can_edit`; plus one comment block)

sha256 of the planner's copy `b7400d6d94f44871354424516c2780c4720252d6cc98cb70eb0622b21d408236`
(`.scratch/2026-12-05c/tk323-planner/jira_dc_final.fga`). READ: parses in both parsers, compiles for
the graph, `('ticket','can_edit')` is a derived family. Diff against the tracked file:

```
3a4,10
> # Jira DATA CENTER (DEC-31; DEC-32: intended DC behaviour, deviations noted with the issue key).
> # Rules and sources: docs/tk323-dc-fixtures-build-2026-12-06.md section 2 (rows JD1-JD9).
> # Deviations NOT modelled: anonymous + a level granted to Anyone is visible by URL (this CHECK)
> # but absent from Jira search (JRASERVER-38511); nested groups do not aggregate across user
> # directories (JRASERVER-79262; one AD directory assumed); a level outside the project's issue
> # security scheme hides the issue from everyone (KB permission-violation; not expressible here,
> # the app refuses that write); user / group custom-field holders are not modelled.
63a71,74
> # archived = Jira DC issue archiving: an archived issue is read-only and reachable by direct
> # link (archiving-an-issue). Who may open it by link is UNCERTAIN (community: plain Browse;
> # Browse Archive gates the archive browser, a search surface), so can_view ignores it.
> # Project archiving is not modelled (its doc conflicts with direct-link access).
71a83
>     define archived: [user:*, anonymous:*]
79c91
<     define can_edit: can_view and edit_grantee
---
>     define can_edit: (can_view and edit_grantee) but not archived
```

### 3.3 `tests/atlassian_worlds.py::CONFLUENCE_WORLD` (tuple deltas)

Removed (2): `('...', 'user', 'gus', 'guest', 'organization', 'org1')`,
`('...', 'user', 'gus', 'viewer_role', 'space', 'S')` (D4).

Rewritten in place (6 tuples become 9; same subjects, DC permission names, D5):

| TK-311 tuple | DC tuples |
|---|---|
| `('member','group','eng','viewer_role','space','S')` | `('member','group','eng','perm_view','space','S')` |
| `('...','user','carol','collaborator_role','space','S')` | `carol perm_view S`, `carol perm_add_page S` |
| `('...','user','dave','admin_role','space','S')` | `dave perm_view S`, `dave perm_add_page S`, `dave perm_admin S` (a realistic space admin, so C12 / C13 / C21 / C22 keep testing what they tested) |
| `('...','user','frank','viewer_role','space','S')` | `frank perm_view S` |
| `('member','group','eng','viewer_role','space','P')` | `('member','group','eng','perm_view','space','P')` |
| `('member','organization','org1','viewer_role','space','T')` | `('member','organization','org1','perm_view','space','T')` |

Added (26), in this order at the end of the list (any order is fine for the backends; keep it
stable for readability):

```
('...', 'user', '*', 'archived', 'space', 'T'),                              # D13
('...', 'user', 'gina', 'perm_add_page', 'space', 'T'),                      # D13, C53
('...', 'user', 'sid', 'member', 'organization', 'org1'),                    # D2
('...', 'user', 'sid', 'sysadmin', 'organization', 'org1'),
('...', 'user', 'sid', 'perm_view', 'space', 'S'),                           # so C42 tests the bypass, not a missing View
('member', 'group', 'confluence-administrators', 'admin', 'organization', 'org1'),   # D1
('member', 'group', 'ops', 'member', 'group', 'confluence-administrators'),
('...', 'user', 'oli', 'member', 'group', 'ops'),
('...', 'user', 'oli', 'member', 'organization', 'org1'),
('...', 'user', 'ola', 'member', 'organization', 'org2'),                    # D9, C45
('...', 'user', 'adm', 'member', 'organization', 'org1'),                    # D5, C48
('...', 'user', 'adm', 'perm_admin', 'space', 'S'),
('member', 'group', 'legal-emea', 'member', 'group', 'legal'),               # D12
('...', 'user', 'lena', 'member', 'group', 'legal-emea'),
('...', 'user', 'lena', 'member', 'organization', 'org1'),
('member', 'group', 'legal', 'perm_view', 'space', 'S'),
('...', 'user', 'alice', 'perm_add_blog', 'space', 'S'),                     # D7
('...', 'space', 'S', 'space', 'blogpost', 'BL2'),
('...', 'user', '*', 'view_open', 'blogpost', 'BL2'),
('...', 'anonymous', '*', 'view_open', 'blogpost', 'BL2'),
('...', 'user', '*', 'edit_open', 'blogpost', 'BL2'),
('...', 'anonymous', '*', 'edit_open', 'blogpost', 'BL2'),
('...', 'user', 'rhea', 'member', 'organization', 'org1'),                   # D8
('...', 'user', 'rhea', 'perm_view', 'space', 'S'),
('...', 'user', 'rhea', 'perm_add_page', 'space', 'S'),
('...', 'user', 'rhea', 'perm_add_restrictions', 'space', 'S'),
```

(96 - 2 removed + 3 from the rewrite + 26 added = 123
tuples: READ, `check_plan.py`.) `sam admin org1` stays a direct user tuple (C34, C35 unchanged). The
three tuples `test_lookup_oracle_atlassian_confluence_world` removes (`alice restricted_viewer C`,
`B parent C`, `user:* view_open A`) and `_CONFLUENCE_EXTRA` (`alice member org1`,
`tests/test_irrelevant_alternatives.py`) are all still in the world (READ). Identifiers with `-`
(`confluence-administrators`, `legal-emea`) pass write admission on the set engine (READ: the run
added them).

### 3.4 `tests/atlassian_worlds.py::CONFLUENCE_ROWS`

Every TK-311 row keeps its id, query and expected value EXCEPT C31 and C32, which are RETIRED
(deleted; their ids are never reused; the module docstring names them). Why each retirement is a
sourced spec change, not a test-passing edit: both rows assert Cloud guest access (R-C8), and DC
has no guest principal (D4); no backend answer was consulted to choose them. Re-cites, answers
unchanged: C3 / C25 / C37 / C41 (DC "Can use": KB understanding-permission-in-confluence), C12 /
C13 (D8, space admin removes without view), C15 / C17 / C18 / C20 / C22 / C23 (D6, Add page),
C27-C30 (D9), C34 (D1), C35 (D3, CONFSERVER-10214, ASK-16 default), C36 (D13: T is now archived and
C36 doubles as the "archived space stays viewable" pin). Flags unchanged (C3 could become DOC under
the DC Can use KB; left REASONED to keep the change set to what DC changes).

New rows (expected value, flag, source):

| id | query | expected | flag | source / why |
|---|---|---|---|---|
| C42 | `user sid can_view page B` | False | DOC | D2: sid holds `sysadmin` and space View, is not on B's list; "neither standalone permission alone grants this" (KB levels-explained) |
| C43 | `user sid can_manage_restrictions page B` | True | DOC | D2/D8: System Administrator "can remove restrictions from pages, even if the page restriction prevents them from viewing the page" (page-restrictions-139414) |
| C44 | `user oli can_view page C` | True | DOC | D1 + D12: oli is in `ops`, nested in `confluence-administrators`; members "can view all pages, including restricted pages" (conf715) |
| C45 | `user ola can_view page Q1` | True | DOC (comment: UNCERTAIN, CONFSERVER-28946) | D9 forward direction with the site switch OFF (org2): "even if your site is not Public" (assign-space-permissions-139460) |
| C46 | `user eve can_view page P1` | True | DOC | D9 forward direction, site switch on: eve has Can use and no grant in P; "Logged in users can't have fewer permissions than anonymous users." (conf715) |
| C47 | `anonymous visitor can_view page T1` | False | DOC | D9 reverse direction: T grants View to all Can-use users (`org1#member`), not to anonymous; anonymous needs a per-space anonymous grant ("Space administrators must grant anonymous users permissions on a space by space basis.", conf100) |
| C48 | `user adm can_view page A` | False | REASONED | D5: Admin without View; no sentence states it (re-fetch C15 NOT-FOUND); the inspector says an admin "could grant themselves" a missing permission |
| C49 | `user lena can_view page B` | True | DOC | D12: B lists group `legal`; lena is in `legal-emea`, nested in `legal`; lena holds View via `legal` |
| C50 | `user lena can_view page C` | False | DOC | R-C10: C's own list is {alice, bob} |
| C51 | `user alice can_edit blogpost BL2` | True | DOC | D7: alice holds Add blog (and View via eng); BL2 unrestricted |
| C52 | `user carol can_edit blogpost BL2` | False | DOC | D7: carol holds Add page, not Add blog |
| C53 | `user gina can_edit page T1` | True | DOC | D13: archived T; "You can edit the content as usual, as determined by the space permissions." |
| C54 | `user rhea can_manage_restrictions page A` | True | DOC | D8: rhea can edit A and holds Add restrictions |
| C55 | `user rhea can_manage_restrictions page B` | False | DOC | D8: rhea cannot edit B (not listed), and adding a restriction needs edit access |

Totals after the edit: 53 rows (41 - 2 + 14), REASONED `C3 C24 C25 C41 C48`, none BUG.

### 3.5 `tests/atlassian_worlds.py::JIRA_WORLD` (tuple deltas)

Added (3): `('...', 'project', 'PRJ', 'project', 'ticket', 'I12')`,
`('...', 'user', '*', 'archived', 'ticket', 'I12')`, `('...', 'anonymous', '*', 'archived', 'ticket', 'I12')`
(the `[user:*, anonymous:*]` marker convention of `has_level`). Nothing removed. `jira_slice()` and
`J_SLICE_OBJECTS` unchanged (I12 is not in the slice).

### 3.6 `tests/atlassian_worlds.py::JIRA_ROWS`

Every TK-311 row keeps its id, query, expected value and flag. J27 stays BUG (excluded); its
comment's source moves to the DC KB (JD7). J18's comment notes JRASERVER-38511 (JD1). New:

| id | query | expected | flag | source / why |
|---|---|---|---|---|
| J43 | `user nik can_view ticket I4` | True | REASONED | JD2 forward direction: PUB's scheme grants Browse to Anyone; nik is a licensed logged-in user. The DC doc names Anyone as "anonymous access"; that it includes logged-in users is the owner's stated rule (2026-12-06), not a quoted sentence |
| J44 | `user cat can_view ticket I12` | True | REASONED (comment: UNCERTAIN) | JD3: archived issues are "accessible only with a direct link"; that plain Browse suffices is community-sourced |
| J45 | `user cat can_edit ticket I12` | False | DOC | JD3: archived issues are "read-only" (archiving-an-issue-968669980); control: J8 (cat can_edit I1) stays True |

Totals: 45 rows, 44 run (J27 excluded), REASONED `J7 J19 J25 J33 J43 J44`. Reverse direction
(logged-in grant does not reach anonymous) is the existing J26.

### 3.7 Tests and other files

- `tests/atlassian_worlds.py` module docstring: the GENERATED line now says the TK-323 rows and
  tuples are derived from this doc §3.3-§3.6 (DEC-31/32), names C31 / C32 as retired, and keeps
  the flag legend. No generator script is needed for the delta (hand edit from this table).
- `tests/test_tk311_atlassian_fixtures.py`:
  * `test_confluence_row_counts`: `41` -> `53` (both), REASONED list -> `['C24', 'C25', 'C3', 'C41', 'C48']`.
  * `test_jira_row_counts`: `42` / `41` -> `45` / `44`; REASONED list -> `['J19', 'J25', 'J33', 'J43', 'J44', 'J7']`.
  * `test_w4_fragment_report_for_both_fixtures`: the Confluence expectation becomes
    `(False, ['computedOnlyOperands', 'computedOrDirect', 'twoStrata'])` (both asserts), docstring
    records the measurement and its cause (§0). A deliberate fixture-driven move, which that
    docstring already anticipates.
  * Module docstring and the REASONED-test docstrings: the REASONED id lists; J27's citation (DC KB);
    a line saying the fixtures are DC since TK-323. `test_row_comparison_reports_a_flipped_expectation`
    still flips C1 (unchanged row): no edit.
  * Optional, cheap (D11): one test that the oracle and the set engine refuse
    `('...', 'anonymous', '*', 'perm_admin', 'space', 'S')` at write admission. DEFERRED unless the
    builder has room; it pins a type restriction, not a DC rule the rows exercise.
- `tests/test_lookup_oracle.py::test_lookup_oracle_atlassian_confluence_world` docstring: "96 tuples;
  192 subjects x 174 objects" is stale; re-measure and date it, or drop the figures. No assertion
  changes. The tamper test's docstring quotes the subject `(admin,organization,org1)`; the subject
  still exists (sam's `admin` tuple), so the literal stays plausible; re-observe it if the
  sabotage is re-run.
- `tests/fga_graph_refused.py`, `tests/test_lookup_hypothesis.py::_GRAPH_ABSENT_CORPORA`,
  `tests/test_hypothesis.py::_atlassian_pools`, `tests/test_irrelevant_alternatives.py`,
  `tests/test_integration.py::test_integration_confluence_refused_by_graph`, `tests/test_schema.py`,
  `tests/test_compile_snapshot.py` registry branch: NO edit (the refusal stays, READ §0; the
  pools read the world list).
- `benchmarks/atlassian_scale_gen.py::_confluence` (the TK-314 generator; 3 lines become 6):
  `('member','group',g,'collaborator_role','space',S)` -> two tuples `perm_view` and `perm_add_page`;
  `('...','user',u,'admin_role','space',S)` -> three tuples `perm_view`, `perm_add_page`,
  `perm_admin`; `('member','organization',O,'viewer_role','space',S)` -> `perm_view`. The
  `Index.space_open` comment "viewer_role open to org" -> "perm_view open to org". The query
  builders (`confluence_queries::space_users`) keep their meaning: admins and collaborator groups
  still hold View.
- `tests/test_atlassian_scale_gen.py::test_every_index_field_a_query_class_reads_matches_the_emitted_tuples`
  (3 edits): `collaborator_role` -> `t[3] == 'perm_add_page' and t[1] == 'group'`; `admin_role` ->
  `t[3] == 'perm_admin'`; `viewer_role` -> `t[3] == 'perm_view' and t[1] == 'organization'`
  (subject-type filters are now needed because `perm_view` holds groups, users and the org).
- `benchmarks/atlassian_scale_bench.py` (the write cell `remove_space_role_group`, 1 edit):
  `'collaborator_role'` -> `'perm_view'` (removing a group's View is the one-tuple revocation that
  shrinks the closure). Not gate-covered (no test imports the bench); run its `--help` or a tiny
  cell by hand.
- `docs/tk311-atlassian-semantics-2026-12-05.md`: if still ACTIVE-PLAN, append a dated correction
  at the top pointing here ("Cloud-shaped rows R-C2 / R-C8 / C31 / C32 / role rules superseded by
  TK-323"); if FROZEN, no edit (this doc is the pointer).

## 4. Knock-on effects

- **Snapshot goldens.** `confluence.fga` has no golden (graph-refused; `tests/test_compile_snapshot.py::
  test_compiled_ruleset_matches_snapshot` asserts none exists): nothing to regenerate. `jira.fga`'s
  golden `tests/snapshots/compiled_ruleset/jira.fga.txt` WILL differ (new `archived` relation, new
  `can_edit` plan). Regenerate deliberately, once, and only it:
  `ZANZIBAR_UPDATE_SNAPSHOTS=1 <env>/python.exe -m pytest tests/test_compile_snapshot.py -k jira.fga -q`,
  then `git diff --stat tests/snapshots/` must list `compiled_ruleset/jira.fga.txt` alone, then the
  same module without the variable must pass. The regen is a sourced schema change (JD3), never a
  test-passing edit; say so in the commit message (REASONED: the golden changes; the content was
  not generated by the planner).
- **Refusal pins.** Unchanged and still true (READ §0): `GRAPH_REFUSED`,
  `test_confluence_graph_refusal_is_a_positive_pin` (`('page', 'can_view')` in the message),
  `test_integration_confluence_refused_by_graph`, `test_schema.py::test_graph_refused_fga_files_are_boolean_and_refused`,
  the conformance `test_graph_refused_fga_fixtures_are_excluded_by_a_pinned_refusal`,
  `_GRAPH_ABSENT_CORPORA`, the `gate.graph is None` asserts in `test_lookup_oracle.py`.
- **Glob consumers that score `jira.fga` (UNVERIFIED: the planner could not run them without
  editing the tracked fixture).** `tests/test_schema_shapes.py` (genswarm features,
  `KNOWN_SUBSUMED`, `test_masked_groups_are_really_masked`, the dead-weight pair test),
  `tests/test_star_admitting_intersection.py` (`CENSUS_EXEMPT` must still be needed),
  `tests/test_boolean_compile.py`, `formal/conformance/test_conformance_leaf_rules.py`,
  `formal/conformance/test_leaf_namespace_correspondence.py` (the `>= 1` leaf-layer TTU floor). The
  Jira change adds one `but not` over a direct marker, a shape `ticket.level_blocked` already has,
  so a move is unlikely (REASONED), but each module runs once after the edit, one per command. If
  one moves, the fix follows that register's own instructions, never a skip.
- **Scale generator (TK-314).** Edits in §3.7. `tests/test_atlassian_scale_gen.py` must be green
  whole (TK-323 acceptance). Tuple counts per seed change (collaborator groups and admins now emit
  2-3 tuples each), so the `tuples_sha` of a seed changes; no test pins a literal sha (READ:
  `test_same_seed_same_tuples_different_seed_differs` compares runs to each other). The TK-314
  results (`benchmarks/results/atlassian_scale_*.jsonl`, `docs/tk314-scale-results-2026-12-06.md`)
  describe the pre-TK-323 schema; they stay as evidence of that commit (open call 5).
- **Count floors.** The rows are parametrized test ids (`row x backend`). Removing C31 / C32 drops
  6 ids (`test_confluence_doc_rows[{oracle,set:py,set:roaring}-C31|C32]`); the new rows add
  13 DOC x 3 + 1 REASONED x 3 on Confluence and 1 DOC x 4 + 2 REASONED x 4 on Jira, net `+48` ids
  in `tests/test_tk311_atlassian_fixtures.py` (REASONED: `296` collected there on 2026-12-06, READ by
  `pytest tests/test_tk311_atlassian_fixtures.py -q --collect-only`, rc=0; so `344` expected). The
  `tests/` total rises, so `MIN_TESTS_ALL` (a `-ge` floor in `formal/verify.sh`) cannot go red; no
  floor is lowered. `formal/conformance/` is not touched by the rows (REASONED; re-measure). After
  the edit: `<env>/python.exe -m formal.conformance.doc_counts --generate` regenerates the
  `formal/FINAL_REVIEW.md` counts block and ratchets the floors up; both files join the commit.
- **Run time.** The Confluence ParityEngine whole-world test grows from 96 to 123 ops (was about
  20-25 s, TK-311 build doc); expect roughly 30-40 s (REASONED, not measured). The Confluence
  lookup-surface gate and the hypothesis pools grow with the world; Jira's slice is unchanged.
- **Gate and records.** Per CLAUDE.md: write the session records first, then every `verify.sh`
  phase, then commit; this is a fixture + test change, not an algorithm change (no fuzz sweep owed,
  REASONED).

## 5. Sabotage to run (docs/sabotage-procedure.md)

One changed DC row, broken at the schema (the subject), with the instrument controlled by the
existing permanent `test_row_comparison_reports_a_flipped_expectation`:

- **S1 (the required one): row C45, D9.** In `tests/fga_schemas/confluence.fga` change
  `define logged_in_via_anonymous: anonymous_open and can_use from organization` to
  `define logged_in_via_anonymous: anonymous_open and anonymous_enabled from organization and can_use from organization`
  (the Cloud shape: the logged-in widening needs the site switch). Run
  `<env>/python.exe -m pytest tests/test_tk311_atlassian_fixtures.py -q -k "C45 or parity_engine_degrades"`.
  Expected red: `test_confluence_doc_rows[oracle-C45]`, `[set:py-C45]`, `[set:roaring-C45]` (READ:
  the planner's pre-run, `sab/run.log`, reddened exactly C45 on those three backends and no other
  row) and `test_confluence_parity_engine_degrades_to_three_way_and_agrees_on_every_row` (REASONED:
  its `mismatches` over all rows names C45), so `4 failed`. Restore from a saved copy, `cmp`
  identical, rerun green. Record the literal output in the test module docstring and the commit
  message.
- **S2 (cheap, recommended): row J45, JD3.** In `jira.fga` change
  `define can_edit: (can_view and edit_grantee) but not archived` back to
  `define can_edit: can_view and edit_grantee`; `-k J45` expected `4 failed`:
  `test_jira_doc_rows[{oracle,set:py,set:roaring,graph}-J45]` (READ in the pre-run). Do NOT run the
  snapshot test during it (the golden would also go red, which is a different instrument).
- **S3 (generator pin):** emit `collaborator_role` again in `_confluence` and expect
  `test_tuples_unique_and_admission_valid_on_the_set_engine[confluence-*]` red at admission (an
  undeclared relation) (REASONED, not pre-run).

## Open calls

1. **C45 / D9, site switch OFF.** Current DC docs say a space's anonymous grant opens it to every
   Can-use user even when the site is not public; CONFSERVER-28946 ("Anonymous space permission
   allows non-permissioned groups to access space") was closed Fixed in 7.4.10 / 7.12.3 / 7.13.0.
   Options: (a) model the documented widening (C45 True), cost: wrong if the fix removed it, one
   row and one arm to flip later; (b) model the bug-fix reading (widening only with the site switch
   on, i.e. keep the Cloud shape), cost: contradicts three current DC doc pages and the owner's
   "grant to unauthenticated also covers authenticated" rule. Recommendation: (a), comment
   UNCERTAIN with the issue key, settle by the owner's instance (Q-O8 below).
2. **J27 (project-name leak via reporter / assignee Browse).** The DC KB presents it as a
   documented effect, Cloud calls it a bug. Options: (a) keep excluded (flag BUG, no relation),
   cost: nothing now; (b) add `project.can_see_project` and run J27 as DOC, cost: a new relation and
   a Jira golden change for behaviour the KB gives a workaround for. Recommendation: (a): under
   DEC-32 it is an unintended side effect of an issue-level grant, not intended behaviour.
3. **C48 (Admin without View).** No sentence either way. Options: (a) ship it REASONED (one row,
   pins that `perm_admin` is not in `can_view_pages`), cost: a live differential may overturn it;
   (b) give every admin View in the world and drop the row, cost: the schema's Admin-not-View
   choice is then unpinned. Recommendation: (a).
4. **`sysadmin` restriction removal without a Can use gate.** Options: (a) ungated, like the
   existing `super_admin` arm; (b) `sysadmin and can_use`. No source either way; no row
   discriminates them (sid is a member). Recommendation: (a), noted REASONED in the schema comment.
5. **TK-314 benchmark numbers after the generator edit.** Options: (a) no re-run; the TK-314
   records stay evidence of the pre-TK-323 commit, and TK-323's acceptance asks only that the
   generator's smoke test is green; (b) re-run the Confluence ladder on the DC schema, cost: hours
   of machine time on a shared laptop. Recommendation: (a), with a dated line in this doc's close
   saying the numbers predate DC.
6. **Inert `user:*` on `organization.anonymous_enabled`.** Options: (a) keep the type and the world /
   generator tuples (inert, commented); (b) narrow to `[anonymous:*]` and drop the tuples in the
   world and the generator, cost: two more files touched for no semantic change. Recommendation: (a).
7. **Jira project archiving.** Options: (a) defer (doc conflict, no project-level read surface);
   (b) `is_archived: archived or archived from project` on tickets, read-only like issue
   archiving, cost: REASONED semantics plus a golden change. Recommendation: (a).
8. **Keep the relation name `organization.admin`** (rather than `superuser`). Renaming changes no
   answer but touches the world, the tamper docstring literal and every reader, for no
   semantic gain. Recommendation: keep, with the comment of §3.1.

## Owner questions

- `ASK-15` (archiving) and `ASK-16` (super-user edit): open; this plan uses their defaults (header).
- Q-O8 (research §6): on your DC version, can an ordinary Can-use user with no space grant open a
  space that has an anonymous grant while site-wide anonymous access is OFF? Settles open call 1.
- Q-O1: one AD directory with nested groups enabled, or several directories? (JRASERVER-79262 bites
  only with several.)
- Q-O6: can a user with plain Browse open an archived Jira issue by link (J44)?
- Q-O5: can a page carry a view restriction without an edit restriction through the REST API? (D10.)

## Rulings on the open calls (2026-12-06)

All PROVISIONAL, `ruled_by: claude-fable-5` (arbiter reader agent a3fc4d0eba9aecf31, read only this plan; sources taken as the plan labels them), recorded by the TK-323 lead (claude-code/claude-opus-5-5, session 2026-12-05c). Owner review pending.

1. C45 / site switch OFF: OWNER QUESTION (Q-O8); build default (a), C45 True, the documented widening; arm and row labelled UNCERTAIN with CONFSERVER-28946, kept a one-arm flip.
2. J27: (a) keep excluded; cite the DC KB.
3. C48: (a) ship as a REASONED row.
4. `sysadmin` removal: (a) ungated, matching `super_admin`; REASONED in the schema comment, no row.
5. TK-314 numbers: (a) no re-run; dated note that they predate the DC schema.
6. Inert `user:*` on `organization.anonymous_enabled`: (a) keep, comment saying no permission reads it through the logged-in path.
7. Jira project archiving: (a) defer, UNCERTAIN comment.
8. Keep the name `organization.admin`.

## Build record (2026-12-06, builder claude-sonnet-5-5)

Session 2026-12-05c. Provenance: READ = run or read first-hand by the builder. Nothing committed; `formal/verify.sh` NOT run (coordinator's gate).

**Landed (READ, `git status --short`).** `tests/fga_schemas/confluence.fga` and `jira.fga` = the planner's `*_final.fga` (sha256 matched the plan before copy), plus three comment-only additions (sysadmin removal arm ungated, REASONED, ruling 4; page archiving UNCERTAIN, ASK-15 default; Jira project archiving UNCERTAIN, ruling 7). `tests/atlassian_worlds.py`: world deltas of 3.3 and 3.5, rows C42-C55 and J43-J45, C31/C32 deleted (retired comment), docstring states DC, ASK-15 / ASK-16 defaults and the UNCERTAIN items; C45 comment cites CONFSERVER-28946 and Q-O8 (flag stays DOC per the plan's table, comment UNCERTAIN); J18 / J27 comments cite JRASERVER-38511 and the DC KB. `tests/test_tk311_atlassian_fixtures.py`: counts 53 / 45 / 44, REASONED lists, w4 pin for confluence now `[computedOnlyOperands, computedOrDirect, twoStrata]`, docstrings. `tests/test_lookup_oracle.py`: stale figures dropped from one docstring. `benchmarks/atlassian_scale_gen.py::_confluence`, `tests/test_atlassian_scale_gen.py` (3 filters), `benchmarks/atlassian_scale_bench.py` (`perm_view` in `remove_space_role_group`). `tests/snapshots/compiled_ruleset/jira.fga.txt` regenerated alone. `formal/FINAL_REVIEW.md` + `formal/verify.sh` by `doc_counts --generate` (MIN_TESTS_ALL 4329 -> 4377). `docs/tk314-scale-results-2026-12-06.md`: dated note that the numbers predate the DC schema (ruling 5).

**Behaviour changes and sources:** as the section 2 table (D1-D13, JD1-JD3), unchanged; no expectation was edited against a backend answer. Row C31/C32 retired (D4, no guests on DC).

**Snapshot (READ).** `test_compile_snapshot.py` red before (jira.fga drifted). The test's regeneration path only writes when the golden is ABSENT, so `jira.fga.txt` was deleted (that file only), then `ZANZIBAR_UPDATE_SNAPSHOTS=1 ... -k jira.fga` rc=0 (1 skipped = generated). `git diff --stat tests/snapshots/`: `jira.fga.txt | 3 +++`, three added lines only: two `Filter` for `archived` (user:*, anonymous:*) and one `Rule` for `archived`. Then the module without the variable: 17 passed rc=0. The `can_edit` change does not appear in the golden (it is a derived plan).

**Commands (READ, each once, fresh log, rc without pipe; env PYTHONPATH=.:src):** test_tk311_atlassian_fixtures.py 344 passed rc=0 (re-run after the sabotage text edits, 344 passed rc=0); test_atlassian_scale_gen.py 18 passed; test_schema_shapes.py 30; test_star_admitting_intersection.py 12; test_boolean_compile.py 43; test_integration.py 12; test_lookup_oracle.py 55; test_hypothesis.py -k "atlassian or jira or confluence" 2 passed (34 deselected); test_lookup_hypothesis.py 17; formal/conformance test_conformance_leaf_rules.py 79; test_leaf_namespace_correspondence.py 5; test_irrelevant_alternatives.py 4; test_schema.py 24; all rc=0. `doc_counts --generate` rc=0.

**Sabotage (READ).** S1: `logged_in_via_anonymous: anonymous_open and anonymous_enabled from organization and can_use from organization` -> `-k "C45 or parity_engine_degrades"` rc=1, `4 failed, 340 deselected`: `FAILED test_confluence_doc_rows[oracle-C45]`, `[set:py-C45]`, `[set:roaring-C45]`, `test_confluence_parity_engine_degrades_to_three_way_and_agrees_on_every_row`; `E AssertionError: C45 ('...', 'user', 'ola', 'can_view', 'page', 'Q1'): table says True, oracle says False`. Restored from a saved copy, `cmp` identical, `-k "C45 or J45 or parity_engine_degrades"` 8 passed rc=0, and `git diff` holds no sabotage line. S2: `can_edit: can_view and edit_grantee` -> `-k J45` rc=1, `4 failed`: `test_jira_doc_rows[{oracle,set:py,set:roaring,graph}-J45]`; restored, `cmp` identical. Literals are in the C45 / J45 comments in `tests/atlassian_worlds.py` and the module docstring of `tests/test_tk311_atlassian_fixtures.py`. S3 not run.

**Deviations from the plan.** (1) Snapshot regeneration needed deleting the golden (see above). (2) `docs/tk311-atlassian-semantics-2026-12-05.md` not edited (not checked whether ACTIVE or FROZEN; coordinator to decide). (3) The optional D11 admission test was not added. (4) The test's own failure text says to document a golden change in `docs/spec-deviations.md`; not done (the golden change is the sourced JD3 `archived` relation; coordinator to decide). (5) Benchmark bench file was not run (`--help` not tried; not gate-covered).

**Still uncertain (UNVERIFIED / labelled):** C45 (Q-O8), C48, J44, page archiving, super-user edit on an unrestricted page (ASK-16 default), sysadmin ungated removal. Fuzz sweep not owed (REASONED).

**Fix round 1 (2026-12-06).** B1: dated `docs/spec-deviations.md` entry for the regenerated `jira.fga.txt` golden (3 added lines, checked against `git diff tests/snapshots/`). N1: sabotage text moved out of the literal line in the `tests/test_tk311_atlassian_fixtures.py` docstring. N2: this correction. N3: `confluence.fga` organization comment reworded (comment only). N4: C45 keeps flag DOC (the flag vocabulary has no UNCERTAIN value and REASONED rows are pinned by list assertions); its comment now says DOC names the current DC doc while live behaviour is UNCERTAIN. N6: dated correction at the top of `docs/tk311-atlassian-semantics-2026-12-05.md`. No tuple or answer changed.

Two comment/doc-only nits were applied before the gate: the C45 comment in `tests/atlassian_worlds.py` now says "there is no UNCERTAIN flag value" (rewrapped), and the TK-323 supersession note moved to the top of § Corrections in `docs/tk311-atlassian-semantics-2026-12-05.md`.