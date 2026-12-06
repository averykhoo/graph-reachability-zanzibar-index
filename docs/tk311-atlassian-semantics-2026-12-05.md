# TK-311: Atlassian Confluence + Jira permission semantics, from the documentation (2026-12-05)

FROZEN 2026-12-06 (session 2026-12-05c, TK-307): TK-311 is closed; the body is as-of 2026-12-05. Corrections are appended dated at the top, never edited into the body.

**Status: FROZEN 2026-12-06 (TK-311 closed)**; it was an ACTIVE-PLAN (docs/README.md §3), opened 2026-12-05 for `TK-311`. The body is
provenance, not living status; corrections are appended dated at the top of § Corrections;
FROZEN 2026-12-06 (TK-311 closed). Written by a read-only research subagent (claude-opus-5-5) of
session 2026-12-05a. All sections filled 2026-12-05.

## Corrections

> **2026-12-06 (TK-323):** the Cloud-shaped rules here are superseded for the fixtures by Data Center semantics; see `docs/tk323-dc-fixtures-build-2026-12-06.md` and `docs/tk323-dc-permission-research-2026-12-06.md`.

### Corrections 2026-12-05c (TK-311 build verify, F2)

- **§4 / the probe line below (`w4 ... twoStrata=False` for the draft confluence):** MEASURED 2026-12-05c by `tests/test_tk311_atlassian_fixtures.py::test_w4_fragment_report_for_both_fixtures`: the shipped confluence v2 PASSES `twoStrata` and fails only `computedOrDirect` and `computedOnlyOperands`. The earlier expectation that it fails twoStrata is superseded.
- **§6.2 row J13:** the basis cell now reads DOC (after D6), agreeing with the totals line and with `tests/atlassian_worlds.py`. No expected value changed.

### Corrections 2026-12-05 (verify)

An independent verifier (`docs/tk311-atlassian-semantics-verify-2026-12-05.md`, verdict
SOUND-WITH-FIXES) found the defects below. Each is fixed in place in the body, marked
`[corrected 2026-12-05 verify, Dn]` where it was fixed, so the doc is consistent with the drafts it
describes. The body was edited in place, not only appended, because the doc was not yet committed
and the coordinator asked for the fixes there.

- **D1 R-J10 / J27 encoded a documented BUG.** S16's passage ends "This is a known bug."
  (JRACLOUD-71397; READ by the verifier, not re-fetched by this agent). R-J10 is relabelled as
  documented bug behaviour; J27 stays in the table marked BUG-DEPENDENT and EXCLUDED from the
  default expectations (`scen.py::EXCLUDED`); the `issue_dependent_browse` / `can_see_project` arm
  is REMOVED from the default `jira.fga` draft. If it is ever shipped for bug-compatibility, gate
  it on "logged into your site" (an Atlassian-site login, which the draft does not model), not on
  `licensed` (Jira product access): the earlier note gated it on the wrong thing.
- **D2 § 5.3 was empty** (the assembling `sed` dropped every line after `model`). Fixed: § 5.3 now
  holds the current (v2) Confluence draft, and § 5.3b holds the 66-line v1 draft the verifier
  re-ran, byte for byte, as the record of what § 4's probe first ran on.
- **D3 R-J11 quote misattributed.** "ensures only users who are assigned to this security level may
  view the issue" comes from the Jira DC 11.2 page "Restricting issues to project roles" (now
  source S25), not from S12. Re-cited; the rule also stands on S18 and on S11's Browse
  description ("except for the issues that have been restricted via issue-level security",
  verifier READ).
- **D4 J16/J17 did not exercise R-J16.** ST1 had no link to I3. Added `ticket.parent: [ticket]` and
  the tuple `ticket:I3 parent ticket:ST1`; ST1 carries the app-copied level L2. The rows now say
  honestly what they test: that the COPIED level is enforced (§ 5.2 write convention). The copy
  itself is a write-side rule no check can see; Q-J2 still stands.
- **D5 Open call 2 stated one failure direction.** Rewritten with both: the `but not` flag form
  fails OPEN on a missed restrict (flag add) and closed on a missed unrestrict; the marker form
  fails CLOSED on create-without-marker and OPEN on a missed restrict of an existing page (marker
  delete). So restricting an existing page fails open in BOTH forms if the op is missed.
  **Coordinator decision (PROVISIONAL, 2026-12-05): the fixture uses the marker / `and` form**,
  because it matches DEC-25's positive-recursion design and fails closed on the create path; the
  app must make the restrict-existing-page write (delete marker + write lists) atomic. The
  Confluence draft is now v2 in that form.
- **D6 labels.** Under-claims fixed to DOC: R-C9 (S1 verbatim "even if the page restriction
  prevents them from viewing the page"), R-C20 (S1 "published and unpublished (draft) pages"),
  R-J12 (S15 "(within the bounds of the project's permissions)"), C9 (R-C10 alone denies), C19
  (S1 "they'll be able to see and edit that page"), C35 (S7 "can't edit pages by default"). Q-C1
  weakened: S1's "(unless there are further restrictions on the child pages)" supports the
  intersection. Overreach fixed: R-C5 now says roles are assigned to groups and user classes (S5);
  individual users UNVERIFIED in S5's wording. The S3 permission label "Manage user access to
  content" is marked UNVERIFIED (the verifier's fetch named it "Manage access to individual
  content").
- **D7 public view lacked product access; C32 did not discriminate; restriction modes mixed.**
  `space.public_view` now ANDs `can_use_or_anonymous from organization` (product access, or the
  anonymous subject), per S10 "Guests can't use Confluence at all without space access" (verifier
  READ) and R-C1. New row C41 (frank, no product access, on public P1: DENY) makes C32
  discriminating. The world's restricted pages (B, C, G, H, P2, BL1) now use the Cloud
  "Restricted" mode (Can view people are not editors); the DC "view restriction, editing open"
  mode moved under Open call 4, which is now an OWNER question (pending).
- **D8 `scen.py` exited 0 on mismatches.** It now exits 1 on any mismatch. Re-run and the four
  sabotages with literal rc values are in § 6.4.

## 0. Provenance labels

- **DOC**: a quoted sentence from an Atlassian page, with its URL (fetched 2026-12-05).
- **REASONED**: inference by this agent from DOC rules or from the repo's code.
- **UNVERIFIED**: not found in the docs, or the docs are silent/ambiguous.
- **READ**: first-hand read of a repo file/symbol on 2026-12-05.

## 1. Sources

All fetched 2026-12-05 by this agent (WebFetch / WebSearch; the REST page by `curl` into a temp
dir outside the repo, then `grep`). Quotes are as returned by the fetch tool, which paraphrases
long passages and caps a quote near 125 characters: every quote below is a sentence the tool
marked as exact, and a short one. Where only a paraphrase was available, the claim is labelled
REASONED or UNVERIFIED, not DOC. Versions: Confluence DC pages are 11.1, Jira DC pages 11.3 (one
older Jira DC page named where used); Cloud pages carry no version.

| key | URL | product |
|---|---|---|
| S1 | https://confluence.atlassian.com/doc/page-restrictions-139414.html | Confluence DC 11.1 |
| S2 | https://support.atlassian.com/confluence-cloud/docs/add-or-remove-page-restrictions/ | Confluence Cloud |
| S3 | https://support.atlassian.com/confluence-cloud/docs/what-are-space-permissions/ | Confluence Cloud (roles model) |
| S4 | https://support.atlassian.com/confluence-cloud/docs/what-are-user-classes/ | Confluence Cloud |
| S5 | https://support.atlassian.com/confluence-cloud/docs/faq-role-based-access-in-confluence/ | Confluence Cloud |
| S6 | https://support.atlassian.com/confluence-cloud/docs/make-a-space-public-with-anonymous-access/ | Confluence Cloud |
| S7 | https://confluence.atlassian.com/doc/global-permissions-overview-138709.html | Confluence DC 11.1 |
| S8 | https://confluence.atlassian.com/doc/space-permissions-overview-139521.html | Confluence DC 11.1 |
| S9 | https://support.atlassian.com/confluence-cloud/docs/bypass-access-restrictions-on-a-page-with-admin-key/ | Confluence Cloud |
| S10 | https://support.atlassian.com/confluence-cloud/docs/assign-space-access-to-guests/ | Confluence Cloud |
| S11 | https://confluence.atlassian.com/adminjiraserver/managing-project-permissions-938847145.html | Jira DC 11.3 |
| S12 | https://confluence.atlassian.com/adminjiraserver/configuring-issue-level-security-938847117.html | Jira DC 11.3 |
| S13 | https://developer.atlassian.com/cloud/jira/platform/rest/v2/api-group-permission-schemes/ (holder `type` list, read from the page's embedded OpenAPI text) | Jira Cloud REST |
| S14 | https://support.atlassian.com/jira-cloud-administration/docs/how-permissions-interact-with-each-other/ | Jira Cloud |
| S15 | https://confluence.atlassian.com/jiracoreserver/permissions-overview-939937977.html | Jira Core DC 9.12 |
| S16 | https://support.atlassian.com/jira-cloud-administration/docs/permissions-for-classic-projects/ | Jira Cloud |
| S17 | https://support.atlassian.com/jira-cloud-administration/docs/grant-users-access-to-security-levels-in-a-work-item-security-scheme/ | Jira Cloud |
| S18 | https://support.atlassian.com/jira-service-management-cloud/docs/create-security-levels-for-issues | Jira Cloud (JSM docs tree) |
| S19 | https://confluence.atlassian.com/spaces/JIRA051/pages/296095703/Configuring+Issue-level+Security | Jira 5.1 (old; via search snippet only) |
| S20 | https://support.atlassian.com/jira-cloud-administration/docs/manage-project-permissions/ | Jira Cloud |
| S21 | https://jira.atlassian.com/browse/JRACLOUD-38511 | Jira Cloud bug (search title only) |
| S22 | https://jira.atlassian.com/browse/CONFCLOUD-21761 | Confluence Cloud bug (search title only) |
| S23 | https://support.atlassian.com/jira/kb/permissions-made-simple-for-jira-server/ | Jira Server KB |
| S24 | https://support.atlassian.com/jira/kb/limit-users-to-only-browse-issues-assigned-to-reported-by-them-in-jira-cloud/ | Jira Cloud KB |
| S25 | https://confluence.atlassian.com/adminjiraserver112/restricting-issues-to-project-roles-1688896819.html | Jira DC 11.2 [added 2026-12-05 verify, D3] |

Not used as evidence (community posts): community.atlassian.com threads surfaced by searches.
Terminology note (DOC, S14/S16/S18): Jira Cloud now says *space* for project and *work item* for
issue ("Browse spaces"); this doc keeps the DC words *project* / *issue*.

## 2. Confluence rules (R-C*)

Each rule: statement, provenance, Cloud/DC note. "Can view a page" below is the page-level
read decision; "space permission" means a DC space permission or the Cloud role permission of
the same meaning (S3 maps them: "View content", "Create content", "Edit content", ...).

**Product / site layer**

- **R-C1 Product access gates everything for a logged-in user.** DOC (S7, DC): Can Use "is the
  most basic permission that allows users to log in to this Confluence site." Cloud: product
  access is granted in admin.atlassian.com; the user class "All Confluence users ... represents
  all users who have access to Confluence" (S4, DOC). REASONED: a user who has lost product
  access is denied every content check even if a space grant to them still exists (grants are
  not revoked by product-access removal; the check must AND them).
- **R-C2 Super-admin sees everything (DC only).** DOC (S7, DC): members of
  `confluence-administrators` can "access all spaces" and "access all pages, including pages
  with view restrictions." Cloud has no equivalent standing grant: org/site admins on Premium
  and Enterprise use *admin key*, which "allows organization admins to access restricted
  content" (S9, DOC), is temporary, audited and plan-gated. Neither the DC global permission
  "Confluence Administrator" nor "System Administrator" is said to grant content access (S7,
  REASONED from silence; UNVERIFIED).

**Space layer**

- **R-C3 Space permissions are additive across direct, group and class grants.** DOC (S8, DC):
  "Space permissions are additive." DOC (S5, Cloud): "Space access is additive." and "A person
  can receive access directly and through groups, teams, or user classes." DOC (S4): "if users
  have multiple sources of access, the permissions add together." There are no deny grants at
  the space layer (REASONED from the additive wording and the absence of any deny option).
- **R-C4 Space view is the floor for any content in the space.** DOC (S1, DC): "Restrictions
  don't override a person's space permission." DOC (S2, Cloud): open content is available to
  "everyone who has at least view access to the space a content item lives in". DC: "View
  gives you permission to access the content in this space, and see it in the space directory"
  (S8, DOC).
- **R-C5 Cloud roles bundle space permissions.** DOC (S3): "Confluence has four default roles,
  as well as the ability to define custom roles." Admin "Manages everything in the space",
  Manager "Manages people and content, but not space settings", Collaborator "Creates and
  edits content", Viewer "Views and comments on content" (S5, DOC). The exact permission set of
  each role is shown only in screenshots (S3): UNVERIFIED which roles hold "Manage user access
  to content" (and that label itself is UNVERIFIED: the verifier's fetch of S3 named it "Manage
  access to individual content") [corrected 2026-12-05 verify, D6]. REASONED: every default role
  includes View content (each description involves viewing). Roles can be assigned to groups and
  user classes (S5, DOC); to individual users is UNVERIFIED in S5's wording (the draft allows it,
  as S3's "Add, update, or remove access for users, groups, user classes, and apps" suggests)
  [corrected 2026-12-05 verify, D6]. Custom roles
  (S3) are a site-defined bundle: modelled as more role relations, no new semantics.
- **R-C6 Editing needs a space edit permission.** DOC (S8, DC): "Add page gives you permission
  to create new pages and edit existing pages in this space (assuming the page is not
  restricted ..." DOC (S2, Cloud): "if someone lacks space-level permission to edit content,
  then that person won't be able to edit this content". Cloud splits "Edit content" out of
  "Create content" (S3, DOC).
- **R-C7 Anonymous access needs BOTH the site switch and a space grant (Cloud; new sites).**
  DOC (S6): "anonymous access must be enabled at the site level for anonymous users to
  successfully access any space"; "Anonymous users start with no access and must be manually
  given access."; anonymous users can be granted "the default Viewer and Collaborator roles";
  with space access they "have access to all open content within the space". Old Cloud sites
  without "Enforce site-level control" let space admins grant it alone (S6, paraphrase):
  REASONED as a site flag that is ON in the model. DC: the global "Anonymous" Can Use permission
  plays the site-switch role (UNVERIFIED: the DC page S7 does not cover it; the linked DC page
  404'd on 2026-12-05).
- **R-C8 Guests are single-space users, plus anonymous spaces.** DOC (S10): "Guests can only
  have access to one space at a time."; "Any guest that has access to Confluence can access any
  spaces on that site that allow anonymous users."; "Some space permissions cannot be granted
  to guests." Whether a guest is in the "All Confluence users" class is not stated (S4/S10
  silent): UNVERIFIED. The one-space limit is an admission rule on writes (the app refuses a
  second space grant), not a check-time rule: REASONED.
- **R-C9 Space admins can manage restrictions on pages they cannot see, but do not see them.**
  DOC (S8, DC): space admins can "manually remove page restrictions (including on pages they
  can't see)". DOC (S1, DC, verbatim per the verifier): "Users with "Admin" permissions in a
  space, or users with the System Administrator global permission can remove restrictions from
  pages, even if the page restriction prevents them from viewing the page." [corrected 2026-12-05
  verify, D6] So holding space Admin does NOT grant view of a view-restricted page.
  Cloud: "No one can view content they're restricted from viewing." (S3, DOC). "Manage user
  access to content" is the Cloud permission to manage restrictions (S3, DOC; exact label
  UNVERIFIED, see R-C5). Removing a
  restriction is a WRITE that changes the answer later; it is not a read bypass.

**Content layer: restrictions**

- **R-C10 A view restriction narrows to the listed users and groups.** DOC (S1, DC): "If you
  restrict viewing to a person or group, only they will be able to see that page and all its
  child pages". DOC (S1): "You can add restrictions for individuals or for Confluence groups."
  DOC (S2, Cloud): Restricted means "Only specific people can view or edit", "Even if people
  have permission at the space level to view and edit content"; people and groups are added
  with "Can edit" or "Can view". Cloud teams: "Teams are not supported in the unified sharing
  experience yet." (S2, DOC).
- **R-C11 View restrictions inherit to all descendants.** DOC (S1, DC): "View restrictions are
  inherited, which means a restriction applied to one page will cascade down to any child
  pages." DOC (S2, Cloud): "View restrictions added to the parent item or folder are inherited
  down to all content items nested under it." and "If someone can't view a parent content item
  or folder, they won't be able to view any child content items under it."
- **R-C12 Several view restrictions on the ancestor chain INTERSECT.** REASONED from R-C11
  applied at every level: to view page P you must be able to view P's parent, which needs its
  parent, and so on, and must also pass P's own list. The docs never say "intersect" in so many
  words (S1 is silent on combination, per the fetch); S2's "If someone can't view a parent ...
  they won't be able to view any child" applied recursively is the rule. DOC (S1): "Parent pages
  (higher up in the page hierarchy) can have their own view restrictions that may prevent people
  from viewing your page." DOC (S1, verifier READ): view restrictions cascade to child pages
  "(unless there are further restrictions on the child pages)", i.e. a child's own restriction
  applies ON TOP of the inherited one, which is the intersection. R-C12 is therefore DOC-supported,
  not only REASONED [corrected 2026-12-05 verify, D6].
- **R-C13 Being listed on a child does not lift a parent's restriction.** REASONED from R-C11
  plus S1 above; the DC page states it as a paraphrase (a parent's view restriction can keep a
  listed viewer from seeing a child page). Restrictions only narrow: DOC (S1) "Restrictions
  don't override a person's space permission."
- **R-C14 Edit restrictions do NOT inherit.** DOC (S1, DC): "Edit restrictions are not
  inherited, which means pages need to be restricted individually." DOC (S2, Cloud): "Edit
  permission is not inherited from content to content." and "Editing doesn't work this way."
- **R-C15 Edit restriction alone leaves viewing open.** DOC (S2, Cloud) general access
  "Anyone can view": "All editing is restricted to specific people." DOC (S1): you choose to
  limit "only who can Edit, or who can View and / or Edit".
- **R-C16 "Can edit" includes viewing at the page's own level.** DOC (S2): people are added with
  "Can edit" or "Can view"; DOC (S1, DC, short quote): listed editors are "able to see and edit
  that page, plus see its child pages." REASONED: so the page's own view list is the union of
  its view-listed and edit-listed principals. UNVERIFIED in Cloud wording beyond S2.
- **R-C17 Editing a page needs: viewing it (inherited view chain), the space edit permission,
  and passing the page's own edit restriction if it has one.** REASONED from R-C6, R-C11 (a
  page you cannot view you cannot open to edit) and R-C14/R-C15. DOC (S2): when restricted,
  people "can't view or edit this content unless they're explicitly listed in Specific access".
- **R-C18 Anonymous users are subject to restrictions.** DOC (S6): "Anonymous users are
  restricted from viewing content when its General access setting is Restricted to specific
  people." REASONED: anonymous cannot be named in a restriction list (lists hold people and
  groups, S1/S2), so a view-restricted page and all its descendants are closed to anonymous.
- **R-C19 Blog posts have no parent and inherit nothing.** DOC (S1, DC): "Blog posts don't have
  parents and can't inherit restrictions". Their own restrictions apply as for pages
  (REASONED).
- **R-C20 Restrictions apply to drafts too.** DOC (S1, verifier READ): "You can apply page
  restrictions to published and unpublished (draft) pages." [corrected 2026-12-05 verify, D6];
  drafts are out of scope for the fixture.
- **R-C21 Moving/deleting a parent changes inheritance.** Inheritance follows the CURRENT tree:
  S22's title "View page restriction of a child page will be lost once the parent page is
  removed" (Cloud bug, title only: UNVERIFIED as intended behaviour). REASONED: inheritance is
  read through the stored `parent` edge, so a move is a tuple rewrite; this is the churn case
  TK-316 benchmarks.
- **R-C22 Personal spaces are ordinary spaces with an owner.** DOC (S7, DC): Personal Space
  "Allows the user to create a personal space. The space key will be their username."
  REASONED/UNVERIFIED: the creator holds the space Admin permission; the permission semantics
  are those of any space. No separate rule in the model.

**Cloud vs DC differences that matter to the model**: R-C2 (DC super group sees all; Cloud
admin key is temporary), R-C5 (Cloud roles; DC raw permissions; both additive), R-C7 (site
switch), R-C8 (guests are Cloud only), and the Cloud split of Edit content from Create content.

## 3. Jira rules (R-J*)

Words: *project* = Cloud "space", *issue* = Cloud "work item" (S14/S16 use the new words).

- **R-J1 Product access is separate from, and needed beside, permissions.** DOC (S15, DC):
  permissions are distinct from "application access, which is controlled by groups that have
  Use access for an application." DOC (S13, Cloud REST): holder `applicationRole` is "Grant for
  users with access to the specified application". REASONED: a named grant (user, group, role,
  reporter, assignee, field) only takes effect for a user who has product access; the
  `anyone` holder is the one grant that reaches users without it (anonymous).
- **R-J2 Three layers: global, project (permission scheme), issue (security scheme).** DOC
  (S15): global permissions "apply to applications as a whole, not individual projects";
  project permissions are "Organized into permission schemes, these apply to projects"; issue
  security is "Organized into security schemes, these allow the visibility of individual issues
  to be adjusted."
- **R-J3 One permission scheme per project, shared across projects.** DOC (KB, "Permissions made
  simple", https://support.atlassian.com/jira/kb/permissions-made-simple-for-jira-server/,
  fetched 2026-12-05, key S23): "A single JIRA project can only have one permission scheme.
  However, a particular permission scheme can be used by a number of projects."
- **R-J4 Project roles: per-project membership of users and groups.** DOC (S23): "Project Roles
  are a flexible way to associate users and/or groups with particular projects." A scheme
  grant to a role reaches that role's members IN THE PROJECT being checked (REASONED from
  R-J3 + R-J4: one scheme, per-project membership).
- **R-J5 Permission grant holders.** DOC (S13, Cloud REST, holder `type` values, verbatim):
  `anyone` "Grant for anonymous users."; `applicationRole` "Grant for users with access to the
  specified application"; `assignee` "Grant for the user currently assigned to an issue.";
  `group` "Grant for the specified group"; `groupCustomField` "Grant for a user in the group
  selected in the specified custom field"; `projectLead` "Grant for a project lead.";
  `projectRole` "Grant for the specified project role"; `reporter` "Grant for the user who
  reported the issue."; `user` "Grant for the specified user"; `userCustomField` "Grant for a
  user selected in the specified custom field"; `sd.customer.portal.only` (JSM portal; out of
  scope). DC (S11) lists the same families including "The Anyone group to allow anonymous
  access". Cloud UI names "Any logged in user" (S20, DOC) and "Public" (S17 list); REASONED:
  "Any logged in user" = applicationRole with no specific app, "Public" = `anyone`
  (UNVERIFIED mapping; a community post says so, not a doc).
- **R-J6 Grants are additive within a permission.** REASONED: each permission is a list of
  holders; holding any one grants it; no deny entries exist in a permission scheme (S13's
  holder list has no negative type). The docs' "most specific applicable permission" (S14) is
  about which permission governs an ACTION (Assign vs Edit), not about denying.
- **R-J7 Browse Projects is the issue read permission.** DOC (S11, DC): "Permission to browse
  projects, use the Issue Navigator, and view individual issues". DOC (S16, Cloud): "The Browse
  spaces permission allows users to view a space, see its work items, and search for them."
- **R-J8 Most issue permissions require Browse too.** DOC (S11): "Many other permissions depend
  on this permission."; "the Work On Issues permission only works for users who also have the
  Browse Projects permission". DOC (S14, Cloud): "Almost all work item permissions" require
  Browse. REASONED: Edit, Assign, Transition, Comment are modelled as `<grant> and browse`.
- **R-J9 Create Issues does NOT require Browse.** DOC (S11): "Users with this permission don't
  need the Browse projects permission to create issues." (S11 adds that without Browse "they
  won't be able to see it", i.e. the created issue.)
- **R-J10 Issue-dependent holders on Browse: the issues stay hidden; the project-name leak is a
  documented BUG.** DOC (S16): granting Browse to the reporter, current assignee or user/group
  custom fields means "any user who is logged into your site can see the name of the space";
  those users still "cannot view the work items inside the space." The same passage ends "This is
  a known bug." (JRACLOUD-71397, verifier READ) [corrected 2026-12-05 verify, D1]. So the
  name leak is BUG behaviour, not semantics: the default draft does NOT encode it, and row J27
  is BUG-DEPENDENT and excluded. "Logged into your site" is a site login, not Jira product access:
  a bug-compat encoding would gate on a site-login relation the draft does not have, not on
  `licensed`.
  The KB https://support.atlassian.com/jira/kb/limit-users-to-only-browse-issues-assigned-to-reported-by-them-in-jira-cloud/
  (S24) says it is possible to "set the Browse Project permission to Assignee or Reporter" and
  recommends security levels instead because of bugs.
- **R-J11 A security level hides an issue from everyone not in the level.** DOC (S18, Cloud):
  users not assigned "won't be able to view those work items, even if they can access the rest
  of the space." DOC (S16): Browse works "unless work items have been hidden by work-level
  security settings." DC (S25, Jira DC 11.2 "Restricting issues to project roles"; re-cited 2026-12-05 verify, D3): the setup "ensures only users who are assigned to
  this security level may view the issue."
  DOC (S11, verifier READ): Browse covers issues "except for the issues that have been
  restricted via issue-level security" [added 2026-12-05 verify, D3].
- **R-J12 Level membership does not replace Browse: both are needed.** DOC-supported
  [corrected 2026-12-05 verify, D6]: S15 (verifier READ, quoted) places issue security "(within
  the bounds of the project's permissions)"; S16 makes Browse the permission to "see its work items" and
  the level only a hiding layer. No page found states "a level member without Browse cannot
  see the issue" in one sentence: settle by live differential (§ 7, Q-J1).
- **R-J13 No level set => project permissions decide.** DOC (S12, DC): if a level is not set on
  an issue "the project permissions will then be applied."; a scheme with no default makes the
  level "None" (anyone with Browse can see), S12/S18.
- **R-J14 Level holders.** DOC (S12, DC): individual users and groups, project roles, issue
  roles "'Reporter', 'Project Lead', and 'Current Assignee'", "'Anyone' (eg. to allow anonymous
  access)", and user/group picker custom fields. Cloud list (S17): space roles, application
  access, group, public, any logged in user, current assignee, reporter, group custom field
  value, space lead, single user, user custom field value. A level is a union of its holders
  (REASONED, R-J6 analogue).
- **R-J15 One level per issue.** S19 (Jira 5.1, search snippet): "Selecting one of these levels
  sets the security of the issue to this level. The issue will then only be accessible to
  members of that security level." UNVERIFIED for current versions (no current page states the
  cardinality; the field is single-valued in the UI, REASONED).
- **R-J16 Sub-tasks inherit their parent's security level.** DOC (S12, DC): "Sub-tasks will also
  inherit the security level of their parent issue." Which issue's reporter/assignee a
  reporter-type level holder is evaluated against for a sub-task is NOT stated (§ 7, Q-J2).
- **R-J17 Setting a level needs "Set Issue Security", and only to a level you belong to.** DOC
  (S12): users need "Set issue security"; S19 (old): "A person can only set an issue to a
  Security Level of which they are a member." This is a write-admission rule for the app, not a
  check-time rule (REASONED).
- **R-J18 Anonymous access through `anyone`.** DOC (S11): "The Anyone group to allow anonymous
  access"; S12 lets a level include "'Anyone'". S21 (Cloud bug title only): "Anonymous users
  can't browse the issues when they have Security Level granted to group Anyone": the
  documented behaviour (anonymous sees the issue) is what the fixture encodes; the bug is an
  open question (Q-J3).
- **R-J19 Jira admins administer, they do not automatically browse.** DOC (S16, Cloud): "Jira
  admins automatically inherit the Administer spaces permission." No page says administrators
  see every issue; UNVERIFIED whether Administer implies Browse. Not encoded as a bypass; no
  scenario row depends on it.
- **R-J20 Project lead** is a holder (`projectLead` "Grant for a project lead.", S13) distinct
  from Administer (S17: space lead "is not the same as the Administer spaces permission").
- **R-J21 Field-based holders (user/group picker fields) are per-issue stored facts.** DOC
  (S13): `userCustomField` "Grant for a user selected in the specified custom field". REASONED:
  each such field is an issue relation written from the field value; a field value change is a
  tuple rewrite.
- **R-J22 JSM customers** (`sd.customer.portal.only`, S13) see the portal, not Jira: out of
  scope here (not cheaply documented as a permission rule).

## 4. Expressibility in this repo's DSL

Grammar READ 2026-12-05 from `src/zanzibar/schema/parser.py` (`_RelationParser` docstring:
`expr := unit 'but not' unit | chain`, `chain := unit (OP unit)*` with one OP per level,
`leaf := type-restriction-list | REL | REL 'from' REL`), plus CLAUDE.md § Gotchas: tuplesets are
direct-only (`_validate_tuplesets_direct`), no userset tuplesets (TK108), no conditions
(`_reject_conditional_restriction`), comments on their own line only, no recursion through a
`but not` subtrahend (`_validate_stratified_negation`). The graph index today refuses any
recursion through a derived relation (`src/zanzibar/schema/boolean.py::_stratify` ->
`CyclicDerivedDependency`); the set engine and oracle evaluate it as a least fixpoint.

Labels: **EXPRESSIBLE-NOW** (both backends today), **NEEDS-TK-312** (positive recursion through
a derived relation: set engine + oracle serve it, the graph index refuses it until TK-312),
**NOT-EXPRESSIBLE** (no relation-tuple encoding), **WRITE-SIDE** (an admission rule the app
enforces on writes; not a check-time rule, so no schema should hold it), **OUT-OF-SCOPE**.

| rule | label | how / why |
|---|---|---|
| R-C1 | EXPRESSIBLE-NOW | `... and can_use from organization` |
| R-C2 | EXPRESSIBLE-NOW (DC) / NOT-EXPRESSIBLE (Cloud admin key) | DC: `or super_admin from home_space`. Cloud admin key is a temporary, audited session elevation: time-based; an app could approximate it with a stored tuple it deletes after the timeout, but the timeout itself is outside the model |
| R-C3 | EXPRESSIBLE-NOW | unions over `[user, group#member, organization#member]` |
| R-C4 | EXPRESSIBLE-NOW | `space.can_view_pages` is the base of `page.can_view` |
| R-C5 | EXPRESSIBLE-NOW | one relation per role; role -> permission mapping is fixed in the schema, so a NEW custom role (S3, up to 10 per site) means a schema change (schemas are static here: CLAUDE.md § Layout, "a new schema means a new store/index") |
| R-C6 | EXPRESSIBLE-NOW | `space.can_edit_pages` |
| R-C7 | EXPRESSIBLE-NOW | `anonymous_open and anonymous_enabled from organization`, both wildcards over `user` and `anonymous` |
| R-C8 | EXPRESSIBLE-NOW (check) + WRITE-SIDE (one space) | guest = `organization.guest`; the one-space limit is a write cardinality the app enforces |
| R-C9 | EXPRESSIBLE-NOW | `can_manage_restrictions` does not read `can_view`; no admin term in `can_view` |
| R-C10 | EXPRESSIBLE-NOW | marker form (v2): `view_ok: view_open or view_listed`, `view_open` written on unrestricted pages [corrected 2026-12-05 verify, D5] |
| R-C11 | NEEDS-TK-312 | `can_view from parent` inside the derived `page.can_view`: unbounded-depth positive recursion. A depth-k unrolled schema (`can_view_1..k`) is expressible now but wrong past depth k |
| R-C12 | NEEDS-TK-312 | same recursion: each level ANDs its own `view_ok` |
| R-C13 | NEEDS-TK-312 | same recursion |
| R-C14 | EXPRESSIBLE-NOW | `edit_ok` reads only the page's own marker/list (but it sits in a schema that is recursive overall, so the whole fixture is graph-refused until TK-312) |
| R-C15 | EXPRESSIBLE-NOW | separate `edit_open` marker |
| R-C16 | EXPRESSIBLE-NOW | `view_listed: restricted_viewer or restricted_editor` |
| R-C17 | NEEDS-TK-312 | `can_edit: can_view and ...` reads the recursive `can_view` |
| R-C18 | EXPRESSIBLE-NOW | markers carry `anonymous:*`; lists never hold `anonymous` (descendants via R-C11) |
| R-C19 | EXPRESSIBLE-NOW | `blogpost` type with no `parent` |
| R-C20 | OUT-OF-SCOPE | drafts |
| R-C21 | NEEDS-TK-312 | a move is a `parent` tuple rewrite; the answer follows through the recursion |
| R-C22 | EXPRESSIBLE-NOW | an ordinary space |
| R-J1 | EXPRESSIBLE-NOW | `... and licensed` (`member from organization`) |
| R-J2 | EXPRESSIBLE-NOW | three object types |
| R-J3 | EXPRESSIBLE-NOW | `project.scheme: [permission_scheme]`; a scheme change is one tuple, shared by all projects using it |
| R-J4 | EXPRESSIBLE-NOW | one relation per role on `project`, ANDed with the scheme's role flag. Same caveat as R-C5: a NEW project role means a schema change |
| R-J5 | EXPRESSIBLE-NOW | named holders as direct grants; issue-role holders as `[user:*]` flags ANDed with `reporter` / `assignee` / `lead`. `anyone` = `[user:*, anonymous:*]`; "any logged in user" = `organization#member` |
| R-J6 | EXPRESSIBLE-NOW | unions |
| R-J7 | EXPRESSIBLE-NOW | `ticket.browse` |
| R-J8 | EXPRESSIBLE-NOW | `can_edit: can_view and edit_grantee` |
| R-J9 | EXPRESSIBLE-NOW | `project.can_create` does not read `viewer` |
| R-J10 | EXPRESSIBLE-NOW (issue part); name leak NOT ENCODED (documented bug) | `ticket.browse` reporter/assignee arms; the bug's `can_see_project` arm was removed from the default draft [corrected 2026-12-05 verify, D1] |
| R-J11 | EXPRESSIBLE-NOW | `has_level but not level_member` |
| R-J12 | EXPRESSIBLE-NOW | `can_view: browse but not level_blocked` (AND, not OR) |
| R-J13 | EXPRESSIBLE-NOW | no `has_level` flag -> nothing subtracted |
| R-J14 | EXPRESSIBLE-NOW | `level_member` union incl. role / reporter / assignee flags read against the issue |
| R-J15 | WRITE-SIDE | single-valued field: the app writes at most one `security_level` tuple per issue |
| R-J16 | EXPRESSIBLE-NOW (with an app copy) | the app writes the parent's level onto the sub-task; `ticket.parent` is stored but not read [corrected 2026-12-05 verify, D4]. Reading it through a `parent` link on the same `ticket` type would be a derived self-cycle (NEEDS-TK-312); a separate `subtask` type avoids the cycle but needs Q-J2 answered first |
| R-J17 | WRITE-SIDE | who may SET a level |
| R-J18 | EXPRESSIBLE-NOW | `anonymous:*` in `browse_public` and in level `member` |
| R-J19 | EXPRESSIBLE-NOW (by omission) | no admin bypass encoded; UNVERIFIED |
| R-J20 | EXPRESSIBLE-NOW | `lead and browse_to_lead from scheme` |
| R-J21 | EXPRESSIBLE-NOW | one `[user]` / `[group#member]` relation per picker field + scheme flag (same shape as reporter); not in the draft, shape identical to `reporter` |
| R-J22 | OUT-OF-SCOPE | JSM portal |

**Counts (one primary label per rule; 44 rules, R-C1..22 and R-J1..22):** EXPRESSIBLE-NOW
35 (Confluence 16, Jira 19, counting R-C2, R-C8 and R-J16 by their check-time part), NEEDS-TK-312
5 (R-C11, R-C12, R-C13, R-C17, R-C21: all one feature, the page-tree recursion), NOT-EXPRESSIBLE 0
as a primary label (partial: R-C2's Cloud admin key, time-based), WRITE-SIDE 2 (R-J15, R-J17;
plus R-C8's one-space part), OUT-OF-SCOPE 2 (R-C20, R-J22). Nothing documented needs attributes
or conditions except the admin-key timeout.

**READ 2026-12-05 (temp-dir probe, `check.py`, production parser + oracle parser + graph compile
+ `w4_fragment_report`, env `graph-reachability-zanzibar-index`, rc=0):**
- draft `confluence.fga` (v1 and, re-run 2026-12-05 after the verify fixes, v2 alike): product
  parse OK, oracle parse OK, graph compile REFUSED
  `CyclicDerivedDependency derived relations form a dependency cycle: [('page', 'can_view')]`;
  w4 `computedOrDirect=False, computedOnlyOperands=False, twoStrata=False`.
- draft `jira.fga`: product parse OK, oracle parse OK, graph compile OK, no warnings; w4 also
  out of fragment (`computedOrDirect`, `computedOnlyOperands`, `twoStrata` False). So Jira is a
  graph-servable boolean schema today, outside the proved fragment.

## 5. Draft fixtures

Proposals only: nothing under `tests/` was edited. Both drafts were parsed and run against the
scenario table by the oracle in a temp dir (§ 6, "Instrument check").

### 5.1 What depends on the current `tests/fga_schemas/confluence.fga` (READ 2026-12-05, grep)

- `tests/test_integration.py::test_integration_confluence` loads it, writes `user u1 member
  group g1`, `group g1#member member organization org1`, `organization org1 organization space
  s1`, `space s1 space page p1`, and asserts `can_view_pages` on `space:s1` and `can_view` on
  `page:p1`. Its `backend` fixture is `GraphIndexBackend` only (`tests/test_integration.py::backend`).
  The draft keeps every one of those names, but the old test's tuples no longer grant: the
  old fixture gave every organization member space view (`member from organization`), and
  the documented model needs a space ROLE grant on top of product access (R-C1, R-C4,
  R-C5). Under the draft `can_view_pages(u1, s1)` and `can_view(u1, p1)` are both **False**
  (READ 2026-12-05: the test's four tuples through `tests/oracle.py::Oracle` printed
  `False False`). The old toy was not wrong about its own semantics; it did not model
  Confluence.
  The test also runs the graph index, which REFUSES the recursive draft at compile. Either
  way the test must change with the fixture.
- `tests/test_boolean_compile.py::ALL_FIXTURES` and `tests/test_schema_shapes.py::KNOWN_SUBSUMED`
  name it (the subsumption register is computed from features; a richer fixture will likely
  stop being "subsumed": REASONED).
- Directory-glob consumers that will pick up ANY new or changed `.fga` and (REASONED from
  their code, not run) compile it for the graph index or feed it to conformance:
  `tests/test_compile_snapshot.py::ALL_FIXTURES` (golden `tests/snapshots/compiled_ruleset/confluence.fga.txt`
  exists), `tests/test_schema.py::_FGA_DIR`, `tests/test_bulk_build.py::_FGA_DIR`,
  `tests/test_p23_parser_refusal_parity.py::_SEED_DIR`, `tests/test_tk123_call_forms.py::FGA`,
  `formal/conformance/test_conformance_leaf_rules.py` (floor: fixture count `>=` 15 on
  2026-10-14), `formal/conformance/test_conformance_state.py`,
  `formal/conformance/test_leaf_namespace_correspondence.py`. A graph-refused fixture in the
  directory is therefore a gate-wide change, not a one-test change (§ Open calls).
- No test references `project` / `ticket` in `confluence.fga` (grep of `tests/` for the file
  name returns only the three files above). The draft below drops them: Jira moves to
  `jira.fga`, where `project` / `ticket` / `project.viewer` / `ticket.can_view` /
  `ticket.project` keep their names. `organization.can_create_page` / `can_create_project` are
  kept in the Confluence draft for name continuity only.
- Trap seen in the instrument check: storing `space` on EVERY page lets a child bypass its
  parent's restriction (the union arm `can_view_pages from space` is reachable on the child).
  So in the draft `page.space` is stored ONLY on top-level pages, and `page.home_space` (every
  page) is used for edit/admin lookups. Sabotage that swaps `space` for `home_space` in
  `can_view` turned C8 and C11 red (literal output in § 6).

### 5.2 Write conventions the drafts assume (REASONED)

[rewritten 2026-12-05 verify, D5/D7]

- Confluence (v2, marker form; coordinator decision PROVISIONAL 2026-12-05, Open call 2): every
  page is CREATED with `view_open` and `edit_open` (`user:*` and `anonymous:*` each), and those
  markers are deleted when a restriction is applied. Cloud "Restricted: Only specific people can
  view or edit" = no markers; Can view people in `restricted_viewer`, Can edit people in
  `restricted_editor`. "Anyone can view, some can edit" = `view_open` kept, `edit_open` deleted,
  editors in `restricted_editor`. **Restricting an existing page must be ONE atomic write on the
  app side** (delete marker + write lists): a missed marker delete leaves the page open in this
  form, exactly as a missed flag add did in the v1 form. A page created without its markers is
  invisible to everyone but `super_admin` (fails closed). Anonymous is the single subject
  `anonymous:visitor`; the site writes `anonymous:* anonymous_visitor organization:<site>` always,
  and `anonymous_enabled` when the site switch is on.
- Jira: a permission-scheme grant to a project role or issue role writes a `[user:*]` flag on
  the scheme; to a user/group/"any logged in user" writes the holder; to "anyone" writes
  `user:*` and `anonymous:*` to `browse_public`. Roles are relations on `project`. An issue with
  a level writes `has_level` (`user:*`, `anonymous:*`) and one `security_level` tuple; a
  sub-task stores `parent` and gets its parent's level copied (R-J16).
- The v1 Confluence draft (§ 5.3b) used the opposite convention: default open, a
  `view_restricted` / `edit_restricted` flag written only on restricted pages, and
  `view_restricted but not view_listed`. Its failure directions are the mirror image (Open call 2).

### 5.3 Draft `confluence.fga` (v2: marker form, `can_use` on public view) [corrected 2026-12-05 verify, D2/D5/D7]

```
model
  schema 1.1

type user

type anonymous

type group
  relations
    define member: [user, group#member]

# The Confluence site. "organization" is kept from the old fixture's name.
type organization
  relations
    define member: [user, group#member]
    define guest: [user]
    define can_use: member or guest
    define anonymous_visitor: [anonymous:*]
    define can_use_or_anonymous: can_use or anonymous_visitor
    define admin: [user]
    define anonymous_enabled: [user:*, anonymous:*]
    define can_create_page: member
    define can_create_project: member

type space
  relations
    define organization: [organization]
    define admin_role: [user, group#member, organization#member]
    define manager_role: [user, group#member, organization#member]
    define collaborator_role: [user, group#member, organization#member]
    define viewer_role: [user, group#member, organization#member]
    define anonymous_open: [user:*, anonymous:*]
    define role_view: (admin_role or manager_role or collaborator_role or viewer_role) and can_use from organization
    define public_view: anonymous_open and anonymous_enabled from organization and can_use_or_anonymous from organization
    define super_admin: admin from organization
    define can_view_pages: role_view or public_view or super_admin
    define can_edit_pages: (admin_role or manager_role or collaborator_role) and can_use from organization
    define can_manage_restrictions: (admin_role or manager_role) and can_use from organization

# Marker form: view_open / edit_open are written on every page whose view / edit is NOT
# restricted, and deleted when a restriction is applied (atomically with the list writes).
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
    define can_manage_restrictions: can_manage_restrictions from home_space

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
    define can_edit: can_view and can_edit_pages from space and edit_ok
```

### 5.3b Draft `confluence.fga` v1, as first written and re-run by the verifier (66 lines, byte for byte)

Kept as the record of what § 4's first probe and the verifier ran on; superseded by § 5.3.

```
model
  schema 1.1

type user

type anonymous

type group
  relations
    define member: [user, group#member]

# The Confluence site. "organization" is kept from the old fixture's name.
type organization
  relations
    define member: [user, group#member]
    define guest: [user]
    define can_use: member or guest
    define admin: [user]
    define anonymous_enabled: [user:*, anonymous:*]
    define can_create_page: member
    define can_create_project: member

type space
  relations
    define organization: [organization]
    define admin_role: [user, group#member, organization#member]
    define manager_role: [user, group#member, organization#member]
    define collaborator_role: [user, group#member, organization#member]
    define viewer_role: [user, group#member, organization#member]
    define anonymous_open: [user:*, anonymous:*]
    define role_view: (admin_role or manager_role or collaborator_role or viewer_role) and can_use from organization
    define public_view: anonymous_open and anonymous_enabled from organization
    define super_admin: admin from organization
    define can_view_pages: role_view or public_view or super_admin
    define can_edit_pages: (admin_role or manager_role or collaborator_role) and can_use from organization
    define can_manage_restrictions: (admin_role or manager_role) and can_use from organization

type page
  relations
    define space: [space]
    define parent: [page]
    define home_space: [space]
    define owner: [user]
    define view_restricted: [user:*, anonymous:*]
    define edit_restricted: [user:*, anonymous:*]
    define restricted_viewer: [user, group#member]
    define restricted_editor: [user, group#member]
    define view_listed: restricted_viewer or restricted_editor
    define view_blocked: view_restricted but not view_listed
    define edit_blocked: edit_restricted but not restricted_editor
    define can_view: ((can_view from parent or can_view_pages from space) but not view_blocked) or super_admin from home_space
    define can_edit: can_view and (can_edit_pages from home_space but not edit_blocked)
    define can_manage_restrictions: can_manage_restrictions from home_space

type blogpost
  relations
    define space: [space]
    define view_restricted: [user:*, anonymous:*]
    define edit_restricted: [user:*, anonymous:*]
    define restricted_viewer: [user, group#member]
    define restricted_editor: [user, group#member]
    define view_listed: restricted_viewer or restricted_editor
    define view_blocked: view_restricted but not view_listed
    define edit_blocked: edit_restricted but not restricted_editor
    define can_view: (can_view_pages from space but not view_blocked) or super_admin from space
    define can_edit: can_view and (can_edit_pages from space but not edit_blocked)
```

### 5.4 Draft `jira.fga` [corrected 2026-12-05 verify, D1/D4: `can_see_project` arm removed, `ticket.parent` added]

```
model
  schema 1.1

type user

type anonymous

type group
  relations
    define member: [user, group#member]

# The Jira site. member = Jira product (application) access.
type organization
  relations
    define member: [user, group#member]

# A permission scheme, shared by every project that uses it (R-J3). Per permission:
# named holders, the `anyone` holder, and one flag per project role / issue role.
type permission_scheme
  relations
    define browse_grant: [user, group#member, organization#member]
    define browse_public: [user:*, anonymous:*]
    define browse_to_administrators: [user:*]
    define browse_to_developers: [user:*]
    define browse_to_users: [user:*]
    define browse_to_lead: [user:*]
    define browse_to_reporter: [user:*]
    define browse_to_assignee: [user:*]
    define edit_grant: [user, group#member, organization#member]
    define edit_to_developers: [user:*]
    define edit_to_reporter: [user:*]
    define edit_to_assignee: [user:*]
    define create_grant: [user, group#member, organization#member]
    define create_to_developers: [user:*]

type project
  relations
    define organization: [organization]
    define scheme: [permission_scheme]
    define lead: [user]
    define role_administrators: [user, group#member]
    define role_developers: [user, group#member]
    define role_users: [user, group#member]
    define licensed: member from organization
    define browse_named: browse_grant from scheme or (role_administrators and browse_to_administrators from scheme) or (role_developers and browse_to_developers from scheme) or (role_users and browse_to_users from scheme) or (lead and browse_to_lead from scheme)
    define viewer: (browse_named and licensed) or browse_public from scheme
    define browse_to_reporter: browse_to_reporter from scheme
    define browse_to_assignee: browse_to_assignee from scheme
    define edit_to_reporter: edit_to_reporter from scheme
    define edit_to_assignee: edit_to_assignee from scheme
    define edit_named: edit_grant from scheme or (role_developers and edit_to_developers from scheme)
    define create_named: create_grant from scheme or (role_developers and create_to_developers from scheme)
    define can_create: create_named and licensed

# A security level. Level objects belong to a security scheme, which can be shared, so
# project-role holders are flags read against the ISSUE's project (R-J14).
type security_level
  relations
    define member: [user, group#member, organization#member, user:*, anonymous:*]
    define to_developers: [user:*]
    define to_reporter: [user:*]
    define to_assignee: [user:*]

type ticket
  relations
    define project: [project]
    define parent: [ticket]
    define reporter: [user]
    define assignee: [user]
    define security_level: [security_level]
    define has_level: [user:*, anonymous:*]
    define reporter_browse: reporter and browse_to_reporter from project
    define assignee_browse: assignee and browse_to_assignee from project
    define browse: viewer from project or ((reporter_browse or assignee_browse) and licensed from project)
    define level_member: member from security_level or (role_developers from project and to_developers from security_level) or (reporter and to_reporter from security_level) or (assignee and to_assignee from security_level)
    define level_blocked: has_level but not level_member
    define can_view: browse but not level_blocked
    define edit_grantee: (edit_named from project and licensed from project) or (reporter and edit_to_reporter from project) or (assignee and edit_to_assignee from project)
    define can_edit: can_view and edit_grantee
```

## 6. Scenario table (documentation-derived expected values)

The expected column is derived from the rules in §§ 2-3 (each of which cites its source), NOT
from either backend or the oracle. Rows whose rule is REASONED rather than DOC say so in the
"basis" column; a row resting on an UNVERIFIED rule is marked and is a live-differential
candidate (§ 7). Each row's tuples are in the fixed world below (§ 6.3 has them as
`subject relation object` lines, ready to transcribe).

### 6.1 Confluence world (W-C)

[world revised 2026-12-05 verify, D7: restricted pages now use the Cloud "Restricted" mode;
`anonymous_visitor` added]

- Site `org1` (anonymous enabled). Product access (`member`): alice, bob, carol, dave, eve,
  gina, sam. sam is also DC `confluence-administrators` (`admin`). gus is a guest. frank has NO
  product access. Site `org2`: anonymous NOT enabled.
- Groups: `eng` = {alice, bob}; `legal` = {carol}.
- Space S (org1): Viewer role -> group eng; Collaborator -> carol; Admin -> dave; Viewer ->
  frank; Viewer -> gus. Space P (org1): opened to anonymous; Viewer -> eng. Space Q (org2):
  opened to anonymous. Space T (org1): Viewer -> user class "All Confluence users"
  (`organization:org1#member`).
- Page tree in S: A (top) -> B -> C; B -> D; A -> E -> E1. Top-level F, G, H.
  Every page not named below as restricted carries both open markers. B: Restricted, Can view
  {group legal, alice}. C: Restricted, Can view {alice, bob}. D: no restriction. E: "Anyone can
  view, some can edit", Can edit {bob}. E1: none. F: Restricted, Can view {alice, dave}, Can edit
  {carol}. G: Restricted, Can view {frank}. H: Restricted, Can view {gina}.
- Space P: P1 (top, none) -> P2 (Restricted, Can view {alice}). Space Q: Q1 (top). Space T: T1.
- Blog post BL1 in S: Restricted, Can view {bob}.

| id | query | expected | rule | basis (short quote; full quote at the rule) |
|---|---|---|---|---|
| C1 | alice can_view A | ALLOW | R-C3, R-C4 | DOC: space access "through groups"; open content for anyone with space view |
| C2 | eve can_view A | DENY | R-C4 | DOC: no space permission -> no content ("won't be able to see the page") |
| C3 | frank can_view A | DENY | R-C1 | REASONED from DOC "Can Use ... allows users to log in": space grant but no product access |
| C4 | alice can_view B | ALLOW | R-C10 | DOC: "only they will be able to see that page" (alice listed) |
| C5 | carol can_view B | ALLOW | R-C10 | DOC: restrictions "for individuals or for Confluence groups" (via legal) |
| C6 | bob can_view B | DENY | R-C10 | DOC: has space view, not listed on a view-restricted page |
| C7 | alice can_view C | ALLOW | R-C11, R-C12 | listed on B and on C |
| C8 | bob can_view C | DENY | R-C12, R-C13 | listed on C but not on ancestor B: "If someone can't view a parent ... they won't be able to view any child" |
| C9 | carol can_view C | DENY | R-C10, R-C12 | DOC: not on C's own list, so R-C10 alone denies (listed on B via legal is irrelevant) [relabelled 2026-12-05 verify, D6] |
| C10 | carol can_view D | ALLOW | R-C11 | D unrestricted, inherits B, carol on B |
| C11 | bob can_view D | DENY | R-C11 | "View restrictions are inherited ... cascade down to any child pages" |
| C12 | dave (space Admin) can_view B | DENY | R-C9 | DOC: admins remove restrictions "including on pages they can't see"; Cloud "No one can view content they're restricted from viewing." |
| C13 | dave can_manage_restrictions B | ALLOW | R-C9 | same quote; manage does not need view |
| C14 | bob can_view E | ALLOW | R-C15 | DOC: "Anyone can view": "All editing is restricted to specific people." |
| C15 | bob can_edit E | DENY | R-C6 | listed editor but only Viewer role: "if someone lacks space-level permission to edit content, then that person won't be able to edit this content" |
| C16 | carol can_edit E | DENY | R-C14, R-C15 | Collaborator, not on E's edit list |
| C17 | carol can_edit A | ALLOW | R-C6 | Collaborator ("Creates and edits content"), A unrestricted |
| C18 | alice can_edit A | DENY | R-C6 | Viewer role only ("Views and comments on content") |
| C19 | carol can_view F | ALLOW | R-C16 | DOC (S1): editors are "able to see and edit that page" [relabelled 2026-12-05 verify, D6] |
| C20 | carol can_edit F | ALLOW | R-C16, R-C17 | Can edit + Collaborator |
| C21 | dave can_view F | ALLOW | R-C10 | Can view list |
| C22 | dave can_edit F | DENY | R-C15, R-C17 | Admin role has space edit, but F's edit list is {carol} |
| C23 | carol can_edit E1 | ALLOW | R-C14 | "Edit restrictions are not inherited" (E's edit restriction does not reach E1) |
| C24 | carol can_edit C | DENY | R-C17 | Collaborator, but cannot view C (REASONED: edit needs view) |
| C25 | frank can_view G | DENY | R-C1, R-C13 | listed, but no product access: restrictions only narrow ("Restrictions don't override a person's space permission") |
| C26 | gina can_view H | DENY | R-C4, R-C13 | listed, product access, no space permission |
| C27 | anonymous can_view P1 | ALLOW | R-C7 | site enabled + space open: "have access to all open content within the space" |
| C28 | anonymous can_view P2 | DENY | R-C18 | "Anonymous users are restricted from viewing content when its General access setting is Restricted" |
| C29 | anonymous can_view A | DENY | R-C7 | S not opened: "Anonymous users start with no access" |
| C30 | anonymous can_view Q1 | DENY | R-C7 | space open but site switch off: "must be enabled at the site level" |
| C31 | gus (guest) can_view A | ALLOW | R-C8 | guest with a role in S |
| C32 | gus can_view P1 | ALLOW | R-C8 | "Any guest that has access to Confluence can access any spaces on that site that allow anonymous users." Discriminating since v2: gus passes via `organization.guest`, frank does not (C41) [2026-12-05 verify, D7] |
| C33 | alice can_view P2 | ALLOW | R-C10 | listed |
| C34 | sam can_view C | ALLOW | R-C2 (DC only) | DOC: confluence-administrators "access all pages, including pages with view restrictions" |
| C35 | sam can_edit A | DENY | R-C2 (DC only) | DOC (S7, verifier READ): "Members of the `confluence-administrators` group can't edit pages by default."; sam has no space role [relabelled 2026-12-05 verify, D6] |
| C36 | eve can_view T1 | ALLOW | R-C5 | role assigned to user class "All Confluence users" |
| C37 | frank can_view T1 | DENY | R-C1, R-C5 | not in the class (no product access) |
| C38 | bob can_view BL1 | ALLOW | R-C19, R-C10 | blog post, own restriction lists bob |
| C39 | alice can_view BL1 | DENY | R-C19, R-C10 | not listed |
| C40 | carol can_view_pages S | ALLOW | R-C4 | space-level name kept from the old fixture |
| C41 | frank can_view P1 | DENY | R-C1, R-C7 | REASONED: logged in, no Confluence product access, so not "a guest that has access to Confluence" nor a licensed user; S10 "Guests can't use Confluence at all without space access" (verifier READ) bars access without product access. UNVERIFIED whether an account without product access is served as anonymous (Q-C2) [added 2026-12-05 verify, D7] |

Not tabled (UNVERIFIED, § 7): eve (licensed, no role in P) viewing P1; a guest's membership in
"All Confluence users"; Cloud admin key.

### 6.2 Jira world (W-J)

- Site `J`, product access: ann, ben, cat, dan, lee, rex, asa, nik. zed has NO product access.
  Group `devs` = {ben}.
- Permission scheme SCH1, used by projects PRJ and PRJ2: Browse -> user dan, role Developers,
  Reporter; Edit -> role Developers, Current assignee; Create -> role Developers, user ann.
- PRJ: lead lee; Developers = {group devs, cat, zed}. PRJ2: Developers = {nik}.
- Scheme SPUB (project PUB): Browse -> Anyone. Scheme SOPEN (project OPEN): Browse -> any logged
  in user. Scheme SREP (project REP): Browse -> Reporter only. Scheme SLEAD (project LEAD, lead
  lee): Browse -> Project lead.
- Issues: I1 (PRJ, reporter rex, assignee asa, no level). I2 (PRJ, reporter rex, level L1 =
  {dan, ann, Reporter}). I3 (PRJ, level L2 = {group devs}). ST1 (PRJ, sub-task of I3: stored
  `ticket:I3 parent ticket:ST1`; level L2 copied by the app) [corrected 2026-12-05 verify, D4]. I10 (PRJ, assignee cat, level L5 = {Current assignee}). I11 (PRJ, level L6 = {role
  Developers}). K1 (PRJ2). I4 (PUB, no level). I5 (PUB, level L3 = {Anyone}). I6 (PUB, level L4 =
  {ann}). I7 (OPEN). I8 (REP, reporter rex). I9 (LEAD).

| id | query | expected | rule | basis |
|---|---|---|---|---|
| J1 | cat can_view I1 | ALLOW | R-J4, R-J7 | Browse granted to role Developers; cat in it |
| J2 | ben can_view I1 | ALLOW | R-J4 | role member via group ("users and/or groups") |
| J3 | ann can_view I1 | DENY | R-J6, R-J7 | no Browse holder matches (Create grant is not Browse) |
| J4 | dan can_view I1 | ALLOW | R-J5 | `user` holder |
| J5 | rex can_view I1 | ALLOW | R-J5 | `reporter` "Grant for the user who reported the issue." |
| J6 | asa can_view I1 | DENY | R-J5, R-J7 | assignee holds Edit, not Browse |
| J7 | asa can_edit I1 | DENY | R-J8 | Edit grant without Browse: "Almost all work item permissions" require Browse (REASONED for Edit specifically) |
| J8 | cat can_edit I1 | ALLOW | R-J8 | Developers: Edit + Browse |
| J9 | dan can_edit I1 | DENY | R-J6 | Browse only |
| J10 | dan can_view I2 | ALLOW | R-J11, R-J12 | Browse + in L1 |
| J11 | cat can_view I2 | DENY | R-J11 | Browse but not in L1: "won't be able to view those work items, even if they can access the rest of the space" |
| J12 | rex can_view I2 | ALLOW | R-J14 | Browse via Reporter; L1 holds Reporter |
| J13 | ann can_view I2 | DENY | R-J12 | in L1 but no Browse (DOC after D6; Q-J1 resolved) |
| J14 | ben can_view I3 | ALLOW | R-J11, R-J14 | Browse (role) + L2 (group devs) |
| J15 | cat can_view I3 | DENY | R-J11 | Browse, not in L2 |
| J16 | ben can_view ST1 | ALLOW | R-J16 (via the app copy) | "Sub-tasks will also inherit the security level of their parent issue." Tests that the COPIED level is enforced on the sub-task; does not test the copy, which is write-side [relabelled 2026-12-05 verify, D4] |
| J17 | cat can_view ST1 | DENY | R-J16 (via the app copy) | same; cat has Browse but is not in the copied level L2 |
| J18 | anonymous can_view I4 | ALLOW | R-J18 | "The Anyone group to allow anonymous access" |
| J19 | zed can_view I4 | ALLOW | R-J18 | Anyone includes users without product access (REASONED) |
| J20 | anonymous can_view I1 | DENY | R-J18 | SCH1 has no Anyone grant |
| J21 | anonymous can_view I5 | ALLOW | R-J14, R-J18 | level holds "'Anyone' (eg. to allow anonymous access)" (Cloud bug S21 says otherwise: Q-J3) |
| J22 | anonymous can_view I6 | DENY | R-J11 | L4 = {ann} |
| J23 | ann can_view I6 | ALLOW | R-J11, R-J14 | Browse (Anyone) + in L4 |
| J24 | nik can_view I7 | ALLOW | R-J5 | "Any logged in user" grant |
| J25 | zed can_view I7 | DENY | R-J1 | logged-in-user grant needs product access (REASONED) |
| J26 | anonymous can_view I7 | DENY | R-J5, R-J18 | logged-in grant does not reach anonymous |
| J27 | nik can_see_project REP | ALLOW (BUG-DEPENDENT; EXCLUDED from default expectations) | R-J10 | "any user who is logged into your site can see the name of the space ... This is a known bug." (JRACLOUD-71397). Not in the default draft; `scen.py` skips it [2026-12-05 verify, D1] |
| J28 | nik viewer REP | DENY | R-J10 | project-level Browse not held |
| J29 | nik can_view I8 | DENY | R-J10 | "cannot view the work items inside the space" |
| J30 | rex can_view I8 | ALLOW | R-J5, R-J10 | reporter of I8 |
| J31 | lee can_view I9 | ALLOW | R-J20 | `projectLead` "Grant for a project lead." |
| J32 | ann can_view I9 | DENY | R-J20 | not lead |
| J33 | zed can_view I1 | DENY | R-J1 | in role Developers, no product access (REASONED) |
| J34 | ann can_create PRJ | ALLOW | R-J9 | "don't need the Browse projects permission to create issues" (ann cannot view I1: J3) |
| J35 | cat can_view I10 | ALLOW | R-J14 | Browse + L5 holds Current assignee, cat assigned |
| J36 | dan can_view I10 | DENY | R-J11 | Browse, not assignee |
| J37 | lee can_view I1 | DENY | R-J20 | lead of PRJ, but SCH1 grants nothing to the lead (lead is not Administer: S17) |
| J38 | nik can_view K1 | ALLOW | R-J3, R-J4 | SCH1 shared by PRJ2; nik in PRJ2 Developers |
| J39 | cat can_view K1 | DENY | R-J3, R-J4 | cat is a Developer in PRJ, not PRJ2: role membership is per project |
| J40 | dan can_view K1 | ALLOW | R-J3 | SCH1's single-user grant reaches every project on the scheme |
| J41 | cat can_view I11 | ALLOW | R-J14 | L6 holds role Developers, read in the issue's project |
| J42 | dan can_view I11 | DENY | R-J11, R-J14 | Browse via user grant, not a Developer |

**Totals [corrected 2026-12-05 verify]: 83 rows (Confluence 41, Jira 42); 82 in the default
expectations (J27 excluded, BUG-DEPENDENT): 41 ALLOW, 41 DENY.** Rows resting on REASONED rules:
C3, C24, C25, C41, J7, J19, J25, J33 (C9, C19, C35 and J13 are DOC-supported after D6). R-C12 is
now DOC-supported (S1's "unless there are further restrictions on the child pages").

### 6.3 The worlds as tuples (`subject relation object`; `#` = subject predicate)

[regenerated 2026-12-05 verify from the v2 `scen.py` / `jira_tuples.txt`]

Confluence (W-C):

```
user:alice member organization:org1
user:bob member organization:org1
user:carol member organization:org1
user:dave member organization:org1
user:eve member organization:org1
user:gina member organization:org1
user:sam member organization:org1
user:sam admin organization:org1
user:gus guest organization:org1
user:* anonymous_enabled organization:org1
anonymous:* anonymous_enabled organization:org1
anonymous:* anonymous_visitor organization:org1
anonymous:* anonymous_visitor organization:org2
user:alice member group:eng
user:bob member group:eng
user:carol member group:legal
organization:org1 organization space:S
group:eng#member viewer_role space:S
user:carol collaborator_role space:S
user:dave admin_role space:S
user:frank viewer_role space:S
user:gus viewer_role space:S
organization:org1 organization space:P
user:* anonymous_open space:P
anonymous:* anonymous_open space:P
group:eng#member viewer_role space:P
organization:org2 organization space:Q
user:* anonymous_open space:Q
anonymous:* anonymous_open space:Q
organization:org1 organization space:T
organization:org1#member viewer_role space:T
space:S space page:A
space:S home_space page:A
user:* view_open page:A
anonymous:* view_open page:A
user:* edit_open page:A
anonymous:* edit_open page:A
page:A parent page:B
space:S home_space page:B
group:legal#member restricted_viewer page:B
user:alice restricted_viewer page:B
page:B parent page:C
space:S home_space page:C
user:alice restricted_viewer page:C
user:bob restricted_viewer page:C
page:B parent page:D
space:S home_space page:D
user:* view_open page:D
anonymous:* view_open page:D
user:* edit_open page:D
anonymous:* edit_open page:D
page:A parent page:E
space:S home_space page:E
user:* view_open page:E
anonymous:* view_open page:E
user:bob restricted_editor page:E
page:E parent page:E1
space:S home_space page:E1
user:* view_open page:E1
anonymous:* view_open page:E1
user:* edit_open page:E1
anonymous:* edit_open page:E1
space:S space page:F
space:S home_space page:F
user:alice restricted_viewer page:F
user:dave restricted_viewer page:F
user:carol restricted_editor page:F
space:S space page:G
space:S home_space page:G
user:frank restricted_viewer page:G
space:S space page:H
space:S home_space page:H
user:gina restricted_viewer page:H
space:P space page:P1
space:P home_space page:P1
user:* view_open page:P1
anonymous:* view_open page:P1
user:* edit_open page:P1
anonymous:* edit_open page:P1
page:P1 parent page:P2
space:P home_space page:P2
user:alice restricted_viewer page:P2
space:Q space page:Q1
space:Q home_space page:Q1
user:* view_open page:Q1
anonymous:* view_open page:Q1
user:* edit_open page:Q1
anonymous:* edit_open page:Q1
space:T space page:T1
space:T home_space page:T1
user:* view_open page:T1
anonymous:* view_open page:T1
user:* edit_open page:T1
anonymous:* edit_open page:T1
space:S space blogpost:BL1
user:bob restricted_viewer blogpost:BL1
```

Jira (W-J):

```
user:ann member organization:J
user:ben member organization:J
user:cat member organization:J
user:dan member organization:J
user:lee member organization:J
user:rex member organization:J
user:asa member organization:J
user:nik member organization:J
user:ben member group:devs
user:dan browse_grant permission_scheme:SCH1
user:* browse_to_developers permission_scheme:SCH1
user:* browse_to_reporter permission_scheme:SCH1
user:* edit_to_developers permission_scheme:SCH1
user:* edit_to_assignee permission_scheme:SCH1
user:* create_to_developers permission_scheme:SCH1
user:ann create_grant permission_scheme:SCH1
organization:J organization project:PRJ
permission_scheme:SCH1 scheme project:PRJ
user:lee lead project:PRJ
group:devs#member role_developers project:PRJ
user:cat role_developers project:PRJ
user:zed role_developers project:PRJ
organization:J organization project:PRJ2
permission_scheme:SCH1 scheme project:PRJ2
user:nik role_developers project:PRJ2
project:PRJ2 project ticket:K1
project:PRJ project ticket:I1
user:rex reporter ticket:I1
user:asa assignee ticket:I1
project:PRJ project ticket:I2
user:rex reporter ticket:I2
user:* has_level ticket:I2
anonymous:* has_level ticket:I2
security_level:L1 security_level ticket:I2
user:dan member security_level:L1
user:ann member security_level:L1
user:* to_reporter security_level:L1
project:PRJ project ticket:I3
user:* has_level ticket:I3
anonymous:* has_level ticket:I3
security_level:L2 security_level ticket:I3
group:devs#member member security_level:L2
project:PRJ project ticket:ST1
ticket:I3 parent ticket:ST1
user:* has_level ticket:ST1
anonymous:* has_level ticket:ST1
security_level:L2 security_level ticket:ST1
project:PRJ project ticket:I10
user:cat assignee ticket:I10
user:* has_level ticket:I10
anonymous:* has_level ticket:I10
security_level:L5 security_level ticket:I10
user:* to_assignee security_level:L5
project:PRJ project ticket:I11
user:* has_level ticket:I11
anonymous:* has_level ticket:I11
security_level:L6 security_level ticket:I11
user:* to_developers security_level:L6
user:* browse_public permission_scheme:SPUB
anonymous:* browse_public permission_scheme:SPUB
organization:J organization project:PUB
permission_scheme:SPUB scheme project:PUB
project:PUB project ticket:I4
project:PUB project ticket:I5
user:* has_level ticket:I5
anonymous:* has_level ticket:I5
security_level:L3 security_level ticket:I5
user:* member security_level:L3
anonymous:* member security_level:L3
project:PUB project ticket:I6
user:* has_level ticket:I6
anonymous:* has_level ticket:I6
security_level:L4 security_level ticket:I6
user:ann member security_level:L4
organization:J#member browse_grant permission_scheme:SOPEN
organization:J organization project:OPEN
permission_scheme:SOPEN scheme project:OPEN
project:OPEN project ticket:I7
user:* browse_to_reporter permission_scheme:SREP
organization:J organization project:REP
permission_scheme:SREP scheme project:REP
project:REP project ticket:I8
user:rex reporter ticket:I8
user:* browse_to_lead permission_scheme:SLEAD
organization:J organization project:LEAD
permission_scheme:SLEAD scheme project:LEAD
user:lee lead project:LEAD
project:LEAD project ticket:I9
```

### 6.4 Instrument check (READ 2026-12-05, temp dir, not a test) [re-run 2026-12-05 verify, D8]

The rows, with the § 6.3 tuples, run through `tests/oracle.py::Oracle` against the § 5.3 / § 5.4
drafts (`scen.py` in `%TEMP%/tk311-draft`, outside the repo, env
`graph-reachability-zanzibar-index`). Since D8, `scen.py` exits 1 on any mismatch and skips the
`EXCLUDED` rows (J27). Each run went to its own log; rc was captured without a pipe.

`scen.py` (both drafts), **rc=0**:

```
confluence.fga 41 rows run, 0 excluded, 0 mismatches
jira.fga 41 rows run, 1 excluded, 0 mismatches
```

`check.py confluence.fga jira.fga` on v2, rc=0: same parse / refusal / compile results as § 4.

This shows the DRAFTS encode the documented expectations; it does not make the oracle the
referee of the table (the table is the referee of all three). The check was seen to fail
(docs/sabotage-procedure.md), one variant per run:

(a) Confluence `can_view` reads `can_view_pages from home_space` (every page) instead of `space`
(top-level only), **rc=1**:

```
MISMATCH C8 user:bob can_view page:C expected False oracle True
MISMATCH C11 user:bob can_view page:D expected False oracle True
sab/confluence_a.fga 41 rows run, 0 excluded, 2 mismatches
```

(b) Jira `can_view: browse or level_member` (OR instead of AND-NOT), **rc=1**:

```
MISMATCH J11 user:cat can_view ticket:I2 expected False oracle True
MISMATCH J13 user:ann can_view ticket:I2 expected False oracle True
MISMATCH J15 user:cat can_view ticket:I3 expected False oracle True
MISMATCH J17 user:cat can_view ticket:ST1 expected False oracle True
MISMATCH J22 anonymous:visitor can_view ticket:I6 expected False oracle True
MISMATCH J36 user:dan can_view ticket:I10 expected False oracle True
MISMATCH J42 user:dan can_view ticket:I11 expected False oracle True
sab/jira_b.fga 41 rows run, 1 excluded, 7 mismatches
```

(c) Jira `viewer` without `and licensed`, **rc=1**:

```
MISMATCH J33 user:zed can_view ticket:I1 expected False oracle True
sab/jira_c.fga 41 rows run, 1 excluded, 1 mismatches
```

(d) Confluence `public_view` without the `can_use_or_anonymous` term (the D7 gap), **rc=1**:

```
MISMATCH C41 user:frank can_view page:P1 expected False oracle True
sab/confluence_d.fga 41 rows run, 0 excluded, 1 mismatches
```

The verifier's own three sabotages (edit restrictions inherit; listing lifts restrictions;
listing ignored) are in its report § 3; they ran on v1. Neither backend was run on the table here
(TK-311's own work). The temp scripts are not tracked; the drafts, tuples and rows in this doc are
the whole input.

## 7. Open questions and how a live differential would settle them

Per DEC-17 / DEC-24 the live-instance differential belongs to the owner's app repo, not here;
this section only describes it. Shape (REASONED): build W-C / W-J on a free Atlassian Cloud
site (users, groups, spaces/pages with restrictions, projects with schemes and levels), then
for each row ask the product and compare with the table. Endpoints to use (names UNVERIFIED
beyond what is cited; check the REST reference before building): Confluence Cloud REST v1
"check content permissions" (`POST /wiki/rest/api/content/{id}/permission/check`, subject +
operation `read`/`update`); Jira Cloud `POST /rest/api/3/permissions/check` (bulk: project and
issue permissions per account id) and `GET /rest/api/3/mypermissions`, which answer only for the
CALLER or a named account, so anonymous rows need an unauthenticated read of the issue/page
instead. A row where the product disagrees with the table is a doc-reading error or a product
bug, and the table's basis column says which rule to re-read.

| id | question | why it matters | how a live run settles it |
|---|---|---|---|
| Q-C1 | Do several ancestor view restrictions intersect (R-C12)? WEAKENED 2026-12-05 verify (D6): S1 says restrictions cascade "(unless there are further restrictions on the child pages)", so the intersection is DOC-supported; what stays open is only whether the product behaves as documented | the core of the page model and of TK-312 | row C8 against content-permission check |
| Q-C2 | Does a logged-in licensed user with no role in an anonymous-open space see its open content, and is a logged-in account WITHOUT product access served as anonymous? DOC covers guests only (R-C8) | v2 `public_view` reaches every user with `can_use` (eve: yes) and refuses accounts without it (C41) [updated 2026-12-05 verify, D7] | eve and frank on P1 |
| Q-C3 | Which default Cloud roles hold the restriction-management permission (label UNVERIFIED: "Manage user access to content" / "Manage access to individual content"; R-C5, S3 lists it only in screenshots)? | `space.can_manage_restrictions` | a Manager-role user tries to change a restriction |
| Q-C4 | Is a guest in "All Confluence users" (R-C8)? | a class grant could leak a space to every guest | guest on T1 |
| Q-C5 | Does "Can edit" on a page whose parent excludes the user give anything (R-C16/R-C17)? Draft: no (C24 shape) | edit-needs-view assumption | listed editor on a child of a page that excludes them |
| Q-C6 | DC anonymous: global "Anonymous Can use" + space anonymous View (R-C7 DC half): the DC page 404'd | DC parity of the anonymous rows | a DC trial instance (app repo owns the DC differential, DEC-17) |
| Q-J1 | Does a security-level member WITHOUT Browse see the issue (R-J12)? No single sentence found | AND vs OR in `ticket.can_view` (J13) | ann on I2 via `/permissions/check` BROWSE_PROJECTS for the issue |
| Q-J2 | For a sub-task, are reporter/assignee level holders evaluated against the sub-task or the parent (R-J16)? | copy-the-level vs read-the-parent encoding | sub-task with a different reporter than its parent, level holding Reporter |
| Q-J3 | Does a level granted to Anyone admit anonymous users in Cloud? Doc says yes (S12); bug JRACLOUD-38511 title says no | J21 | anonymous read of I5 |
| Q-J4 | Do Jira admins (Administer Jira) browse issues without a scheme grant (R-J19)? | no admin bypass in the draft | admin account on I1 |
| Q-J5 | Does "any logged in user" exclude users without Jira product access (R-J1, J25)? | the `and licensed` term | zed on I7 |

## Open calls

1. **Where the recursive Confluence fixture lives.** Every directory-glob consumer listed in
   § 5.1 (compile snapshot, `test_schema`, `test_bulk_build`, P23 parity, conformance
   leaf-rules/state/namespace) would pick up a graph-refused `confluence.fga`. Options:
   (a) replace `tests/fga_schemas/confluence.fga` in place (DEC-26 says extend/replace) and teach
   each glob consumer that the fixture is graph-refused until TK-312 (cost: touches every glob consumer in § 5.1
   and a golden; the refusal must be a positive pin, never an xfail); (b) keep the old toy
   under its name for the glob consumers and land the documented model as a fixture the globs do
   not see (cost: two Confluence fixtures, against DEC-26's "rather than adding parallel ones");
   (c) land a depth-unrolled non-recursive variant in `fga_schemas/` now and the recursive one
   with TK-312 (cost: an unrolled schema is wrong past its depth, so its expected values must
   stop at that depth, and it is a model nobody ships). Recommendation, PROVISIONAL: (a) for
   honesty, sequenced as TK-311's first commit; the coordinator or a fable call should decide.
2. **Restriction encoding** [rewritten 2026-12-05 verify, D5; DECIDED PROVISIONAL by the
   coordinator]. Both forms need TK-312. Failure directions on a missed write (verifier probe,
   its report § 4, READ):
   - v1 `but not` flag form (default open; flag written on restrict): a missed RESTRICT (flag
     add) fails OPEN, per subject type too (missing only `anonymous:*` opens the page to
     anonymous); a missed UNRESTRICT (flag delete) fails closed.
   - v2 marker / `and` form (marker written on create, deleted on restrict): a CREATE without the
     marker fails CLOSED; a missed RESTRICT of an existing page (marker delete) fails OPEN; a
     missed unrestrict (marker add) fails closed.
   - So **restricting an existing page fails open in BOTH forms** if the op is missed; the marker
     form's advantage is narrower than "fails closed": it fails closed on the most frequent write
     (creation), and no restriction is ever in effect by absence. Its cost is two tuples per
     unrestricted page. In both, a missed `parent` tuple fails closed (non-top-level pages carry
     no `space` tuple).
   - **Decision (coordinator, PROVISIONAL, 2026-12-05): the fixture uses the marker / `and` form**
     (it matches DEC-25's positive-recursion design and fails closed on the create path); the
     app must make the restrict-existing-page write atomic (delete marker + write lists in one
     transaction). The v2 draft (§ 5.3) is in this form. TK-311's row asks for "every-level
     intersection, and the perm_parent split"; this form carries either.
3. **Whether the scenario table becomes a test that names the oracle at all.** The rows are
   hand-written expectations; running them 3-way (table, set engine, oracle) is TK-311's plan.
   The REASONED rows (§ 6.2 totals) are the weakest: keep them in, flagged, or hold them out
   until a live differential answers § 7?
4. **Cloud vs DC in one fixture: now an OWNER question, pending** [updated 2026-12-05 verify,
   D7]. The draft is Cloud-shaped (roles, guests, site anonymous switch) with the DC super-admin
   bypass (R-C2) added. If the owner's app targets only Cloud, drop `organization.admin` and
   C34/C35; if DC, roles map to raw permissions one-for-one (REASONED) and guests go. The
   restriction MODES also differ: DC has a "view restriction" with editing open to anyone who can
   view (S1: limit "who can View and / or Edit"), which Cloud does not offer (its "Restricted"
   makes Can view people non-editors). The v1 world wrote B, C, G, H, P2 and BL1 in the DC mode;
   v2 writes them in the Cloud mode. If DC is in scope, a DC-mode page is `edit_open` kept with
   `view_open` deleted, plus a row "view-listed user with space edit edits a view-restricted page:
   ALLOW (DC) / DENY (Cloud)", which no row tests today.
