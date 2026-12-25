# Confluence pages that do not inherit their parent's restrictions (2026-12-24)

> **ACTIVE-PLAN, opened 2026-12-24 for `TK-332`.** Labels: RUN, READ, REASONED.
> Owner, 2026-12-24: "Iirc confluence has a way to set a page as not inheriting it's parent
> permissions so you'll need to handle that in your optimization".

**In short.** Atlassian documents no such setting for VIEW restrictions, on Data Center or on Cloud.
The bitmap engine answers such pages correctly all the same, and the tree order still pays if the
page is stored with a `space` tuple INSTEAD of its `parent` tuple. Stored with both, it is as right,
but most of the gain is lost. No engine change is needed while the app writes the first form.

## 1. Does Confluence have it? (READ on the public web, 2026-12-24)

| product | what the source says | source, its date |
|---|---|---|
| Data Center 11.1, the latest | "View restrictions are inherited, which means a restriction applied to one page will cascade down to any child pages." A child can only have "further restrictions". No way to stop it is described. | [Page restrictions](https://confluence.atlassian.com/doc/page-restrictions-139414.html), 2026-12-07 |
| Cloud | "If someone can’t view a parent content item or folder, they won’t be able to view any child content items under it." No setting to stop inheriting is described. | [Change who can find content](https://support.atlassian.com/confluence-cloud/docs/add-or-remove-page-restrictions/), undated, read 2026-12-24 |
| Data Center, the request for it | "Child page different permissions than parent page": closed, **Won't Do** | [CONFSERVER-36463](https://jira.atlassian.com/browse/CONFSERVER-36463), resolved 2018-12-18 |
| Cloud, the same request | "Gathering Interest", unresolved | [CONFCLOUD-36463](https://jira.atlassian.com/browse/CONFCLOUD-36463), updated 2026-12-13 |

So the owner's memory is not right for viewing, for either product; R-C11 to R-C14 of
`docs/tk311-atlassian-semantics-2026-12-05.md` stand. A
[community question of 2026-06-04](https://community.atlassian.com/forums/Confluence-questions/How-can-we-efficiently-manage-page-restrictions-in-Confluence/qaq-p/3244261)
that seemed to say otherwise ends with "view restrictions still pass down". What the memory may be
(REASONED): EDIT restrictions, which neither product inherits, or the Cloud share window, where a child
is "Restricted by a parent" or has a restriction of its own. Not read: the weekly Cloud change posts, one by one.

## 2. How such a page is stored, and that the answers are right

`page.can_view` is `((can_view from parent or can_view_pages from space) and view_ok) or ...`. A
normal child has `parent` and `home_space`, and no `space` tuple.

| form | tuples of the page | who gets in |
|---|---|---|
| **instead** (use this) | `space`, no `parent` | the space's viewers, cut by the page's own list |
| beside | `space` and `parent` | the same, PLUS the parent's viewers |

- In one space the two answer alike: the parent's viewers are viewers of the space already.
- **Beside is unsafe across spaces**: if the page's space tuples change and its parent tuple is
  forgotten, the old parent's viewers stay in. That is what the tuples say, so every engine agrees.
- A `space` tuple on every page (easily written by mistake; that is what `home_space` is for) turns
  inheritance off everywhere, which is an ALLOW too many.
- Nothing else in the schema reads `parent`, so nothing is lost here by dropping it; the app keeps
  the page's place in the tree itself. Descendants need nothing.
- To turn inheriting back on, delete `space` first, then add `parent`: in between the page is shut.

`tests/test_bitmap_confluence_inherit.py` (19 tests; RUN: all pass on SQLite and on PostgreSQL 16)
compares the engine with the oracle after every single write, in both forms, for: a page that
narrows, one that does not inherit, both at once, one under another, their descendants, switching on
and off, moves inside a space and to another one, and random mixes; each before and after a rebuild
in tree order. The expected viewers are also written by hand. No engine bug was found.

## 3. Does the tree order still pay? (RUN; counts, no times)

`page#can_view` lookups on the generated Confluence world (18,120 pages, 17,157 with a parent, 11
users). A random share of the child pages does not inherit. Range runs asked for the `parent` rows,
median per lookup; the same names in every column. Two other draws (2,480 pages) say the same.

| not inheriting | no tree order | tree, **instead** | tree, **beside** | tree, switched after the build |
|---|---|---|---|---|
| 0% | 1,209 | 197 (6.1x fewer) | 197 | - |
| 5% | 1,392 | 208 (6.7x) | 483 (2.9x) | 483 |
| 25% | 2,027 | 203 (10x) | 1,276 (1.6x) | 1,276 |
| 50% | 2,330 | 165 (14x) | 1,565 (1.5x) | 1,565 |

- **Instead: the order pays more, not less.** The page is a root of its space, so all such pages of
  a space lie together, those with the same restrictions side by side, and so do their children.
- **Beside: it still pays, but little.** The page is numbered among its siblings, far from the other
  pages that the space opens, so each one is a run of its own.
- **Switched after the build**: a write never renumbers, so both forms count as `beside` until the
  next `BitmapStore.rebuild()`, which brings `instead` back to its column. Answers are right all along.

**Smallest fix for `beside`, proposed and not built.** In
`src/zanzibar/bitmapengine/storage.py::BitmapView._reorder`, let an entity that stores a group of its
own ignore its parent: three lines after the tuples are read, `if group[i] >= 0: parent[i] = -1`.
Tried in a scratch script: 208, 203 and 165 runs at 5%, 25% and 50%, the same as `instead`, and 197 at
0%. It must be limited to schemas where one relation follows both (as `can_view` does here); a schema
that stores the group on EVERY child would otherwise lose its tree. Adding `space` to `Order.apart`
instead is not enough (424, 1,052, 1,378). **Recommendation:** do not build it; write `instead`.
