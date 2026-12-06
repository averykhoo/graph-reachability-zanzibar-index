# TK-323 research: Confluence DC + Jira DC permission semantics vs the TK-311 fixtures (2026-12-06)

FROZEN 2026-12-06 (session 2026-12-05c): below, the doc as it stood

**Status: ACTIVE-PLAN** (docs/README.md §3), for `TK-323`; freeze when TK-323 closes. Moved from `.scratch/2026-12-05c/tk323-research/` on 2026-12-06 by the coordinator (session 2026-12-05c), byte for byte below the rule; the raw notes follow as an appendix.

**Provenance: UNVERIFIED as a whole.** Written by a read-only research subagent (claude-sonnet-5-5) from WebSearch/WebFetch; its quotes passed through the WebFetch summariser and were not re-read first-hand. Nothing here goes into a golden, a gate pin or a fixture until TK-323's builder re-fetches the source first-hand (DEC-32: build intended DC behaviour, note deviations with the Jira/Confluence issue link).

**Correction 2026-12-06 (coordinator, from a first-hand re-fetch by a reader agent, claude-sonnet-5-5; quotes are WebFetch tool output, not browser-verified):** every summary-table row was re-fetched; the result is the appendix "First-hand re-fetch" at the end, which supersedes the rows it names. Changes: C2/C35 super-user EDIT is CORRECTED: members of `confluence-administrators` view all pages but "can't edit existing pages" (inspect-permissions, CONFSERVER-10214), so no super-admin arm on edit; C12 is CONFIRMED from the current DC docs (a space anonymous grant opens the space to all logged-in users even on a non-public site; logged-in users never have fewer permissions than anonymous), and CONFSERVER-28946 is CORRECTED (filed and fixed as a bug, yet the docs still state the widening); C21 is CORRECTED (the doc names the Confluence Administrator global permission, not the group); native page archiving on Confluence DC is NOT-FOUND (only space archiving is documented); C6 intersection has no explicit sentence. Owner asked 2026-12-06: space vs page archiving; super-user edit on an unrestricted page.

---


Author: read-only research subagent (claude-sonnet-5-5), session 2026-12-05c. Repo untouched; only this directory written.
Method: WebSearch + WebFetch of Atlassian DC docs, KB, jira.atlassian.com bug pages. **Caveat on quotes:** WebFetch passes each page
through a small summariser; a quote below marked "(q)" was returned in quotation marks by the tool and is believed verbatim, but
was NOT re-read first-hand in a browser. Unmarked wording is paraphrase. Anything headed for a golden / gate pin must be
re-fetched first-hand by the verifier. Raw notes: `notes-c1.md` (same dir).

Labels: DOCUMENTED / BUG-REPORT / KB / COMMUNITY / INFERRED. Verdict vs fixture: MATCH / DIFFERS / UNMODELLED.
"HARDCODED" flags behaviour that looks built into the code and is only visible in KBs/bugs/inspector text.

## 1. Summary table

| # | Shape | DC behaviour (short) | Source kind | Fixture |
|---|---|---|---|---|
| C1 | Who bypasses page restrictions | ONLY members of the group literally named `confluence-administrators` (super-users). System Admin / Confluence Admin permission alone do NOT. HARDCODED name | KB + BUG-REPORT (CONFSERVER-4616/9382) | DIFFERS (fixture `organization.admin` is a generic user list; must be defined as that group, not a permission) |
| C2 | Super-user and EDIT of restricted pages | can view all, cannot edit restricted pages ("not a bug") | BUG-REPORT (CONFSERVER-10214) + inspector text | MATCH for restricted pages; DIFFERS-likely for unrestricted pages (C35, see detail) |
| C3 | Super-user in page tree / macros | restricted page not listed for super-user (page tree error) though direct view works; Won't Fix | BUG-REPORT (CONFSERVER-23075, 12280) | UNMODELLED (list/lookup surface) |
| C4 | Space admin vs restricted page | can remove restriction on a page they cannot view; does not gain view | DOCUMENTED | MATCH (C13) |
| C5 | Who may add/remove restrictions | separate space perms "Add restrictions"/"Delete restrictions"; Restrict also requires Add page; anonymous can never hold it; space Admin and System Admin can remove | DOCUMENTED + inspector (HARDCODED rules) | DIFFERS (`can_manage_restrictions` = admin or manager) |
| C6 | View restriction inheritance down the tree; intersection with child's own | inherited; child's own restriction applies on top | DOCUMENTED | MATCH |
| C7 | Edit restriction inheritance | not inherited | DOCUMENTED | MATCH |
| C8 | Edit-listed user can view page and children | yes | DOCUMENTED | MATCH |
| C9 | Edit needs space "Add page" even if listed in edit list | yes | DOCUMENTED + BUG-REPORT (CONFCLOUD-65936, cloud id) | MATCH |
| C10 | Restriction modes available | UI offers: none / editing restricted / viewing+editing restricted (each listee "Can view" or "Can edit"). No "view restricted, edit open" in UI | DOCUMENTED | DIFFERS (world can encode unreachable view-restricted + edit_open) |
| C11 | Ancestor table (CONFANCESTORS) sync | inheritance is read from a materialised ancestors table; if out of sync restriction not applied; 6.5.0+ blocks pages with a missing ancestor record. HARDCODED/operational | KB + BUG-REPORT (CONFSERVER-25189, 24817) | UNMODELLED |
| C12 | Anonymous access | global "Anonymous: Can use" + space anonymous grant; a space anonymous grant also gives the permission to ALL logged-in users ("Logged in users can't have fewer permissions than anonymous") | DOCUMENTED + inspector + BUG-REPORT (CONFSERVER-28946, 4955) | DIFFERS (`public_view` requires `anonymous_enabled` for members too) |
| C13 | Permissions anonymous can never have | Delete Own never; Space Admin, Restrict etc cannot be granted to anonymous. HARDCODED | inspector text | UNMODELLED (write-admission rule) |
| C14 | Guests | no guest concept in DC (Cloud only) | DOCUMENTED (absence) | DIFFERS (fixture has `guest`, `can_use = member or guest`) |
| C15 | Space role bundles | DC has raw additive per-permission grants (View, Add page, Add blog, Add comment, Add attachment, Add/Delete restrictions, Admin ...); no roles. Admin does not imply View | DOCUMENTED | DIFFERS (fixture uses 4 Cloud roles; `admin_role` is in `role_view`) |
| C16 | Blog posts | no parent, no inheritance; edit via "Add blog" not "Add page" | DOCUMENTED | MATCH (no parent) / DIFFERS (uses `can_edit_pages`) |
| C17 | Comments / attachments | view follows page; separate space perms Add/Delete comments, attachments; no download-vs-view split | DOCUMENTED + KB | UNMODELLED |
| C18 | Can use gate | global "Can use" (user or group) + licence seat; no seat => cannot log in; space grant ANDed | DOCUMENTED + KB + inspector | MATCH |
| C19 | Nested groups | per-directory "Enable Nested Groups"; permission via sub-groups; flattened membership; no documented depth limit | DOCUMENTED | MATCH structurally (`group#member`), config flag UNMODELLED |
| C20 | Personal spaces | global "Personal Space" permission; key = username; managing them needs confluence-administrators group even for sysadmin; no default perms scheme (CONFSERVER-36726) | DOCUMENTED + BUG-REPORT | UNMODELLED |
| J1 | Browse AND issue-security level | level only narrows within project permissions | KB (DC) | MATCH |
| J2 | Anonymous + level granted to "Anyone" | issue absent from anonymous search / issue navigator but openable by direct URL; open since 2014 | BUG-REPORT (JRASERVER-38511) | DIFFERS on search/lookup surface; check surface MATCH (J18) |
| J3 | Browse granted to reporter/assignee/custom field | issues still hidden, but project name/key visible to ALL users; DC KB treats as documented effect, offers an `permission-types.xml` workaround | KB (DC) | UNMODELLED (project visibility); J27/J28 consistent |
| J4 | Jira admin / system admin and issues | no bypass of Browse; admin sees admin UI only | DOCUMENTED + COMMUNITY | MATCH |
| J5 | Application access | Server/DC "Any logged in user" = user holds a group giving application access (licence); no licence => cannot log in | COMMUNITY + KB | MATCH (`licensed`) |
| J6 | Sub-task security level | inherited from parent by design; cannot be set on sub-task; can go stale after parent change/move | DOCUMENTED + BUG-REPORT (JRACLOUD-84875 etc, cloud ids) + COMMUNITY | MATCH (ticket.parent) ; staleness UNMODELLED |
| J7 | Issue level not in the project's security scheme | "Permission Violation", nobody can view until DB reset | KB (DC) | UNMODELLED |
| J8 | Nested groups (Jira) | per directory; internal-in-internal and external-in-external only; cross-directory parents do NOT aggregate (intentional) | DOCUMENTED + BUG-REPORT (JRASERVER-79262) | UNMODELLED (fixture nests freely) |
| J9 | Holders: user/group custom field | exist in DC permission and level holders | DOCUMENTED | UNMODELLED (no custom-field holder relations) |
| J10 | Archived projects/issues (DC Software/JSM) | archived project "can't be viewed by anyone"; Browse Archive / Browse Project Archive perms; community: direct link and plain Browse still reach issues | DOCUMENTED + COMMUNITY + BUG-REPORT (JRASERVER-74235) | UNMODELLED |
| J11 | Create Issues without Browse; Edit etc need Browse; project lead holder; shared schemes; "Anyone" grant | as TK-311 | DOCUMENTED | MATCH |
| J12 | Team-managed projects | do not exist in DC | INFERRED (coordinator knowledge) | MATCH (not modelled) |

## 2. Detail, Confluence DC

### C1 Super-user = literal `confluence-administrators` group (HARDCODED)
- Claim: bypass of space permissions AND page restrictions belongs to membership of one specific group, not to either admin permission.
- DC: KB "Confluence Admin Permission Levels Explained" (https://support.atlassian.com/confluence/kb/confluence-admin-permission-levels-explained/, DC-only, page updated 2026-06-04): members "can also see the content of all pages and spaces in the Confluence instance" (q); its capability table gives "View restricted pages: only if in confluence-administrators" for BOTH System Admin and Confluence Admin. On DC the group also auto-grants both permissions.
- Hardcoding: CONFSERVER-4616 "Remove/rework special privileges of confluence-administrators" (Gathering Interest, 101 votes): "We should remove the isSuperUser() check entirely." (q). CONFSERVER-9382 title: "make the administrative group configurable, drop the hardwired confluence-administrators". KB https://support.atlassian.com/confluence/kb/unable-to-access-any-restricted-pages-as-administrator/ (DC only): group "must have this exact name"; deleted group breaks access (CONFSERVER-53448). Admin docs: "Only members of the confluence-administrator group can manage permissions for all spaces"; a sysadmin outside the group must use "Recover Permissions"; personal-space management needs the group "even for system administrators".
- Cloud: no standing grant; Premium "admin key" is temporary and audited (already in TK-311 R-C2).
- Versions: all DC; label KB + BUG-REPORT; confidence high.
- Fixture: `organization.admin: [user]` feeds `space.super_admin` and `page.can_view`'s `super_admin from home_space`. Structure fits; semantics DIFFERS because TK-311 R-C2 wrote "members of confluence-administrators ... (S7)" yet kept open that System Administrator might also grant it (UNVERIFIED). Now answered: it does not. World row: `sam` has `admin` (C34).

### C2 Super-user can view but not edit restricted pages
- CONFSERVER-10214 (Closed, Not a bug, affects 2.6.x; reporter was an Atlassian staffer): administrators in confluence-administrators "can view but can't edit all pages, regardless of the page restrictions" (q, paraphrased in tool). Inspector doc (https://confluence.atlassian.com/conf715/inspect-permissions-1096097931.html): members are flagged able to view all pages including restricted; "can't edit existing pages but can add, delete, comment, restore history, and administer the space" (paraphrase). CONFSERVER-20547 (Gathering Interest) asks for admin edit of restricted pages without un-restricting.
- Version evidence is 2007 for the bug, 7.x for the inspector. Confidence medium.
- Fixture: `page.can_edit = can_view and can_edit_pages from home_space and edit_ok`; `can_edit_pages` has no super_admin arm, so sam (no space grants) cannot edit even unrestricted page A (C35 expects False, flag DOC). The inspector text suggests a super-user DOES hold add-page style rights ("can add ... comment ... administer") but is blocked only where an edit restriction excludes them. So C35 as written is probably wrong for DC: **needs the owner's instance** (Q-O3). Restricted-page rows involving sam do not exist.

### C3 Super-user and list surfaces (HARDCODED inconsistency)
- CONFSERVER-23075 (Closed, Won't Fix, 2011): super-users cannot see restricted pages in the page tree or Recently Updated; error "Unable to load page tree. It seems that you do not have permission to view the root page." (q) Direct view works. CONFSERVER-12280 (Not a bug): same in List Pages tree view.
- Meaning for us: `check(sam, can_view, restrictedPage)` = true while list/lookup/expand through some UI surfaces = false. A benchmark that compares lookup counts to Confluence UI will not reproduce it; keep as a documented non-goal.
- Fixture: UNMODELLED.

### C4/C5 Restriction management
- DC page-restrictions doc (https://confluence.atlassian.com/doc/page-restrictions-139414.html, DC 11.1): users with "Admin" space permission, or System Administrator global permission, can remove restrictions "even if the page restriction prevents them from viewing the page" (q). To add or remove restrictions "you need edit permission on the page and the Restrict or Admin space permission" (paraphrase).
- Space permissions doc (DC 11.1): separate "Add restrictions" and "Delete restrictions" ("Delete restrictions gives you permission to remove restrictions from any page or blog post", q). Inspector: "Restrict also requires Add page, because applying a restriction counts as editing the page" (q-ish); "This permission can't be granted to anonymous users" for Restrict/Admin.
- Note: the doc says System Administrator (global permission) can remove restrictions; that is a manage-right, not a view-right.
- Fixture: `space.can_manage_restrictions = (admin_role or manager_role) and can_use`. DIFFERS: DC has Add/Delete restrictions as their own grants, requires Add page for adding, and a sysadmin may remove. C13 (dave admin manages B) still holds.

### C6-C9 Core restriction rules (all MATCH)
- "View restrictions are inherited, which means a restriction applied to one page will cascade down to any child pages." / "Edit restrictions are not inherited, which means pages need to be restricted individually." (q, DC 11.1). "If you restrict editing to a person or group, they'll be able to see and edit that page, plus see its child pages." (q). "Restrictions don't override a person's space permission." Understanding-permissions KB (DC, updated 2026-05-21): "The 'lowest' level wins" (q); view needs Can use + space View + no excluding restriction.
- Edit with Add page: DC doc "Add page ... edit existing pages in this space (assuming the page is not restricted for editing)"; CONFCLOUD-65936 (cloud id) closed with only workaround "grant add page"; carried to DC by identical doc wording.
- No difference from TK-311 found. Group vs user restriction: no behavioural difference documented.

### C10 Which restriction combinations exist
- DC UI choices (doc): limit "only who can Edit, or who can View and / or Edit"; with viewing restricted each listee is "Can view" or "Can edit". A non-listed user cannot view hence cannot edit; a "Can view" listee cannot edit. So the reachable states are {open}, {edit-restricted, view open}, {view+edit restricted}. The state fixture markers allow (`view_open` absent, `edit_open` present) = "view-restricted, edit open to everyone who can view" is not offered in the UI. Whether the REST API (read-only restriction without update restriction) can create it is UNVERIFIED (Q-O5).
- TK-323's "DC's view-restricted/edit-open page mode" row note: not found in DC docs; treat as UNVERIFIED and likely a mis-memory. Fixture: pages B, C, F, G, H have view lists and no `edit_open`: consistent with reachable states.

### C11 CONFANCESTORS (HARDCODED, operational)
- KB https://support.atlassian.com/confluence/kb/inherited-page-restrictions-are-not-respected/ (DC): "A child page is visible to everyone with space permissions even though its restricted parent should pass the restriction down" when the CONFANCESTORS table (stores parent-child relations) is out of sync; fix: admin page `/admin/permissions/pagepermsadmin.action` "rebuild the ancestor relationships", then flush the inherited-content-permissions cache.
- CONFSERVER-25189 (Fixed 6.5.0, affects 4.1.3-4.3.1): "This change will block users from viewing pages with a missing parent ancestor record." (q). CONFSERVER-24817 (closed): pages visible by direct URL / Recently Updated.
- So inheritance on DC is evaluated against a stored ancestor closure plus a permission cache, not the live `parent` edge. Fixture reads the live edge (and our index materialises a closure too: same shape, different failure mode). Not a semantic to encode; one fail-closed rule worth a row: page with missing ancestor record => nobody (non-super) can view (6.5.0+). UNMODELLED.

### C12 Anonymous access
- DC anonymous needs the global "Anonymous: Can use" AND a space anonymous grant. DC space doc: "allowing anonymous access in a space will allow all logged in users to see that space, even if the site isn't public" (paraphrase of the doc; quote retrieved by tool as a statement). Inspector: "Permission granted to anonymous users, which means everyone will get this permission by default" and "Logged in users can't have fewer permissions than anonymous users." (q). KB (DC): "Different rules apply if Public Access is enabled."
- CONFSERVER-28946 (Fixed 7.4.10 / 7.12.3 / 7.13.0; was affects 5.1-7.3.5): a logged-in user with Can use but no space grant could open a space marked anonymous even with global anonymous off. Caused by CONFSERVER-4955 "Confluence users should inherit permissions from the anonymous user". Whether the fix removed that logged-in widening or only its UI warning is UNCLEAR from the page; the current doc and inspector text above still say all logged-in users get it. Treat as DOCUMENTED current behaviour, confidence medium.
- Fixture: `space.public_view = anonymous_open and anonymous_enabled from organization and can_use_or_anonymous from organization`; the world writes `user:*` and `anonymous:*` to `anonymous_open`. For a logged-in member this makes the widening depend on the SITE switch (`anonymous_enabled`); DC says it does not. Rows C27-C30, C33 (alice P2 True via role) would need an extra row: a logged-in user with no space grant on an anonymous-granted space of an org with anonymous_enabled OFF => True on DC.

### C14/C15 Guests and roles are Cloud-only
- DC has no "guest" and no role bundles; space permissions are the raw list above, additive ("Space permissions are additive" (q)); default space permissions settable for groups only. Admin does not imply View: the inspector says a space admin "could grant themselves" any missing permission, i.e. Admin is an ability to edit grants, not a view right.
- Fixture: `organization.guest`, `can_use: member or guest`, `viewer_role/collaborator_role/manager_role/admin_role` (Cloud roles), `role_view` includes `admin_role`. DIFFERS. Rows C31, C32 (gus) are Cloud-only.

### C16/C17 Blogs, comments, attachments
- DC doc: "Add blog gives you permission to create new blog posts and edit existing blog posts", separate from Add page; "Add comments", "Add attachment" separate; blogs have no parent: "Blog posts don't have parents and can't inherit restrictions" (q, TK-311 S1). KB (DC): download of attachments cannot be controlled separately; "anyone who can view the page can also download the attached files" (COMMUNITY paraphrase, March 2026). Attachments/comments view = page view (INFERRED; no sentence found stating inheritance).
- Fixture: blogpost uses `can_edit_pages from space`; no comment/attachment types. MATCH on view, DIFFERS on edit permission naming, comment/attachment UNMODELLED.

### C18 Can use
- "Can use ... the most basic permission that allows users to log in successfully to Confluence" (q); no Can use => "Not Permitted". Inspector: no licence seat or disabled account => cannot log in. MATCH.

### C19 Nested groups
- Docs (https://confluence.atlassian.com/conf102/managing-nested-groups-1875249100.html): per directory "Enable Nested Groups"; "A user can access a function if their group, or any of its sub-groups, has the necessary permissions." (paraphrase); membership lists are flattened; slower user searches. No depth limit stated for Confluence (Bitbucket guardrails say 4; not applicable). CONFSERVER-79555: deep LDAP nesting causes inter-node cache traffic in clusters. Guardrails: 30k groups (AD), 20k others.
- Fixture `group.member: [user, group#member]` and `organization.member: [user, group#member]` recurse arbitrarily: MATCH when the directory has the flag. UNKNOWN whether the owner's directory has it (Q-O1).

### C20 Personal spaces
- DC doc: Personal Space permission "Allows the user to create a personal space. The space key will be their username." (q, TK-311 S7). Management through Space directory requires confluence-administrators membership. CONFSERVER-36726: no way to set default permissions for personal spaces (DC 7.3 note). Whether the owner gets Admin automatically: UNVERIFIED (not found). UNMODELLED.

## 3. Detail, Jira DC

### J1 Browse AND level
- KB https://support.atlassian.com/jira/kb/jira-permissions-general-overview/ (DC): issue-level security "adjusts who can see individual issues, but only within the bounds of the project's permissions" (paraphrase). Browse Projects (DC doc): "view individual issues, except for the issues that have been restricted via issue-level security" (q). Community (COMMUNITY): a user in the level but without Browse "will never be able to see any issues in the project". Resolves TK-311 Q-J1: AND, now KB-backed. Fixture `can_view = browse but not level_blocked`: MATCH.

### J2 Anonymous + level "Anyone" (BUG-REPORT, long-open)
- JRASERVER-38511 "Anonymous users can't browse the issues when they have Security Level granted to group Anyone" (Gathering Impact, Unresolved, affects 6.3-7.2.4, updated 2026-01-23, 32 votes): with Anyone in both Browse Projects and the level, logged-out users see only issues without a level in the Issue Navigator; opening the issue by URL works; reindex does not help; workaround "Set the Security Level to none". JRACLOUD-38511 is the Cloud twin.
- So on DC the CHECK says visible and SEARCH says hidden. TK-323's note mentions JRACLOUD-38511; the DC id is JRASERVER-38511.
- Fixture: J18 expects `can_view(anon, I4) = True`: MATCH for check. The lookup/search surface will disagree with Jira's search: DIFFERS there. Record as documented divergence, not a fixture change.

### J3 Reporter/assignee/custom-field Browse holders
- KB https://support.atlassian.com/jira/kb/allow-assignees-to-browse-issues-without-exposing-project-info-in-jira-data-center/ (DC, updated 2026-04-21): granting Browse to reporter, user, current assignee or custom field "allows all users to view project information, such as the project name, project key" (q) because the grant is evaluated at issue level; fix is Browse to a role/group + security levels. Mentions an opt-in `permission-types.xml` "Assignee (show only projects with assignable permission)" (HARDCODED config). DC page presents it as an effect, not a bug (Cloud labels it a known bug, JRACLOUD-71397).
- JRASERVER-74235: using reporter/custom-field for Browse Project Archive / Browse Projects shows archived issue summaries for projects the user cannot access (BUG-REPORT).
- Fixture: J27 excluded as BUG; J28 "nik is not a project viewer" still holds. Optional: add a `can_see_project_name` read, flagged DC-documented.

### J4/J5 Admins and application access
- Global-permissions doc (DC): Jira administrators "can log in at any time", "may have restricted functions depending on their application access" (paraphrase). No sentence grants admins issue visibility. Community thread: admin in jira-system-administrators still got "The issue you're trying to view can't be displayed" until Browse/level fixed. MATCH (no bypass), confidence medium (absence of evidence).
- Application access: community answer (DC): "Any logged in user" means being in a group giving application access; Browse Projects needs the licence. Default Jira Software scheme grants Browse to "Application access (any logged-in user)". MATCH with `licensed`.

### J6 Sub-tasks
- Admin guide (DC, via 11.2 page): "Sub-tasks will also inherit the security level of their parent issue." By-design (JRASERVER-24677 duplicate closed: no independent level). Stale cases: JRACLOUD-84875 (cloud id) sub-task moved to another parent keeps old level; JRACLOUD-68475 post-function overridden by parent; hierarchy "parent" field (non-sub-task) does NOT inherit. Whether the DC equivalents exist: INFERRED.
- Fixture `ticket.parent` + `security_level` via parent: rows J16/J17 MATCH. Staleness is a data-state, not a rule: UNMODELLED, fine.

### J7 Level from another scheme (HARDCODED failure mode)
- KB https://support.atlassian.com/jira/kb/issue-cannot-be-viewed-and-permission-violation-error-is-thrown/ (DC): "The issue is referring to the Security Level ID that is not being used in the project." Resolution `update jiraissue set security=null` "makes the issue visible to everyone with the Browse Project permission". Even a user granted every level of the project's scheme cannot open it (paraphrase). Rule: level must belong to the project's security scheme, else fail closed. Fixture: `security_level` has no link to a scheme/project. UNMODELLED. Worth one negative row.

### J8 Nested groups in Jira DC
- Docs (adminjiraserver "Managing nested groups"): per directory; internal groups nest only in internal, external only external; permissions via sub-group; flattened view. JRASERVER-79262 (Gathering Impact, filed 2026-01-14, affects 7.0.0-11.3.0): with multiple directories "nested group permissions use non-aggregating membership semantics", "intentional design" (q); users from another directory in child groups do not inherit parent's permissions. Related closed: JRASERVER-79242 (project roles not recognising nested groups), JRASERVER-47271 (LDAP user inherits only first nested group), JRASERVER-59674; open JRASERVER-44240 "Aggregated group membership".
- Fixture: group recursion unconditional. UNMODELLED; fixtures are single-directory, so MATCH only if the owner has one directory (Q-O1).

### J9 Custom-field holders
- Browse/Edit holders and level holders in DC include user-picker and group-picker custom fields (TK-311 R-J14/R-J21). Fixture has no such relations. UNMODELLED; cost: per-issue field relation + per-scheme flag per field.

### J10 Archiving (DC Jira Software / JSM Data Center only)
- Docs ("Archiving a project", DC 9.x-11.x): archived project "will be restricted, and can't be viewed by anyone" (q-ish), issues leave search. Global "Browse Archive" and per-project "Browse Project Archive" permissions gate the Archived-issues pages. Community tests: leaving Browse Archive empty did not hide archived issues from direct link; Browse Projects was enough. Contradictory; version-dependent. Confidence low. UNMODELLED; ask owner whether archiving is used (Q-O6).

### J11/J12
- Create Issues without Browse, Edit requires Browse, shared schemes, project role scheme grants, `Anyone` anonymous grant, project lead: DC docs agree with TK-311 (unchanged). Team-managed projects and Cloud "space" terms are not in DC; fixture does not use them.

## 4. Hardcoded / undocumented behaviours, consolidated
1. Confluence super-user is the group NAME `confluence-administrators` (isSuperUser()); neither admin permission confers it; it can view restricted pages but not edit them; it cannot list them in the page tree. (C1-C3)
2. Anonymous grant on a space leaks to every logged-in Can-use user; anonymous can never hold Delete Own, Admin, Restrict. (C12, C13)
3. Restrict requires Add page; restriction inheritance runs off a stored ancestors table with a cache, and 6.5.0+ fails closed on a missing record. (C5, C11)
4. Jira anonymous + "Anyone" level: visible by URL, absent from search (open since 2014). (J2)
5. Jira issue whose level is outside the project's security scheme is invisible to everyone. (J7)
6. Jira nested groups do not aggregate across directories (intentional, in docs only as a bug report). (J8)
7. Project-name leak via reporter/assignee/custom-field Browse holders; opt-in `permission-types.xml` switch. (J3)

## 5. Proposed fixture changes (concrete)
Confluence (`tests/fga_schemas/confluence.fga`, `tests/atlassian_worlds.py::CONFLUENCE_WORLD` / rows):
1. Rename `organization.admin` semantics in comments/docs to "member of group confluence-administrators"; add a second relation `organization.sysadmin: [user]` that grants NOTHING on content, plus a row `sysadmin` user: can_view(restricted page) False but can_manage_restrictions True (DC doc). New row C42.
2. Remove `organization.guest` and `can_use: member or guest` -> `can_use: member`; drop world tuple `gus guest org1` and rows C31/C32 (or move to a Cloud-only file).
3. `space.public_view`: split into `anonymous_view = anonymous_open and anonymous_enabled(anonymous only)` and `logged_in_via_anonymous = can_use from organization and (user:* tuple on anonymous_open)`, so a space with an anonymous grant gives view to any Can-use user without the site switch. New rows: member without a grant, org with switch OFF => True (DC); anonymous with switch OFF => False.
4. Replace the four Cloud roles with DC permission relations on `space`: `view_perm`, `add_page_perm`, `add_blog_perm`, `add_restrict_perm`, `delete_restrict_perm`, `admin_perm` (each `[user, group#member, organization#member]`); `can_view_pages = view_perm and can_use`; `can_edit_pages = add_page_perm and can_use`; `admin_perm` no longer in view. Re-express world tuples (S: eng group -> view_perm, carol -> view+add_page, dave -> admin_perm only, so C12 stays False and C13 True). Highest-cost change; do it after the others.
5. `page.can_manage_restrictions`: `(add_restrict_perm and add_page_perm and can_edit...) or admin_perm` (add) and a `can_remove_restrictions` = `delete_restrict_perm or admin_perm or sysadmin`; keep C13.
6. `blogpost.can_edit`: use `add_blog_perm`, not `add_page_perm`; one new row.
7. C35 (sam can_edit A): re-derive once Q-O3 answered; until then flag REASONED/UNVERIFIED rather than DOC. If the answer is "super-user can edit unrestricted pages", add `super_admin` arm to `can_edit_pages` but NOT to `edit_ok`, so restricted pages stay non-editable (C2).
8. Optional: add `page.ancestor_ok: [user:*]` marker (fail-closed when missing) as a negative-state row for C11. Low value.
9. Write-admission (not fga): refuse (view_open absent + edit_open present) and refuse anonymous in restriction lists.

Jira (`jira.fga`, `JIRA_WORLD`):
10. Add negative row J43: ticket whose `security_level` is not in the project's scheme => nobody sees it. Needs `security_level.scheme: [permission_scheme]` and project `issue_scheme` link, `level_valid`; gate `can_view` on it.
11. Document in the world header that `can_view(anon, I4)=True` is the CHECK answer and the Jira SEARCH surface disagrees (JRASERVER-38511); do not edit J18.
12. Optional: custom-field holders `browse_to_user_field` / `edit_to_user_field` per scheme plus ticket relation `field_user`; pure width, no new semantics.
13. Leave nested groups as is but add a comment; if the owner has several directories add a `directory` boundary (Q-O1).
14. Docs: in `docs/tk311-atlassian-semantics-2026-12-05.md` corrections append (by the owner of that doc, not this agent): R-C2 resolved (System/Confluence Admin do not bypass), Q-J1 resolved (AND), R-J10 DC label (documented effect, not bug), R-C8 guests removed.

## 6. Open questions only the owner's instance can answer
- Q-O1 Directory setup: one internal directory or LDAP/AD, several directories, "Enable Nested Groups" on? (decides C19/J8; JRASERVER-79262 bites with 2+ directories.)
- Q-O2 Versions: exact Confluence and Jira DC versions (CONFSERVER-28946 fixed only from 7.4.10/7.12.3/7.13.0; archiving exists from Jira DC 8.x/9.x; DC 11.x "Restricting issues to project roles" docs). Also `confluence.version`/`jira.version` in the admin About page.
- Q-O3 Super-user edit: log in as a member of `confluence-administrators` with no space grants; open an UNRESTRICTED page in a space where they hold nothing: can they edit? Same on a view+edit restricted page (expected: view yes, edit no).
- Q-O4 Which group is actually "super-user" here (was it renamed/deleted and a different group given System Admin)? Page restriction view for a sysadmin NOT in the group (expected: denied per KB).
- Q-O5 Can a page have a view restriction without an edit restriction (REST `/rest/api/content/{id}/restriction`), and who can edit it? (decides C10.)
- Q-O6 Is Jira project/issue archiving in use; do users reach archived issues by URL with only Browse? (J10.)
- Q-O7 Is anonymous access on at all (Confluence global Anonymous Can use; Jira "Anyone" in any scheme)? If not, C12/J2 reduce to nothing.
- Q-O8 Does a space with an anonymous grant exist while global anonymous is OFF, and can an ordinary Can-use user open it without a space grant? (C12 direct test.)
- Q-O9 Jira: is the `permission-types.xml` "Assignee (show only projects with assignable permission)" switch enabled; do schemes use reporter/assignee/custom-field Browse holders?
- Q-O10 Do Confluence personal-space owners get Admin automatically in your version (C20)?

## 7. Counts (rows of the section-1 table, 32 rows)
Computed in the final message; see below.
Primary verdict per row: MATCH 14 (C2,C4,C6-C9,C18,C19,J1,J4,J5,J6,J11,J12); DIFFERS 8 (C1,C5,C10,C12,C14,C15,C16,J2);
UNMODELLED 10 (C3,C11,C13,C17,C20,J3,J7,J8,J9,J10). Rows with a split verdict were assigned the stronger-impact one
(C2 MATCH but C35 flagged; C16 DIFFERS).
Provenance mix: DOCUMENTED 17, KB 9, BUG-REPORT 10, COMMUNITY 4, INFERRED 3 (a row may carry several).

## Appendix: raw notes (notes-c1.md, verbatim)

# Confluence DC findings batch 1 (raw notes; WebFetch summaries, small-model paraphrase, quotes need first-hand recheck)
- C-A confluence-administrators group = hardcoded super-user (isSuperUser()). KB https://support.atlassian.com/confluence/kb/confluence-admin-permission-levels-explained/ (DC only; updated 2026-06-04): "Members of this group can also see the content of all pages and spaces in the Confluence instance"; table: View restricted pages = only if in confluence-administrators, for BOTH System Admin and Confluence Admin permission holders. DC: group auto grants both perms.
- CONFSERVER-4616 (Gathering Interest, 101 votes): "We should remove the isSuperUser() check entirely." CONFSERVER-9382 "make the administrative group configurable, drop the hardwired confluence-administrators". CONFSERVER-7478 "Site administrators should not be able to see into spaces they do not have explicit permissions for."
- KB unable-to-access-any-restricted-pages-as-administrator (DC only): group "must have this exact name"; CONFSERVER-53448 group deletable.
- CONFSERVER-10214 (Not a bug, 2.6.x): confluence-administrators "can view but can't edit all pages, regardless of the page restrictions". Inspector (conf715 inspect-permissions): members "can't edit existing pages but can add, delete, comment, restore history, and administer the space." 
- CONFSERVER-23075 (Won't Fix): super users cannot see restricted pages in page tree ("Unable to load page tree ... do not have permission to view the root page") although they can view page directly. CONFSERVER-12280 similar not a bug.
- Page restrictions doc DC 11.1 (https://confluence.atlassian.com/doc/page-restrictions-139414.html): "Users with Admin space permission, or System Administrator global permission, can remove restrictions ... even if the page restriction prevents them from viewing the page." Edit-listed: "they'll be able to see and edit that page, plus see its child pages." Restrictions don't override space perms: listed viewer without space View can't see.
- Understanding permissions KB (DC, updated 2026-05-21): view page needs Can use + space View + no page restriction excluding; "The 'lowest' level wins".
- Space perms doc DC 11.1: "Add page ... (assuming the page is not restricted ...)"; "Add restrictions", "Delete restrictions" are separate space perms; anonymous: "allowing anonymous access in a space will allow all logged in users to see that space, even if the site isn't public." "Only members of the confluence-administrator group can manage permissions for all spaces"; sysadmin not in group must "Recover Permissions". Personal space mgmt requires group membership even for sysadmin.
- Inspect permissions (DC 7.x-): "Logged in users can't have fewer permissions than anonymous users." "Delete Own is never available to anonymous users, even when granted." Permissions that "can't be granted to anonymous users" (Space Admin, Restrict). "Restrict also requires Add page, because applying a restriction counts as editing the page." Confluence admin "could grant themselves this permission."
- CONFSERVER-28946 (Fixed 7.4.10/7.12.3/7.13.0): anonymous space flag let any logged-in user without space group perms into the space even when global anonymous Can use off. Caused by CONFSERVER-4955 "Confluence users should inherit permissions from the anonymous user".
## batch 2
- Managing Nested Groups (DC, conf102 https://confluence.atlassian.com/conf102/managing-nested-groups-1875249100.html): per-directory "Enable Nested Groups"; "A user can access a function if their group, or any of its sub-groups, has the necessary permissions"; groups flattened; no depth limit stated; internal directory support not stated. CONFSERVER-79555 deep nesting -> cluster traffic. Guardrails 30k AD groups.
- KB inherited-page-restrictions-are-not-respected (DC): CONFANCESTORS table stores parent-child; if out of sync, restrictions not applied; admin rebuild at /admin/permissions/pagepermsadmin.action + flush "inherited content permissions cache". CONFSERVER-25189 (Fixed 6.5.0): "This change will block users from viewing pages with a missing parent ancestor record." CONFSERVER-24817.
- Attachments: DC KB (confkb/how-to-disable-attachment-downloads-215484007): no native download permission; viewer of page can download. CONFSERVER-19182. Attachments/comments follow page (REASONED + KB).
- CONFCLOUD-65936: Add page required to edit even when listed in page edit restriction (DC doc: "Add page gives permission to create new pages and edit existing pages ... assuming page is not restricted"). CONFSERVER-55242: adding someone to restrictions who is not in space perms should raise error (they just get nothing).
- Personal space: Personal Space global perm; key=username; mgmt requires confluence-administrators group; CONFSERVER-36726 no default perms for personal spaces.

## Appendix: First-hand re-fetch (2026-12-06)

Persisted by the coordinator from the reader agent's (claude-sonnet-5-5) hand-back, because a hook refused the
agent's own Write. Content as the agent reported it; quotes are WebFetch tool output (<=125 chars each), re-fetched
by the agent, NOT re-read by the coordinator. Provenance in the tracked doc: READ by the re-fetch agent (tool output),
not browser-verified.

## Confluence DC

| Claim | Verdict | URL | Quote / note |
|---|---|---|---|
| C1 only literal group `confluence-administrators` sees restricted pages; Sys Admin / Confluence Admin alone do not | CONFIRMED | support.atlassian.com/confluence/kb/confluence-admin-permission-levels-explained/ | members "can also see the content of all pages and spaces"; row "View restricted pages": Sys Admin and Confluence Admin "Only if in group", Space Admin "No"; "neither standalone permission alone grants this." |
| C1 group name hardcoded | CONFIRMED | support.atlassian.com/confluence/kb/unable-to-access-any-restricted-pages-as-administrator/ | "confluence-administrators is a super-super user group"; renamed copy "will never actually have all the rights as the confluence-administrators group"; "it must have this exact name." |
| C1 super-user check hardcoded | CONFIRMED | jira.atlassian.com/browse/CONFSERVER-4616 | "Remove/rework special privileges of confluence-administrators ("superuser") group" (Gathering Interest); "We should remove the isSuperUser() check entirely." |
| C1 Confluence Admin is not space admin | CONFIRMED | confluence.atlassian.com/doc/space-permissions-overview-139521.html | "Confluence administrators aren't necessarily space administrators." |
| C2 super-user views restricted pages | CONFIRMED | confluence.atlassian.com/conf715/inspect-permissions-1096097931.html | "Members of this group can view all pages, including restricted pages." |
| C2 super-user edit | CORRECTED | same | "While they can't edit existing pages, they can add, delete, comment, restore page history, and administer the space." |
| C2 bug report | CONFIRMED, wording corrected | jira.atlassian.com/browse/CONFSERVER-10214 | "Confluence administrators can't edit pages regardless of the page restrictions" (Closed, Not a bug); members "can view but can't edit all pages". |
| C3 super-user page tree | CONFIRMED | jira.atlassian.com/browse/CONFSERVER-23075 | Won't Fix; "restricted confluence-adminstrators members are unable to see" page in tree / recently-updated macro. |
| C4 space admin removes restriction on unviewable page | CONFIRMED | confluence.atlassian.com/doc/permissions-and-restrictions-139557.html | "As a space admin though, they can see a list of restricted pages in the space and remove the restrictions." |
| C4 System Administrator removes restrictions | CONFIRMED | confluence.atlassian.com/doc/page-restrictions-139414.html | System Administrator holders "can remove restrictions from pages, even if the page restriction prevents them from viewing the page." |
| C5 adding restrictions = Restrict/Admin + edit | CONFIRMED | page-restrictions-139414 | "You need edit access to the page plus 'Restrict' or 'Admin' permission in the space." |
| C5 Add/Delete restrictions separate | CONFIRMED | space-permissions-overview-139521 | "Add restrictions gives you permission to apply page-level restrictions..." / "Delete restrictions gives you permission to remove restrictions from any page or blog post." |
| C5 Restrict needs Add page | CONFIRMED | conf715 inspect-permissions | "To add and delete restrictions this person also needs the Add page permission." "Applying a page restriction is considered editing the page, so both permissions are required." |
| C6 view restrictions inherited | CONFIRMED | page-restrictions-139414 | "View restrictions are inherited, which means a restriction applied to one page will cascade down to any child pages." |
| C6 child + ancestor restriction intersect | NOT-FOUND as explicit sentence | support.atlassian.com/confluence/kb/understanding-permission-in-confluence/ | "The "lowest" level wins"; checks in order: global login, space View, no blocking page restriction. Consistent with intersection, not stated. |
| C7 edit restrictions not inherited | CONFIRMED | page-restrictions-139414 | "Edit restrictions are not inherited, which means pages need to be restricted individually." |
| C8 edit-listed user sees page + children | CONFIRMED | page-restrictions-139414 | "If you restrict editing to a person or group, they'll be able to see and edit that page, plus see its child pages." |
| C9 restrictions don't override space permission | CONFIRMED | page-restrictions-139414 | "Restrictions don't override a person's space permission." |
| C9 edit needs Add page | CONFIRMED (the "not restricted" clause not re-fetched) | space-permissions-overview-139521 | "Add page gives you permission to create new pages and edit existing pages in this space" |
| C10 UI restriction modes | CONFIRMED for options; no "view restricted, edit open" mode is OPINION-ONLY | page-restrictions-139414 | "limit only who can 'Edit', or who can 'View and / or Edit'". |
| C11 ancestors table, fail-closed on missing record | CONFIRMED | jira.atlassian.com/browse/CONFSERVER-25189; support.atlassian.com/confluence/kb/inherited-page-restrictions-are-not-respected/ | Fixed 6.5.0; "This change will block users from viewing pages with a missing parent ancestor record"; KB: "rebuild the ancestor relationships", flush the inherited-permissions cache. |
| C12 space anonymous grant opens space to all logged-in users | CONFIRMED (current DC doc) | confluence.atlassian.com/doc/assign-space-permissions-139460.html | "allowing anonymous access in a space will allow all logged in users to see that space, even if your site is not Public." |
| C12 second source | CONFIRMED | confluence.atlassian.com/conf100/setting-up-public-access-1627457817.html | global anonymous via "select the Can use checkbox"; "Space administrators must grant anonymous users permissions on a space by space basis."; "Any spaces that grant permissions to anonymous users will still be available to all logged in users." |
| C12 logged-in >= anonymous | CONFIRMED | conf715 inspect-permissions | "Logged in users can't have fewer permissions than anonymous users." ... "a shortcut way to provide 'everyone' with space permission, without making the site itself public." |
| C12 CONFSERVER-28946 | CORRECTED | jira.atlassian.com/browse/CONFSERVER-28946 | "Anonymous space permission allows non-permissioned groups to access space"; Closed, Fixed 7.4.10 / 7.12.3 / 7.13.0; workaround "Removing the anonymous flag from the space...". Filed as a bug yet current docs still state the widening. |
| C13 Space Admin, Restrict, Delete Own never anonymous | CONFIRMED | conf715 inspect-permissions | "some permissions, such as Space Admin, and Restrict are never available to anonymous users." "Delete Own is never available to anonymous users, even when granted." |
| C13 only View meaningful for anonymous | NOT-FOUND (indirect) | support.atlassian.com/confluence/kb/restrict-permission-available-to-anonymous-users-in-spaces/ | customisation hack, not a rule. |
| C14 no Guest concept on DC | OPINION-ONLY | - | absence claim, not re-sourced. |
| C15 additive grants, no roles | CONFIRMED | space-permissions-overview-139521 | "Space permissions are additive." |
| C15 Admin does not imply View | NOT-FOUND as sentence | space-permissions-overview-139521 | "Admin gives you permission to access all space administration tools"; silent on View. |
| C16 blogs use Add blog | CONFIRMED | space-permissions-overview-139521 | "Add blog gives you permission to create new blog posts and edit existing blog posts in this space" |
| C16 blogs have no parent; C17 comments/attachments follow page; C20 personal spaces | NOT RE-FETCHED | - | research's confidence stands. |
| C18 Can use gate | CONFIRMED | support.atlassian.com/confluence/kb/understanding-permission-in-confluence/ | "Can use" is the global login permission; counts toward licence. |
| C19 nested groups per directory | CONFIRMED | confluence.atlassian.com/conf102/managing-nested-groups-1875249100.html | "You can enable or disable support for nested groups on each directory individually."; access if in group "or if they belong to any of its sub-groups."; "Enabling nested groups may result in slower user searches." LDAP only named; no depth limit stated. |
| C21 confluence-administrators manages all spaces / Recover Permissions | CORRECTED | space-permissions-overview-139521 | page names the "Confluence Administrator global permission", not the group; the research's group quote NOT confirmed. |
| Archived Confluence PAGES on DC | NOT-FOUND | confluence.atlassian.com/doc/archive-pages-1130127476.html -> 404 | only Cloud docs (restrictions still apply to archived content) and a third-party DC add-on (Midori). |
| Archived Confluence SPACES on DC | CONFIRMED | confluence.atlassian.com/doc/archive-a-space-284368719.html | "Archived spaces are less visible, but still available on your site."; viewable "by following a link or typing in a URL"; "You can edit the content as usual, as determined by the space permissions."; out of search unless "Search archived spaces". Silent on restrictions. |

## Jira DC

| Claim | Verdict | URL | Quote / note |
|---|---|---|---|
| J1 issue security within project permissions (AND) | CONFIRMED | support.atlassian.com/jira/kb/jira-permissions-general-overview/ | "allow the visibility of individual issues to be adjusted, within the bounds of the project's permissions." |
| J1 Browse | CONFIRMED | confluence.atlassian.com/adminjiraserver/managing-project-permissions-938847145.html | Browse Projects: "Permission to browse projects, use the Issue Navigator, and view individual issues" except issue-security-restricted. |
| J1 level holders | CONFIRMED | confluence.atlassian.com/adminjiraserver/configuring-issue-level-security-938847117.html | users, groups, project roles, Reporter / Project Lead / Current Assignee, Anyone incl. anonymous, user/group picker fields; no default -> "None" (anyone can see). |
| J1 level unset | CONFIRMED | same | "the project permissions will then be applied." |
| J2 JRASERVER-38511 check allows, search hides | CONFIRMED | jira.atlassian.com/browse/JRASERVER-38511 | "Anonymous users can't browse the issues when they have Security Level granted to group Anyone"; Unresolved; affects 6.3-7.2.4; direct URL views; workaround "Set the Security Level to none". Filed on Server; DC applicability unverified. |
| J3 issue-level Browse holders expose project info | CONFIRMED | support.atlassian.com/jira/kb/allow-assignees-to-browse-issues-without-exposing-project-info-in-jira-data-center/ | "allows all users to view project information, such as the project name, project key..."; "granted on the issue level, and not the project level." |
| J4 Jira admins don't bypass Browse | docs silent (REASONED) | confluence.atlassian.com/adminjiraserver/managing-global-permissions-938847142.html | admins "may have restricted functions depending on their application access." |
| J5 "Any logged in user" / application access | NOT-FOUND in docs | managing-global-permissions-938847142; managing-project-permissions | only "Anyone on the web"; project "Anyone" = "The Anyone group to allow anonymous access." Stays COMMUNITY. |
| J6 sub-tasks inherit level | CONFIRMED | configuring-issue-level-security-938847117 | "Sub-tasks will also inherit the security level of their parent issue." |
| J7 level outside scheme -> unviewable | CONFIRMED | support.atlassian.com/jira/kb/issue-cannot-be-viewed-and-permission-violation-error-is-thrown/ | "referring to the Security Level ID that is not being used in the project"; fix: null SECURITY. |
| J8 nested groups don't aggregate across directories | CONFIRMED | jira.atlassian.com/browse/JRASERVER-79262 | "evaluates nested group permissions using non-aggregating membership semantics." "This is an intentional design". |
| J8 Jira DC nested-groups doc | NOT-FOUND | adminjiraserver/managing-nested-groups-938847053.html | URL is an AD-over-SSL page. |
| J10 archived project viewable by nobody | CONFIRMED | confluence.atlassian.com/adminjiraserver087/archiving-a-project-998872297.html | "The project will be restricted, and can't be viewed by anyone."; out of pickers/search; issues reachable by direct link/mentions; archiving needs Jira (System) Administrator. |
| J10 archived issues | CONFIRMED | confluence.atlassian.com/adminjiraserver/archiving-an-issue-968669980.html | "read-only and accessible only with a direct link, mentions..."; "To browse archived issues, you must be a Jira administrator or have the Browse Archive permission."; per project "Browse Project Archive"; removed from index/JQL. |
| J10 direct link with Browse only | OPINION-ONLY (community) | community thread "How does browse archive permission work?" | - |
| J9 / J11 / J12 | NOT RE-FETCHED (J9 holder types confirmed above) | - | - |

## Fixture-relevant decisions (agent's reading)

1. `organization.admin` super-user = membership of literal group `confluence-administrators`; Sys/Confluence Admin outside it get nothing on content; super-users view all pages and spaces, restricted or not.
2. Super-user edit: cannot edit existing pages by virtue of the group (inspector text + CONFSERVER-10214). Keep C35; no `super_admin` arm on `can_edit_pages`; cite CONFSERVER-10214. Super-users can add, comment, delete, administer.
3. View restrictions inherit, edit restrictions do not; edit-listed user views page + children; restrictions never override space View; `view_open` absent + `edit_open` present unreachable via UI.
4. `can_manage_restrictions` = Add restrictions or Delete restrictions (separate), plus Add page for adding; Space Admin and System Administrator can remove without gaining view.
5. Three principals: anonymous, logged-in (Can use), group member. Anonymous read needs global Anonymous Can use AND the space anonymous grant; a space anonymous grant opens the space to every Can-use user even when the site is not public and persists after global anonymous is off; drop `anonymous_enabled` from the logged-in path; anonymous can never hold Admin / Restrict / Delete Own (write-admission rule).
6. No guests (OPINION-ONLY); additive raw space permissions; Admin is not a View grant.
7. Nested groups per directory, via sub-groups; one AD directory with nesting is fine; Jira does not aggregate across directories (JRASERVER-79262).
8. Jira: Browse AND level; level holders as above; sub-tasks inherit; out-of-scheme level -> nobody; JRASERVER-38511 is a check-vs-search mismatch, keep J18's check answer, note in the world header.
9. Jira archiving: archived project viewable by nobody; archived issues by direct link and Browse Archive / Browse Project Archive holders; out of search.
10. Confluence archived spaces: viewable by link under normal space permissions; out of search unless selected.

## Still uncertain

- Page archiving on Confluence DC unsourced (404; Cloud only). Owner: space archiving or per-page? (asked 2026-12-06)
- Child-restriction intersection with ancestor: inferred from "lowest wins", no explicit sentence.
- Super-user edit on an unrestricted page: old sources say no edit at all; owner can check (Q-O3, asked 2026-12-06).
- Confluence "Can use" for confluence-users, Jira "Any logged in user", Jira application access: not in DC docs (COMMUNITY/REASONED).
- Jira DC nested-group doc not found.
- Whether CONFSERVER-28946's fix (7.4.10+) changed behaviour: current doc still states the widening; only a test on the owner's version settles it (Q-O8).
- C16, C17, C20, J11, J12 not re-fetched.
- Confluence Admin outside the group: no content access per the KB table; whether they can grant themselves access rests on "Confluence administrators aren't necessarily space administrators."
