"""The independent last look at TK-363 (2026-12-27): red on b71f31e."""
import contextlib
import types

import pytest

from benchmarks import full_scale as fs


def _memory(tmp_path, removes):
    """The memory stage after a writes stage killed in the removal of ``wide``, whose tuple is still in."""
    plans = [dict(kind=k, wide=False, reps=[dict(ops=[('add', (k,))])]) for k in ('wide', 'fine')]
    out = tmp_path / 'o.jsonl'
    fs.emit(dict(out=str(out), key=dict(run='r')), 'stopped', stage='writes', why='time', where='wide delete 0')
    there, recs, ran = {('wide',)}, [], []

    def write(op, raw):
        if not removes:
            raise RuntimeError('no')
        assert op == 'remove'
        there.discard(raw)
    e = types.SimpleNamespace(write=write, reopen=lambda: None, session=types.SimpleNamespace(rollback=lambda: None))
    s = types.SimpleNamespace(
        spec=dict(out=str(out), key=dict(run='r'), job=str(tmp_path / 'job')), side=fs.GraphSide, connect=lambda: types.SimpleNamespace(dispose=lambda: None), a=types.SimpleNamespace(call_cap=5),
        questions=lambda: dict(checks=[], lookups=[], reverses=[], writes=plans), answered=dict, opened=lambda s: e, at=lambda what: None, stored=lambda raw: raw in there,
        meter=types.SimpleNamespace(close=lambda: None), warm=lambda e, plan: None, forked=lambda work, name: ran.append((name, set(there))),
        emit=lambda phase, **kw: recs.append(dict(kw, phase=phase)), write_info=fs.Stage.write_info, stopped=False)
    s.unmade = types.MethodType(fs.Stage.unmade, s)
    with contextlib.suppress(AttributeError):
        s.put_back = types.MethodType(fs.Stage.put_back, s)
    fs.Stage.memory(s)
    return ran, recs, s


def test_what_a_killed_writes_stage_left_in_is_taken_back_before_memory_is_measured(tmp_path):
    """On b71f31e the calls ran with the wide tuple in: "a page is restricted" held 6.0 MB where 2.4 was true."""
    ran, _, s = _memory(tmp_path, True)
    assert ran == [('memory, insert: fine', set()), ('memory, delete: fine', set())] and not s.stopped


def test_what_cannot_be_taken_back_stops_the_memory_stage(tmp_path):
    ran, recs, s = _memory(tmp_path, False)
    assert not ran and s.stopped and [r['stages'] for r in recs if r['phase'] == 'not_run'] == [['memory']]


@pytest.mark.parametrize('covers_all', [False, True])
def test_the_names_of_the_bitmap_are_the_names_the_library_hands_over(covers_all):
    from zanzibar.bitmap_lookup import resolve_lookup
    from zanzibar.setengine.setops import RoaringSets
    e = fs.Engine.__new__(fs.Engine)
    e.can_see = lambda user, obj, ids, of, relation: resolve_lookup(['b', 'a'], ids, RoaringSets, covers_all=covers_all, excluded=['z'] if covers_all else [])
    got = e.bitmap_names('u1', 'doc', relation='view')
    assert got.keys == {('doc', 'a', 'view'), ('doc', 'b', 'view')} and got.markers == ({('doc', 'view')} if covers_all else set())
    assert got.excluded_keys == ({('doc', 'z', 'view')} if covers_all else set())


def test_three_engines_with_three_answers_are_all_marked():
    """On b71f31e the graph index's column stood unmarked: only two engines that agreed were seen as a dispute."""
    def column(engine):
        return [dict(engine=engine, db='sqlite', phase='op', op='expand', answers={'q': engine})]
    bad, _ = fs.compare({(e, 'sqlite'): column(e) for e in ('graph', 'set', 'bitmap')})
    assert {c[0] for c in bad} == {'graph', 'set', 'bitmap'} and all(w['expand'].startswith('DISPUTED') for w in bad.values())


def test_the_names_of_both_calls_are_held_against_the_numbers():
    """Survived on b71f31e: ``same_sizes`` left out for the names of a person."""
    import inspect
    text = inspect.getsource(fs.Stage.reads) + inspect.getsource(fs.Stage.group_reads)
    assert "for op in ('what can X see, names', 'what can X see, names of the bitmap'):\n                self.same_sizes(op, kept)" in text
    assert 'self.same_sizes(by_name, kept)' in text
