"""Atlassian reference worlds and doc-derived scenario rows. TK-311 (GENERATED 2026-12-05c from
docs/tk311-atlassian-semantics-2026-12-05.md sections 6.1-6.3); since TK-323 (DEC-31, DEC-32) the
fixtures are DATA CENTER: the TK-323 tuples and rows are derived by hand from
docs/tk323-dc-fixtures-build-2026-12-06.md sections 2 and 3.3-3.6 (rows C42-C55, J43-J45; C31 and
C32 RETIRED, their ids never reused). Owner defaults: ASK-15 -> Confluence SPACE archiving only,
page archiving unsourced on DC and not modelled; ASK-16 -> super-users get no edit via the group
(CONFSERVER-10214). UNCERTAIN items (C45 site-switch-off widening, CONFSERVER-28946, Q-O8; C48; J44)
are labelled at their rows. Edit the doc-derived values only by re-deriving them from the docs.

Each world is a tuple list ``(subject_predicate, subject_type, subject_name, relation, object_type,
object_name)``. Each row is ``Row(id, query, expected, flag)``: ``expected`` is the DOCUMENTATION-derived
answer (never read off a backend), ``flag`` is "DOC", "REASONED" (the doc labels the rule REASONED) or
"BUG" (documented-bug behaviour, excluded from the default expectations).
"""
from typing import NamedTuple

class Row(NamedTuple):
    id: str
    query: tuple
    expected: bool
    flag: str

CONFLUENCE_WORLD = [
    ('...', 'user', 'alice', 'member', 'organization', 'org1'),
    ('...', 'user', 'bob', 'member', 'organization', 'org1'),
    ('...', 'user', 'carol', 'member', 'organization', 'org1'),
    ('...', 'user', 'dave', 'member', 'organization', 'org1'),
    ('...', 'user', 'eve', 'member', 'organization', 'org1'),
    ('...', 'user', 'gina', 'member', 'organization', 'org1'),
    ('...', 'user', 'sam', 'member', 'organization', 'org1'),
    ('...', 'user', 'sam', 'admin', 'organization', 'org1'),
    ('...', 'user', '*', 'anonymous_enabled', 'organization', 'org1'),
    ('...', 'anonymous', '*', 'anonymous_enabled', 'organization', 'org1'),
    ('...', 'anonymous', '*', 'anonymous_visitor', 'organization', 'org1'),
    ('...', 'anonymous', '*', 'anonymous_visitor', 'organization', 'org2'),
    ('...', 'user', 'alice', 'member', 'group', 'eng'),
    ('...', 'user', 'bob', 'member', 'group', 'eng'),
    ('...', 'user', 'carol', 'member', 'group', 'legal'),
    ('...', 'organization', 'org1', 'organization', 'space', 'S'),
    ('member', 'group', 'eng', 'perm_view', 'space', 'S'),
    ('...', 'user', 'carol', 'perm_view', 'space', 'S'),
    ('...', 'user', 'carol', 'perm_add_page', 'space', 'S'),
    ('...', 'user', 'dave', 'perm_view', 'space', 'S'),
    ('...', 'user', 'dave', 'perm_add_page', 'space', 'S'),
    ('...', 'user', 'dave', 'perm_admin', 'space', 'S'),
    ('...', 'user', 'frank', 'perm_view', 'space', 'S'),
    ('...', 'organization', 'org1', 'organization', 'space', 'P'),
    ('...', 'user', '*', 'anonymous_open', 'space', 'P'),
    ('...', 'anonymous', '*', 'anonymous_open', 'space', 'P'),
    ('member', 'group', 'eng', 'perm_view', 'space', 'P'),
    ('...', 'organization', 'org2', 'organization', 'space', 'Q'),
    ('...', 'user', '*', 'anonymous_open', 'space', 'Q'),
    ('...', 'anonymous', '*', 'anonymous_open', 'space', 'Q'),
    ('...', 'organization', 'org1', 'organization', 'space', 'T'),
    ('member', 'organization', 'org1', 'perm_view', 'space', 'T'),
    ('...', 'space', 'S', 'space', 'page', 'A'),
    ('...', 'space', 'S', 'home_space', 'page', 'A'),
    ('...', 'user', '*', 'view_open', 'page', 'A'),
    ('...', 'anonymous', '*', 'view_open', 'page', 'A'),
    ('...', 'user', '*', 'edit_open', 'page', 'A'),
    ('...', 'anonymous', '*', 'edit_open', 'page', 'A'),
    ('...', 'page', 'A', 'parent', 'page', 'B'),
    ('...', 'space', 'S', 'home_space', 'page', 'B'),
    ('member', 'group', 'legal', 'restricted_viewer', 'page', 'B'),
    ('...', 'user', 'alice', 'restricted_viewer', 'page', 'B'),
    ('...', 'page', 'B', 'parent', 'page', 'C'),
    ('...', 'space', 'S', 'home_space', 'page', 'C'),
    ('...', 'user', 'alice', 'restricted_viewer', 'page', 'C'),
    ('...', 'user', 'bob', 'restricted_viewer', 'page', 'C'),
    ('...', 'page', 'B', 'parent', 'page', 'D'),
    ('...', 'space', 'S', 'home_space', 'page', 'D'),
    ('...', 'user', '*', 'view_open', 'page', 'D'),
    ('...', 'anonymous', '*', 'view_open', 'page', 'D'),
    ('...', 'user', '*', 'edit_open', 'page', 'D'),
    ('...', 'anonymous', '*', 'edit_open', 'page', 'D'),
    ('...', 'page', 'A', 'parent', 'page', 'E'),
    ('...', 'space', 'S', 'home_space', 'page', 'E'),
    ('...', 'user', '*', 'view_open', 'page', 'E'),
    ('...', 'anonymous', '*', 'view_open', 'page', 'E'),
    ('...', 'user', 'bob', 'restricted_editor', 'page', 'E'),
    ('...', 'page', 'E', 'parent', 'page', 'E1'),
    ('...', 'space', 'S', 'home_space', 'page', 'E1'),
    ('...', 'user', '*', 'view_open', 'page', 'E1'),
    ('...', 'anonymous', '*', 'view_open', 'page', 'E1'),
    ('...', 'user', '*', 'edit_open', 'page', 'E1'),
    ('...', 'anonymous', '*', 'edit_open', 'page', 'E1'),
    ('...', 'space', 'S', 'space', 'page', 'F'),
    ('...', 'space', 'S', 'home_space', 'page', 'F'),
    ('...', 'user', 'alice', 'restricted_viewer', 'page', 'F'),
    ('...', 'user', 'dave', 'restricted_viewer', 'page', 'F'),
    ('...', 'user', 'carol', 'restricted_editor', 'page', 'F'),
    ('...', 'space', 'S', 'space', 'page', 'G'),
    ('...', 'space', 'S', 'home_space', 'page', 'G'),
    ('...', 'user', 'frank', 'restricted_viewer', 'page', 'G'),
    ('...', 'space', 'S', 'space', 'page', 'H'),
    ('...', 'space', 'S', 'home_space', 'page', 'H'),
    ('...', 'user', 'gina', 'restricted_viewer', 'page', 'H'),
    ('...', 'space', 'P', 'space', 'page', 'P1'),
    ('...', 'space', 'P', 'home_space', 'page', 'P1'),
    ('...', 'user', '*', 'view_open', 'page', 'P1'),
    ('...', 'anonymous', '*', 'view_open', 'page', 'P1'),
    ('...', 'user', '*', 'edit_open', 'page', 'P1'),
    ('...', 'anonymous', '*', 'edit_open', 'page', 'P1'),
    ('...', 'page', 'P1', 'parent', 'page', 'P2'),
    ('...', 'space', 'P', 'home_space', 'page', 'P2'),
    ('...', 'user', 'alice', 'restricted_viewer', 'page', 'P2'),
    ('...', 'space', 'Q', 'space', 'page', 'Q1'),
    ('...', 'space', 'Q', 'home_space', 'page', 'Q1'),
    ('...', 'user', '*', 'view_open', 'page', 'Q1'),
    ('...', 'anonymous', '*', 'view_open', 'page', 'Q1'),
    ('...', 'user', '*', 'edit_open', 'page', 'Q1'),
    ('...', 'anonymous', '*', 'edit_open', 'page', 'Q1'),
    ('...', 'space', 'T', 'space', 'page', 'T1'),
    ('...', 'space', 'T', 'home_space', 'page', 'T1'),
    ('...', 'user', '*', 'view_open', 'page', 'T1'),
    ('...', 'anonymous', '*', 'view_open', 'page', 'T1'),
    ('...', 'user', '*', 'edit_open', 'page', 'T1'),
    ('...', 'anonymous', '*', 'edit_open', 'page', 'T1'),
    ('...', 'space', 'S', 'space', 'blogpost', 'BL1'),
    ('...', 'user', 'bob', 'restricted_viewer', 'blogpost', 'BL1'),
    # --- TK-323 additions (Data Center semantics; sources: build doc section 2) ---
    ('...', 'user', '*', 'archived', 'space', 'T'),                              # D13
    ('...', 'user', 'gina', 'perm_add_page', 'space', 'T'),                      # D13, C53
    ('...', 'user', 'sid', 'member', 'organization', 'org1'),                    # D2
    ('...', 'user', 'sid', 'sysadmin', 'organization', 'org1'),
    ('...', 'user', 'sid', 'perm_view', 'space', 'S'),                           # C42 tests the bypass, not a missing View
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
]

JIRA_WORLD = [
    ('...', 'user', 'ann', 'member', 'organization', 'J'),
    ('...', 'user', 'ben', 'member', 'organization', 'J'),
    ('...', 'user', 'cat', 'member', 'organization', 'J'),
    ('...', 'user', 'dan', 'member', 'organization', 'J'),
    ('...', 'user', 'lee', 'member', 'organization', 'J'),
    ('...', 'user', 'rex', 'member', 'organization', 'J'),
    ('...', 'user', 'asa', 'member', 'organization', 'J'),
    ('...', 'user', 'nik', 'member', 'organization', 'J'),
    ('...', 'user', 'ben', 'member', 'group', 'devs'),
    ('...', 'user', 'dan', 'browse_grant', 'permission_scheme', 'SCH1'),
    ('...', 'user', '*', 'browse_to_developers', 'permission_scheme', 'SCH1'),
    ('...', 'user', '*', 'browse_to_reporter', 'permission_scheme', 'SCH1'),
    ('...', 'user', '*', 'edit_to_developers', 'permission_scheme', 'SCH1'),
    ('...', 'user', '*', 'edit_to_assignee', 'permission_scheme', 'SCH1'),
    ('...', 'user', '*', 'create_to_developers', 'permission_scheme', 'SCH1'),
    ('...', 'user', 'ann', 'create_grant', 'permission_scheme', 'SCH1'),
    ('...', 'organization', 'J', 'organization', 'project', 'PRJ'),
    ('...', 'permission_scheme', 'SCH1', 'scheme', 'project', 'PRJ'),
    ('...', 'user', 'lee', 'lead', 'project', 'PRJ'),
    ('member', 'group', 'devs', 'role_developers', 'project', 'PRJ'),
    ('...', 'user', 'cat', 'role_developers', 'project', 'PRJ'),
    ('...', 'user', 'zed', 'role_developers', 'project', 'PRJ'),
    ('...', 'organization', 'J', 'organization', 'project', 'PRJ2'),
    ('...', 'permission_scheme', 'SCH1', 'scheme', 'project', 'PRJ2'),
    ('...', 'user', 'nik', 'role_developers', 'project', 'PRJ2'),
    ('...', 'project', 'PRJ2', 'project', 'ticket', 'K1'),
    ('...', 'project', 'PRJ', 'project', 'ticket', 'I1'),
    ('...', 'user', 'rex', 'reporter', 'ticket', 'I1'),
    ('...', 'user', 'asa', 'assignee', 'ticket', 'I1'),
    ('...', 'project', 'PRJ', 'project', 'ticket', 'I2'),
    ('...', 'user', 'rex', 'reporter', 'ticket', 'I2'),
    ('...', 'user', '*', 'has_level', 'ticket', 'I2'),
    ('...', 'anonymous', '*', 'has_level', 'ticket', 'I2'),
    ('...', 'security_level', 'L1', 'security_level', 'ticket', 'I2'),
    ('...', 'user', 'dan', 'member', 'security_level', 'L1'),
    ('...', 'user', 'ann', 'member', 'security_level', 'L1'),
    ('...', 'user', '*', 'to_reporter', 'security_level', 'L1'),
    ('...', 'project', 'PRJ', 'project', 'ticket', 'I3'),
    ('...', 'user', '*', 'has_level', 'ticket', 'I3'),
    ('...', 'anonymous', '*', 'has_level', 'ticket', 'I3'),
    ('...', 'security_level', 'L2', 'security_level', 'ticket', 'I3'),
    ('member', 'group', 'devs', 'member', 'security_level', 'L2'),
    ('...', 'project', 'PRJ', 'project', 'ticket', 'ST1'),
    ('...', 'ticket', 'I3', 'parent', 'ticket', 'ST1'),
    ('...', 'user', '*', 'has_level', 'ticket', 'ST1'),
    ('...', 'anonymous', '*', 'has_level', 'ticket', 'ST1'),
    ('...', 'security_level', 'L2', 'security_level', 'ticket', 'ST1'),
    ('...', 'project', 'PRJ', 'project', 'ticket', 'I10'),
    ('...', 'user', 'cat', 'assignee', 'ticket', 'I10'),
    ('...', 'user', '*', 'has_level', 'ticket', 'I10'),
    ('...', 'anonymous', '*', 'has_level', 'ticket', 'I10'),
    ('...', 'security_level', 'L5', 'security_level', 'ticket', 'I10'),
    ('...', 'user', '*', 'to_assignee', 'security_level', 'L5'),
    ('...', 'project', 'PRJ', 'project', 'ticket', 'I11'),
    ('...', 'user', '*', 'has_level', 'ticket', 'I11'),
    ('...', 'anonymous', '*', 'has_level', 'ticket', 'I11'),
    ('...', 'security_level', 'L6', 'security_level', 'ticket', 'I11'),
    ('...', 'user', '*', 'to_developers', 'security_level', 'L6'),
    ('...', 'user', '*', 'browse_public', 'permission_scheme', 'SPUB'),
    ('...', 'anonymous', '*', 'browse_public', 'permission_scheme', 'SPUB'),
    ('...', 'organization', 'J', 'organization', 'project', 'PUB'),
    ('...', 'permission_scheme', 'SPUB', 'scheme', 'project', 'PUB'),
    ('...', 'project', 'PUB', 'project', 'ticket', 'I4'),
    ('...', 'project', 'PUB', 'project', 'ticket', 'I5'),
    ('...', 'user', '*', 'has_level', 'ticket', 'I5'),
    ('...', 'anonymous', '*', 'has_level', 'ticket', 'I5'),
    ('...', 'security_level', 'L3', 'security_level', 'ticket', 'I5'),
    ('...', 'user', '*', 'member', 'security_level', 'L3'),
    ('...', 'anonymous', '*', 'member', 'security_level', 'L3'),
    ('...', 'project', 'PUB', 'project', 'ticket', 'I6'),
    ('...', 'user', '*', 'has_level', 'ticket', 'I6'),
    ('...', 'anonymous', '*', 'has_level', 'ticket', 'I6'),
    ('...', 'security_level', 'L4', 'security_level', 'ticket', 'I6'),
    ('...', 'user', 'ann', 'member', 'security_level', 'L4'),
    ('member', 'organization', 'J', 'browse_grant', 'permission_scheme', 'SOPEN'),
    ('...', 'organization', 'J', 'organization', 'project', 'OPEN'),
    ('...', 'permission_scheme', 'SOPEN', 'scheme', 'project', 'OPEN'),
    ('...', 'project', 'OPEN', 'project', 'ticket', 'I7'),
    ('...', 'user', '*', 'browse_to_reporter', 'permission_scheme', 'SREP'),
    ('...', 'organization', 'J', 'organization', 'project', 'REP'),
    ('...', 'permission_scheme', 'SREP', 'scheme', 'project', 'REP'),
    ('...', 'project', 'REP', 'project', 'ticket', 'I8'),
    ('...', 'user', 'rex', 'reporter', 'ticket', 'I8'),
    ('...', 'user', '*', 'browse_to_lead', 'permission_scheme', 'SLEAD'),
    ('...', 'organization', 'J', 'organization', 'project', 'LEAD'),
    ('...', 'permission_scheme', 'SLEAD', 'scheme', 'project', 'LEAD'),
    ('...', 'user', 'lee', 'lead', 'project', 'LEAD'),
    ('...', 'project', 'LEAD', 'project', 'ticket', 'I9'),
    # --- TK-323: Jira DC issue archiving (JD3; adminjiraserver archiving-an-issue-968669980) ---
    ('...', 'project', 'PRJ', 'project', 'ticket', 'I12'),
    ('...', 'user', '*', 'archived', 'ticket', 'I12'),
    ('...', 'anonymous', '*', 'archived', 'ticket', 'I12'),
]

CONFLUENCE_ROWS = [
    Row('C1', ('...', 'user', 'alice', 'can_view', 'page', 'A'), True, 'DOC'),
    Row('C2', ('...', 'user', 'eve', 'can_view', 'page', 'A'), False, 'DOC'),
    Row('C3', ('...', 'user', 'frank', 'can_view', 'page', 'A'), False, 'REASONED'),
    Row('C4', ('...', 'user', 'alice', 'can_view', 'page', 'B'), True, 'DOC'),
    Row('C5', ('...', 'user', 'carol', 'can_view', 'page', 'B'), True, 'DOC'),
    Row('C6', ('...', 'user', 'bob', 'can_view', 'page', 'B'), False, 'DOC'),
    Row('C7', ('...', 'user', 'alice', 'can_view', 'page', 'C'), True, 'DOC'),
    Row('C8', ('...', 'user', 'bob', 'can_view', 'page', 'C'), False, 'DOC'),
    Row('C9', ('...', 'user', 'carol', 'can_view', 'page', 'C'), False, 'DOC'),
    Row('C10', ('...', 'user', 'carol', 'can_view', 'page', 'D'), True, 'DOC'),
    Row('C11', ('...', 'user', 'bob', 'can_view', 'page', 'D'), False, 'DOC'),
    Row('C12', ('...', 'user', 'dave', 'can_view', 'page', 'B'), False, 'DOC'),
    Row('C13', ('...', 'user', 'dave', 'can_manage_restrictions', 'page', 'B'), True, 'DOC'),
    Row('C14', ('...', 'user', 'bob', 'can_view', 'page', 'E'), True, 'DOC'),
    Row('C15', ('...', 'user', 'bob', 'can_edit', 'page', 'E'), False, 'DOC'),
    Row('C16', ('...', 'user', 'carol', 'can_edit', 'page', 'E'), False, 'DOC'),
    Row('C17', ('...', 'user', 'carol', 'can_edit', 'page', 'A'), True, 'DOC'),
    Row('C18', ('...', 'user', 'alice', 'can_edit', 'page', 'A'), False, 'DOC'),
    Row('C19', ('...', 'user', 'carol', 'can_view', 'page', 'F'), True, 'DOC'),
    Row('C20', ('...', 'user', 'carol', 'can_edit', 'page', 'F'), True, 'DOC'),
    Row('C21', ('...', 'user', 'dave', 'can_view', 'page', 'F'), True, 'DOC'),
    Row('C22', ('...', 'user', 'dave', 'can_edit', 'page', 'F'), False, 'DOC'),
    Row('C23', ('...', 'user', 'carol', 'can_edit', 'page', 'E1'), True, 'DOC'),
    Row('C24', ('...', 'user', 'carol', 'can_edit', 'page', 'C'), False, 'REASONED'),
    Row('C25', ('...', 'user', 'frank', 'can_view', 'page', 'G'), False, 'REASONED'),
    Row('C26', ('...', 'user', 'gina', 'can_view', 'page', 'H'), False, 'DOC'),
    Row('C27', ('...', 'anonymous', 'visitor', 'can_view', 'page', 'P1'), True, 'DOC'),
    Row('C28', ('...', 'anonymous', 'visitor', 'can_view', 'page', 'P2'), False, 'DOC'),
    Row('C29', ('...', 'anonymous', 'visitor', 'can_view', 'page', 'A'), False, 'DOC'),
    Row('C30', ('...', 'anonymous', 'visitor', 'can_view', 'page', 'Q1'), False, 'DOC'),
    Row('C33', ('...', 'user', 'alice', 'can_view', 'page', 'P2'), True, 'DOC'),
    Row('C34', ('...', 'user', 'sam', 'can_view', 'page', 'C'), True, 'DOC'),
    Row('C35', ('...', 'user', 'sam', 'can_edit', 'page', 'A'), False, 'DOC'),
    Row('C36', ('...', 'user', 'eve', 'can_view', 'page', 'T1'), True, 'DOC'),
    Row('C37', ('...', 'user', 'frank', 'can_view', 'page', 'T1'), False, 'DOC'),
    Row('C38', ('...', 'user', 'bob', 'can_view', 'blogpost', 'BL1'), True, 'DOC'),
    Row('C39', ('...', 'user', 'alice', 'can_view', 'blogpost', 'BL1'), False, 'DOC'),
    Row('C40', ('...', 'user', 'carol', 'can_view_pages', 'space', 'S'), True, 'DOC'),
    Row('C41', ('...', 'user', 'frank', 'can_view', 'page', 'P1'), False, 'REASONED'),
    # --- TK-323 rows (Data Center). C31 / C32 (Cloud guest access) are RETIRED: DC has no guest
    # principal (build doc D4); their ids are never reused. Sources per row: build doc section 3.4.
    Row('C42', ('...', 'user', 'sid', 'can_view', 'page', 'B'), False, 'DOC'),
    Row('C43', ('...', 'user', 'sid', 'can_manage_restrictions', 'page', 'B'), True, 'DOC'),
    Row('C44', ('...', 'user', 'oli', 'can_view', 'page', 'C'), True, 'DOC'),
    # C45 UNCERTAIN (live behaviour). The DOC flag names what the current DC doc says; there is no
    #   UNCERTAIN flag value, and REASONED rows are pinned by list assertions. Documented widening
    #   (assign-space-permissions-139460: "even if your site is not Public") vs CONFSERVER-28946
    #   (fixed as a bug in 7.4.10 / 7.12.3 / 7.13.0). Owner question Q-O8.
    # Sabotage 2026-12-06 (logged_in_via_anonymous given the site switch back, the Cloud shape): 4 failed,
    #   test_confluence_doc_rows[oracle-C45] 'C45 (...): table says True, oracle says False' (same for
    #   set:py, set:roaring) and test_confluence_parity_engine_degrades_to_three_way_and_agrees_on_every_row.
    Row('C45', ('...', 'user', 'ola', 'can_view', 'page', 'Q1'), True, 'DOC'),
    Row('C46', ('...', 'user', 'eve', 'can_view', 'page', 'P1'), True, 'DOC'),
    Row('C47', ('...', 'anonymous', 'visitor', 'can_view', 'page', 'T1'), False, 'DOC'),
    Row('C48', ('...', 'user', 'adm', 'can_view', 'page', 'A'), False, 'REASONED'),
    Row('C49', ('...', 'user', 'lena', 'can_view', 'page', 'B'), True, 'DOC'),
    Row('C50', ('...', 'user', 'lena', 'can_view', 'page', 'C'), False, 'DOC'),
    Row('C51', ('...', 'user', 'alice', 'can_edit', 'blogpost', 'BL2'), True, 'DOC'),
    Row('C52', ('...', 'user', 'carol', 'can_edit', 'blogpost', 'BL2'), False, 'DOC'),
    Row('C53', ('...', 'user', 'gina', 'can_edit', 'page', 'T1'), True, 'DOC'),
    Row('C54', ('...', 'user', 'rhea', 'can_manage_restrictions', 'page', 'A'), True, 'DOC'),
    Row('C55', ('...', 'user', 'rhea', 'can_manage_restrictions', 'page', 'B'), False, 'DOC'),
]

JIRA_ROWS = [
    Row('J1', ('...', 'user', 'cat', 'can_view', 'ticket', 'I1'), True, 'DOC'),
    Row('J2', ('...', 'user', 'ben', 'can_view', 'ticket', 'I1'), True, 'DOC'),
    Row('J3', ('...', 'user', 'ann', 'can_view', 'ticket', 'I1'), False, 'DOC'),
    Row('J4', ('...', 'user', 'dan', 'can_view', 'ticket', 'I1'), True, 'DOC'),
    Row('J5', ('...', 'user', 'rex', 'can_view', 'ticket', 'I1'), True, 'DOC'),
    Row('J6', ('...', 'user', 'asa', 'can_view', 'ticket', 'I1'), False, 'DOC'),
    Row('J7', ('...', 'user', 'asa', 'can_edit', 'ticket', 'I1'), False, 'REASONED'),
    Row('J8', ('...', 'user', 'cat', 'can_edit', 'ticket', 'I1'), True, 'DOC'),
    Row('J9', ('...', 'user', 'dan', 'can_edit', 'ticket', 'I1'), False, 'DOC'),
    Row('J10', ('...', 'user', 'dan', 'can_view', 'ticket', 'I2'), True, 'DOC'),
    Row('J11', ('...', 'user', 'cat', 'can_view', 'ticket', 'I2'), False, 'DOC'),
    Row('J12', ('...', 'user', 'rex', 'can_view', 'ticket', 'I2'), True, 'DOC'),
    Row('J13', ('...', 'user', 'ann', 'can_view', 'ticket', 'I2'), False, 'DOC'),
    Row('J14', ('...', 'user', 'ben', 'can_view', 'ticket', 'I3'), True, 'DOC'),
    Row('J15', ('...', 'user', 'cat', 'can_view', 'ticket', 'I3'), False, 'DOC'),
    Row('J16', ('...', 'user', 'ben', 'can_view', 'ticket', 'ST1'), True, 'DOC'),
    Row('J17', ('...', 'user', 'cat', 'can_view', 'ticket', 'ST1'), False, 'DOC'),
    # J18: anonymous sees it by URL (this CHECK) but Jira search hides it (JRASERVER-38511); not modelled (DEC-32).
    Row('J18', ('...', 'anonymous', 'visitor', 'can_view', 'ticket', 'I4'), True, 'DOC'),
    Row('J19', ('...', 'user', 'zed', 'can_view', 'ticket', 'I4'), True, 'REASONED'),
    Row('J20', ('...', 'anonymous', 'visitor', 'can_view', 'ticket', 'I1'), False, 'DOC'),
    Row('J21', ('...', 'anonymous', 'visitor', 'can_view', 'ticket', 'I5'), True, 'DOC'),
    Row('J22', ('...', 'anonymous', 'visitor', 'can_view', 'ticket', 'I6'), False, 'DOC'),
    Row('J23', ('...', 'user', 'ann', 'can_view', 'ticket', 'I6'), True, 'DOC'),
    Row('J24', ('...', 'user', 'nik', 'can_view', 'ticket', 'I7'), True, 'DOC'),
    Row('J25', ('...', 'user', 'zed', 'can_view', 'ticket', 'I7'), False, 'REASONED'),
    Row('J26', ('...', 'anonymous', 'visitor', 'can_view', 'ticket', 'I7'), False, 'DOC'),
    # J27 stays excluded (BUG): DC KB allow-assignees-to-browse-issues-without-exposing-project-info-in-jira-data-center
    # calls the project-name leak an effect; treated as unintended under DEC-32 (build doc open call 2).
    Row('J27', ('...', 'user', 'nik', 'can_see_project', 'project', 'REP'), True, 'BUG'),
    Row('J28', ('...', 'user', 'nik', 'viewer', 'project', 'REP'), False, 'DOC'),
    Row('J29', ('...', 'user', 'nik', 'can_view', 'ticket', 'I8'), False, 'DOC'),
    Row('J30', ('...', 'user', 'rex', 'can_view', 'ticket', 'I8'), True, 'DOC'),
    Row('J31', ('...', 'user', 'lee', 'can_view', 'ticket', 'I9'), True, 'DOC'),
    Row('J32', ('...', 'user', 'ann', 'can_view', 'ticket', 'I9'), False, 'DOC'),
    Row('J33', ('...', 'user', 'zed', 'can_view', 'ticket', 'I1'), False, 'REASONED'),
    Row('J34', ('...', 'user', 'ann', 'can_create', 'project', 'PRJ'), True, 'DOC'),
    Row('J35', ('...', 'user', 'cat', 'can_view', 'ticket', 'I10'), True, 'DOC'),
    Row('J36', ('...', 'user', 'dan', 'can_view', 'ticket', 'I10'), False, 'DOC'),
    Row('J37', ('...', 'user', 'lee', 'can_view', 'ticket', 'I1'), False, 'DOC'),
    Row('J38', ('...', 'user', 'nik', 'can_view', 'ticket', 'K1'), True, 'DOC'),
    Row('J39', ('...', 'user', 'cat', 'can_view', 'ticket', 'K1'), False, 'DOC'),
    Row('J40', ('...', 'user', 'dan', 'can_view', 'ticket', 'K1'), True, 'DOC'),
    Row('J41', ('...', 'user', 'cat', 'can_view', 'ticket', 'I11'), True, 'DOC'),
    Row('J42', ('...', 'user', 'dan', 'can_view', 'ticket', 'I11'), False, 'DOC'),
    # --- TK-323 rows (Data Center) ---
    # J43 REASONED: a grant to Anyone covers licensed logged-in users too (owner rule 2026-12-06).
    Row('J43', ('...', 'user', 'nik', 'can_view', 'ticket', 'I4'), True, 'REASONED'),
    # J44 REASONED / UNCERTAIN: archived issues are "accessible only with a direct link"
    # (archiving-an-issue-968669980); that plain Browse suffices is community-sourced (Q-O6).
    Row('J44', ('...', 'user', 'cat', 'can_view', 'ticket', 'I12'), True, 'REASONED'),
    # J45: archived issues are read-only (same page). Control: J8 (cat can_edit I1) stays True.
    # Sabotage 2026-12-06 (can_edit back to `can_view and edit_grantee`, no `but not archived`): 4 failed,
    #   test_jira_doc_rows[{oracle,set:py,set:roaring,graph}-J45].
    Row('J45', ('...', 'user', 'cat', 'can_edit', 'ticket', 'I12'), False, 'DOC'),
]


#: A slice of W-J small enough for the ParityEngine, whose per-op full-grid parity is
#: superlinear on jira.fga (measured 2026-12-05c, paranoia off: 25 ops about 77 s, 40 ops about
#: 91 s even at grid_cap=40). Rows J1, J4, J10, J11 only.
J_SLICE_OBJECTS = {('permission_scheme', 'SCH1'), ('project', 'PRJ'), ('ticket', 'I1'),
                    ('ticket', 'I2'), ('security_level', 'L1'), ('organization', 'J')}
J_SLICE_ROWS = ('J1', 'J4', 'J10', 'J11')


def jira_slice():
    keep_subjects = {('user', 'cat'), ('user', 'dan'), ('user', '*')}
    out = []
    for t in JIRA_WORLD:
        sp, st, sn, rel, ot, on = t
        if (ot, on) not in J_SLICE_OBJECTS:
            continue
        if st == 'user' and (st, sn) not in keep_subjects:
            continue
        if st == 'anonymous' and rel != 'has_level':
            continue
        if rel in ('lead', 'create_grant', 'edit_to_developers', 'edit_to_assignee',
                   'create_to_developers', 'browse_to_reporter', 'reporter', 'assignee',
                   'to_reporter') or (st == 'group'):
            continue
        out.append(t)
    return out
