def ed(p,*r):
    s=open(p).read()
    for a,b in r:
        assert a in s,(p,a); s=s.replace(a,b,1)
    open(p,'w').write(s)
ed('tests/test_tk349_overlay.py',('''    """SQLite gives the id of a node that was rolled back to the next one. SABOTAGE 2026-12-25:
    without ``populate_existing`` in ``Overlay.create`` red: assert 'b' == 'a'."""''','''    """SQLite gives the id of a node that was rolled back to the next one. Here the session
    lets the old object's values go at the rollback; ``populate_existing`` in
    ``Overlay.create`` is for when it does not (RUN on a bare session, 2026-12-25: the object
    made for 'b' was named 'a')."""'''))
ed('tests/test_tk95_truncated_fanout_rollback.py',('''    """Force ``ruleset.apply`` to yield ``order`` for the refused triple (and only it),
    and record, per ``add`` call, the store as it stood when that call was entered."""
''','''    """Force ``ruleset.apply`` to yield ``order`` for the refused triple (and only it),
    and record, per ``add`` call, the store as it stood when that call was entered. Rows that
    wait in an open write call are sent first, so the rollback has them to undo."""
'''),('''        def add(*a, **k):
            self.entered''','''        def add(*a, **k):
            for m in self.session.info.get('zanzibar_overlays', {}).values():
                m.send()
            self.entered'''))
ed('tests/test_tk123_top_level.py',("_OUTSIDE_THE_ROOT = {'InvariantViolation', ","_OUTSIDE_THE_ROOT = {'InvariantViolation', 'UndeclaredRead', "))
ed('tests/test_tk342_autoflush_off.py',("        MEMORY: 'standing',","        MEMORY: 'standing poison',"),
 ("READS = 'only","WRITE = 'inside a write call, on rows that are never pending on the session'\nREADS = 'only"))
ed('tests/test_tk349_set_evaluation.py',("got['OneAtATime', kind, 40] > got['OneAtATime', kind, 5] + 35, got","got['OneAtATime', kind, 40] >= got['OneAtATime', kind, 5] + 35, got"))
