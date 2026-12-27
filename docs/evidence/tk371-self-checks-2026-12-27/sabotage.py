"""TK-371: each new check broken alone in a COPY of the tree, and what the tests then print.

``python sabotage.py <repo> <scratch dir> [name ...]``; ``ZANZIBAR_TEST_DSN`` runs on a server.
A run that stays green prints ``SURVIVED``.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys

G = 'src/zanzibar/graphindex/'
A, S, I = G + 'pairaudit.py', G + 'pairstore.py', G + 'invariants.py'
T = 'tests/test_tk371_self_checks.py'
PLANT = f'{T}::test_a_planted_fault_is_refused_at_commit'

#: name -> (file, old, new, tests)
BREAKS = {
    'no probe of reach_out': (A, 'if not masks[s, o >> out_bits] >> (o & (1 << out_bits) - 1) & 1:',
                              'if False:', PLANT),
    'counts of the directions not compared': (A, 'if total != in_out:', 'if False:', PLANT),
    'miscount not raised': (A, '            _fail(miscount)', '            pass', PLANT),
    'direct over paths': (A, 'if direct > n:', 'if False:', PLANT),
    'no-pair rule': (A, 'if linked and not any(', 'if False and not any(', PLANT),
    'orphans': (A, '    audit.check_orphans()\n', '', PLANT),
    'dead target in reach_out': (A, 'if node is None:\n                        _fail',
                                 'if node is None:\n                        continue\n                        _fail', PLANT),
    'dead member in reach_in': (A, 'if s not in self.nodes:', 'if False:', PLANT),
    'empty reach_in row': (A, "                _fail(f'an empty {where}')",
                           '                continue', PLANT),
    'empty reach_out row': (A, 'if not mask:\n                    _fail',
                            'if False:\n                    _fail', PLANT),
    'empty family row': (A, 'if not mask:\n                _fail',
                         'if False:\n                _fail', PLANT),
    'empty reach_where row': (A, 'if not 0 < chunks < 1 << width:', 'if chunks < 0:', PLANT),
    'family: dead id': (A, "if node is None:\n                _fail",
                        "if node is None:\n                continue\n                _fail", PLANT),
    'family: wildcard': (A, 'elif node.wildcard:', 'elif False:', PLANT),
    'family: born twice': (A, 'elif len(families) > 1:', 'elif False:', PLANT),
    'family: not its own': (A, 'elif families[0] != (node.type, node.predicate):',
                            'elif False:', PLANT),
    'family: node not listed': (A, 'if not node.wildcard and i not in listed:', 'if False:', PLANT),
    'reach_where not compared': (A, 'if where is not None:', 'if False:', PLANT),
    'edge rows under the mark': (S, ".where(_edge.c.store_id == store_id).limit(1)).first():",
                                 ".where(_edge.c.store_id == store_id).limit(0)).first():", PLANT),
    'pair rows without the mark': (S, '    conn = session.connection()\n    there',
                                   '    return None\n    conn = session.connection()\n    there',
                                   PLANT),
    'family table not asked': (S, "((ReachFamily, 'store_id'), ", '(',
                               f'{T}::test_edge_rows_beside_pair_rows_on_a_rows_store'),
    'in table not asked': (S, "(ReachIn, 'object_id'),", '',
                           f'{T}::test_edge_rows_beside_pair_rows_on_a_rows_store'),
    'out table not asked': (S, "(ReachOut, 'subject_id'), ", '',
                            f'{T}::test_edge_rows_beside_pair_rows_on_a_rows_store'),
    'where table not asked': (S, ", (ReachWhere, 'subject_id'))", ')',
                              f'{T}::test_edge_rows_beside_pair_rows_on_a_rows_store'),
    'missing tables not skipped': (S, 'if table.name not in there:', 'if False:',
                                   f'{T}::test_a_rows_store_without_the_pair_tables_is_audited'),
    'recount without the direct path': (A, 'paths[m] += direct\n', 'paths[m] += 0\n',
                                        f'{T}::test_a_history_under_the_whole_store_checks'),
    'set store reads derived=False': (S, 'StoredPair(s, o, direct, paths, None)',
                                      'StoredPair(s, o, direct, paths, False)',
                                      f'{T}::test_a_history_under_the_whole_store_checks'),
    'no derived holders on sets': (I, 'flagged = e.derived\n        if flagged is None:',
                                   'flagged = e.derived\n        if False:',
                                   f'{T}::test_a_residue_that_overlaps_a_derived_edge'),
    'inserted pairs not told': (G + 'overlay.py',
                                'note_edge_flips(self.session, self.store_id, new, was_present=False)',
                                'pass', f'{T}::test_a_flip_the_outbox_does_not_report'),
    'born twice in one call': (G + 'pairsets.py', 'if len({i for i, _, _ in nodes}) != len(nodes):',
                               'if False:', f'{T}::test_a_node_listed_twice_in_one_call_is_refused'),
    'audit keeps every pair': (I, "_load(session, store_id, every_pair=False)",
                               "_load(session, store_id)",
                               f'{T}::test_the_audit_holds_direct_pairs_only'),
    'build ignores the mark': (G + 'bulk_build.py', 'pair_sets = pair_sets or session.execute(',
                               'pair_sets = pair_sets or False and session.execute(',
                               f'{T}::test_a_build_into_a_marked_store_writes_sets'),
    'residue level audits everything': (
        I, 'check_residue_hygiene(sess, self.store_id, self.schema_info)\n                if',
        'check_residue_hygiene(sess, self.store_id, self.schema_info)\n                '
        'check_invariants(sess, self.store_id, self.schema_info)\n                if',
        f'{T}::test_residue_paranoia_does_not_audit_the_store'),
    'no check at a savepoint release': (
        I, '        sess.flush()   # before_commit fires',
        '        if sess.in_nested_transaction():\n            return\n'
        '        sess.flush()   # before_commit fires',
        f'{T}::test_a_savepoint_under_full_paranoia'),
    'sets build does not tell the guard': (
        G + 'bulk_build.py', '    note_bulk_load(session, index_store_id)',
        '    if not pair_sets:\n        note_bulk_load(session, index_store_id)',
        'tests/test_tk367_pair_builder.py::test_who_tells_the_self_checks'),
    'server cursor in the audit (server only)': (
        A, 'query.where(_NODE.c.store_id == store_id))}',
        'query.where(_NODE.c.store_id == store_id).execution_options(yield_per=10))}',
        f'{T}::test_the_audit_reads_on_an_autocommit_session'),
}


def main(repo, scratch, names):
    tree = pathlib.Path(scratch) / 'tree'
    shutil.rmtree(tree, ignore_errors=True)
    shutil.copytree(repo, tree, ignore=shutil.ignore_patterns('.git', '__pycache__', 'lean',
                                                              '.hypothesis'))
    subprocess.run(['git', 'init', '-q'], cwd=tree, check=True)     # the suite asks git
    env = dict(os.environ, PYTHONPATH=f'{tree}{os.pathsep}{tree}/src', PYTHONDONTWRITEBYTECODE='1')
    for name in names or BREAKS:
        file, old, new, tests = BREAKS[name]
        path = tree / file
        clean = path.read_text()
        assert clean.count(old) == 1, (name, clean.count(old))
        path.write_text(clean.replace(old, new))
        run = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', tests],
                             cwd=tree, env=env, capture_output=True, text=True)
        path.write_text(clean)
        out = run.stdout
        said = sorted({re.sub(r'\s+', ' ', line[1:].strip())[:200] for line in out.splitlines()
                       if re.match(r'E +(\w+\.)*\w*(Error|Violation|Failed|assert|Failed:|Actual)', line)
                       or line.startswith('E         Actual')})
        red = re.findall(r'^FAILED \S+?::(.+?)(?: - .*)?$', out, re.M)
        print(f'## {name}: ' + ((out + run.stderr).strip().splitlines()[-1] if run.returncode else 'SURVIVED'))
        for test in red:
            print(f'   red {test}')
        for line in said[:6]:
            print(f'   E {line}')
        sys.stdout.flush()


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
