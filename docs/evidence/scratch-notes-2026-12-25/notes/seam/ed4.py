def ed(p,*r):
    s=open(p).read()
    for a,b in r:
        assert a in s,(p,a); s=s.replace(a,b,1)
    open(p,'w').write(s)
ed('tests/test_tk342_autoflush_off.py',
("#: ``module[.Class]`` -> {public name: why it is NOT decorated}","""#: Every method of it runs inside a write call: ``write_call`` flushes what is pending first, and
#: the rows it changes are never pending on the session (they are Core statements).
INSIDE_A_WRITE_CALL = {'graphindex.overlay.Overlay'}
#: ``module[.Class]`` -> {public name: why it is NOT decorated}"""),
("WRITE = 'inside a write call, on rows that are never pending on the session'\n","STATEMENT = 'one Core statement for a caller that is decorated'\n"),
("              'assert_write_lock_effective try_row_write_lock is_read_only analyze_table',\n","              'assert_write_lock_effective try_row_write_lock is_read_only analyze_table',\n        STATEMENT: 'rows_by_id rows_of_block recorders reached_names insert_rows update_rows '\n                   'delete_rows',\n"),
("    'graphindex.outbox': {\n","    'graphindex.overlay': {MEMORY: 'opened', 'flushes first': 'write_call'},\n    'graphindex.outbox': {\n"),
("            elif (inspect.isclass(obj) and not issubclass(obj, BaseException)\n","            elif (inspect.isclass(obj) and not issubclass(obj, BaseException)\n                  and f'{short}.{obj.__name__}' not in INSIDE_A_WRITE_CALL\n"))
ed('tests/test_tk349_set_evaluation.py',("""    2026-12-25 on SQLite with 10 and 30 people: 71 and 71, and 72 and 72 with
    ``_remember_nodes`` doing nothing (the permanent sabotage here). Before the batches:
    353 and 953, and 363 and 983.\"\"\"
""","""    2026-12-25 on SQLite with 10 and 30 people: NNN, and MMM with ``Overlay.find`` and
    ``Overlay.load_nodes`` asking for one node at a time (the permanent sabotage here). Before
    the overlay 71 and 71, before the batches 353 and 953.\"\"\"
"""),("""            monkeypatch.setattr(core.ReachabilityIndex, '_remember_nodes', lambda self, nodes: None)
""","""            for name in ('find', 'load_nodes'):
                real = getattr(overlay.Overlay, name)
                monkeypatch.setattr(overlay.Overlay, name, lambda self, some, real=real: {
                    k: v for one in some for k, v in real(self, [one]).items()})
"""),("    assert got[True, 10] == got[True, 30] < got[False, 30] == got[False, 10], got","    assert got[True, 10] == got[True, 30] < got[False, 10] < got[False, 30], got"),
("        assert len(seen) == 2 + 5 + 4 * 3 + 4\n","        assert len(seen) == 2 + 5 + 4 * 3 + 2          # what one row holds, not two reads of 500\n"))
ed('tests/test_tk349_edge_batches.py',("""        if len(self.flips) == 4:                               # two people, two rows each
            self.flips.pop()
""","""        if self.flips:
            self.flips.pop()
"""),("""        assert got['DeltaProcessor', way, 10] == got['DeltaProcessor', way, 30] <= 140, got
        assert got['OneEdge', way, 30] > got['OneEdge', way, 10] + 400, got
""","""        assert got['DeltaProcessor', way, 10] == got['DeltaProcessor', way, 30] <= 50, got
        assert got['OneEdge', way, 30] >= got['OneEdge', way, 10] + 20, got     # one read each
"""),("""            with _statements(engine) as seen:
                assert keys(rows)
""","""            with _statements(engine) as seen, w.widx.idx._write_call():
                assert keys(rows)
"""))
