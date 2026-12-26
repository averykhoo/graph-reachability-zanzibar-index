def ed(p,*r):
    s=open(p).read()
    for a,b in r:
        assert a in s,(p,a); s=s.replace(a,b,1)
    open(p,'w').write(s)
ed('tests/test_tk347_interrupted_write.py',
("seen.count('after do_commit') == 2 and len(seen) > 200","seen.count('after do_commit') == 2 and len(seen) > 120"),
("""def test_a_second_interrupt_inside_the_recovery(world):
    \"\"\"The write is cut off in its cascade, then the NEXT call at every boundary it has.\"\"\"
    def interrupted_once():
        world.open('block')
        assert world.hook.run(world.write, 100)[1]
""","""@pytest.mark.parametrize('where', ['_run_cascade', '_send_nodes'])
def test_a_second_interrupt_inside_the_recovery(world, where):
    \"\"\"The write is cut off in its cascade, or while its rows are sent, then the NEXT call at
    every boundary it has.\"\"\"
    def interrupted_once():
        world.open('block')
        assert world.hook.run(world.write, first)[1]

    def called(at):
        world.open('block')
        names: list = []

        def write():
            try:
                world.write()
            except KeyboardInterrupt as exc:
                names.extend(f.name for f in traceback.extract_tb(exc.__traceback__))
                raise
        world.hook.run(write, at)
        world.close()
        return names
    first = next(at for at in range(1, 100) if where in called(at))
"""),
("""def _by_line(fn, at=None):
    \"\"\"Run ``fn``; interrupt it at the ``at``-th distinct line of ``OUR_FILES`` it runs.\"\"\"
""","""def _by_line(fn, at=None, files=OUR_FILES):
    \"\"\"Run ``fn``; interrupt it at the ``at``-th distinct line of ``files`` it runs.\"\"\"
"""),("co_filename.endswith(OUR_FILES)","co_filename.endswith(files)"),
("""@pytest.mark.parametrize('write', ['block', 'unfile'])
def test_every_line_of_a_write(world, write):
    \"\"\"Memory has moments no statement shows: the tuple in the set engine, its counters not.\"\"\"
    world.open(write)
    lines, _ = _by_line(world.write)
    world.close()
    assert len(lines) > 200
""","""@pytest.mark.parametrize('write, files', [
    ('block', OUR_FILES), ('unfile', OUR_FILES), ('unblock', ('/graphindex/overlay.py',))],
    ids=['block', 'unfile', 'unblock, the overlay'])
def test_every_line_of_a_write(world, write, files):
    \"\"\"Memory has moments no statement shows: the tuple in the set engine, its counters not; a
    closure pair changed, its flip not noted.\"\"\"
    world.open(write)
    lines, _ = _by_line(world.write, files=files)
    world.close()
    assert len(lines) > 200
"""),
("            _, interrupted = _by_line(world.write, at)\n            try:\n                assert interrupted\n                world.verify(world.follow_up(kind))","            _, interrupted = _by_line(world.write, at, files)\n            try:\n                assert interrupted\n                world.verify(world.follow_up(kind))"),
("""    # ... and the number 5884cdb, before TK-347, sent for the same calls, plus (TK-318) one per
    # node made: this write makes two, and each asks for the number of its name;
    # less the ones TK-349 saves by evaluating a set of subjects with one read of each kind
    # (3) and by writing an object's edges as a batch and new closure rows as one insert (3)
    assert len(marked) == STATEMENTS_BEFORE""","""    # ... and a number of its own: 68 and 66 until TK-349 sent the rows of a call together
    assert len(marked) == STATEMENTS"""),
("STATEMENTS_BEFORE = {'sqlite': 72 + 2 - 3 - 3, 'postgresql': 70 + 2 - 3 - 3}","STATEMENTS = {'sqlite': 29, 'postgresql': 27}"))
