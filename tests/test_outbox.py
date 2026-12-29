"""
P3 tests (boolean spec §4, §8.3): the delta outbox replaces in-memory delta lists.

  * stream equivalence: the drained outbox range reproduces exactly the flips the
    legacy list API used to return, order included;
  * rollback discards the transaction's outbox rows (deltas are transactional);
  * Edge.derived is set/cleared by processor writes only;
  * the delta-scoped verifier (§8.3) catches a seeded closure-maintenance bug at the
    moment and location it occurs.
"""

import pytest
from sqlmodel import Session, SQLModel, create_engine

from zanzibar.graphindex import Edge, ReachabilityIndex, IndexStore
from zanzibar.graphindex.invariants import InvariantViolation, verify_outbox_deltas
from zanzibar.graphindex.models import DeltaOutbox
from zanzibar.graphindex.outbox import drain_deltas, outbox_rows, outbox_watermark
from zanzibar.graphindex.pairform import start_in_rows_form, start_in_set_form
from zanzibar.graphindex.pairstore import iter_pairs
from zanzibar.schema import parse_openfga_schema
from tests.wildcard_helpers import make_wildcard_index


@pytest.fixture
def env():
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    session.add(IndexStore(id='s'))
    session.commit()
    yield session, ReachabilityIndex(session, store_id='s')
    session.close()


def _names(session, idx, deltas):
    """Render node-id deltas as (subject, object, action) name triples."""
    out = []
    for d in deltas:
        s = session.get(type(idx.node('...', 'x', 'probe', create_if_missing=True)), d.subject_id)
        o = session.get(type(s), d.object_id)
        out.append(((s.type, s.name, s.predicate), (o.type, o.name, o.predicate), d.action))
    return out


def test_outbox_stream_matches_legacy_flips(env):
    """The canonical transitive scenario: alice->g1 then g1->doc1 emits exactly the
    legacy flips (g1->doc1 direct + alice->doc1 transitive), in emission order."""
    session, idx = env

    idx.add_edge(..., 'user', 'alice', 'member', 'group', 'g1')
    session.commit()
    wm = outbox_watermark(session, 's')

    idx.add_edge('member', 'group', 'g1', 'viewer', 'document', 'doc1')
    session.commit()

    deltas = drain_deltas(session, 's', wm)
    alice = idx.node(..., 'user', 'alice', create_if_missing=False).id
    g1 = idx.node('member', 'group', 'g1', create_if_missing=False).id
    doc = idx.node('viewer', 'document', 'doc1', create_if_missing=False).id

    assert [(d.subject_id, d.object_id, d.action) for d in deltas] == [
        (alice, doc, 'ADDED'),      # transitive expansion emits first (core order)
        (g1, doc, 'ADDED'),         # then the direct edge
    ]
    assert all(d.store_id == 's' for d in deltas)

    # symmetric removal retires both, reverse flips
    wm = outbox_watermark(session, 's')
    idx.remove_edge('member', 'group', 'g1', 'viewer', 'document', 'doc1')
    session.commit()
    deltas = drain_deltas(session, 's', wm)
    assert sorted((d.subject_id, d.object_id, d.action) for d in deltas) == sorted([
        (alice, doc, 'REMOVED'), (g1, doc, 'REMOVED')])


def test_outbox_rows_are_transactional(env):
    """A rolled-back write leaves no outbox rows (deltas are part of the transaction)."""
    session, idx = env
    idx.add_edge(..., 'user', 'alice', 'viewer', 'document', 'doc1')
    session.rollback()
    assert outbox_rows(session, 's') == []
    idx.add_edge(..., 'user', 'alice', 'viewer', 'document', 'doc1')
    session.commit()
    assert len(outbox_rows(session, 's')) == 1


def test_watermark_keyset_pagination(env):
    session, idx = env
    assert outbox_watermark(session, 's') == 0
    idx.add_edge(..., 'user', 'a', 'viewer', 'document', 'd1')
    session.commit()
    wm1 = outbox_watermark(session, 's')
    idx.add_edge(..., 'user', 'b', 'viewer', 'document', 'd1')
    session.commit()
    assert outbox_watermark(session, 's') > wm1
    assert len(drain_deltas(session, 's', 0)) == 2
    assert len(drain_deltas(session, 's', wm1)) == 1


@pytest.mark.parametrize('form', ['rows', 'sets'])
def test_derived_flag_set_only_by_processor_writes(form):
    """Sets keep no flag: there only the processor's window lets a write into the derived
    relation through (TK-388)."""
    schema = '''
        type user
        type doc
          relations
            define banned: [user]
            define viewer: [user] but not banned
    '''
    rs = parse_openfga_schema(schema, enable_boolean=True)
    session, widx = make_wildcard_index(rs.schema_info)
    (start_in_set_form if form == 'sets' else start_in_rows_form)(session, 'test')
    session.commit()

    def flags():
        return [e.derived for e in iter_pairs(session, 'test') if e.derived is not False]

    def refused():
        """A write into the derived relation that is not the processor's (sets)."""
        if form == 'sets':
            for write in (widx.idx.add_edge, widx.idx.remove_edge):
                with pytest.raises(InvariantViolation, match='only the delta processor'):
                    write('...', 'user', 'alice', 'viewer', 'doc', 'd1')

    # ordinary (leaf) write: no derived flag anywhere. Flushed and rolled back, not
    # committed: an uncascaded leaf write on a boolean schema may not commit (TK3), and
    # running the cascade here would mint the derived edge the next step writes by hand.
    widx.add_tuple('...', 'user', 'alice', 'viewer.0', 'doc', 'd1')
    session.flush()
    assert all(not e.derived for e in iter_pairs(session, 'test'))
    session.rollback()
    refused()

    # processor write into the derived-public family: direct edge flagged
    widx.idx.node('viewer', 'doc', 'd1', create_if_missing=True, implicit=False)  # as it does
    widx.processor_writes = True
    widx.add_tuple('...', 'user', 'alice', 'viewer', 'doc', 'd1')
    widx.processor_writes = False
    session.commit()
    direct = [e for e in iter_pairs(session, 'test') if e.direct_edge_count]
    assert len(direct) == 1 and direct[0].direct_edge_count == 1
    assert flags() == ([True] if form == 'rows' else [None])
    refused()

    # processor removal clears it (row deleted entirely here)
    widx.processor_writes = True
    widx.remove_tuple('...', 'user', 'alice', 'viewer', 'doc', 'd1')
    widx.processor_writes = False
    session.commit()
    assert all(not e.derived for e in iter_pairs(session, 'test'))
    assert not [e for e in iter_pairs(session, 'test') if e.direct_edge_count]
    refused()
    session.close()


# ---------------------------------------------------------------------------
# Delta-scoped verification (§8.3): catches maintenance bugs at their moment
# ---------------------------------------------------------------------------

def test_delta_verifier_clean_on_real_ops(env):
    session, idx = env
    wm = outbox_watermark(session, 's')
    idx.add_edge(..., 'user', 'alice', 'member', 'group', 'g1')
    idx.add_edge('member', 'group', 'g1', 'viewer', 'document', 'doc1')
    session.flush()
    verify_outbox_deltas(session, 's', wm)      # no violation


def test_delta_verifier_catches_seeded_closure_bug(env):
    """Seed the classic maintenance bug: a direct edge row written WITHOUT its
    transitive closure rows. The emitted delta then disagrees with BFS-over-direct
    for the missing transitive pair -- exactly what §8.3 exists to catch."""
    session, idx = env
    start_in_rows_form(session, 's')                 # the planted damage is an edge row
    idx.add_edge(..., 'user', 'alice', 'member', 'group', 'g1')
    session.commit()
    wm = outbox_watermark(session, 's')

    # bug simulation: add g1->doc1 direct row + its outbox flip, but "forget" the
    # transitive alice->doc1 closure row (bypassing _add_direct_edge_unsafe).
    g1 = idx.node('member', 'group', 'g1', create_if_missing=False)
    doc = idx.node('viewer', 'document', 'doc1', create_if_missing=True)
    alice = idx.node(..., 'user', 'alice', create_if_missing=False)
    session.add(Edge(store_id='s', subject_id=g1.id, object_id=doc.id,
                       direct_edge_count=1, indirect_edge_count=1))
    session.add(DeltaOutbox(store_id='s', subject_node_id=g1.id,
                              object_node_id=doc.id, action='ADDED'))
    # the missing closure row means alice->doc is BFS-reachable but has no row; a
    # delta for that pair makes the verifier compare the two:
    session.add(DeltaOutbox(store_id='s', subject_node_id=alice.id,
                              object_node_id=doc.id, action='ADDED'))
    session.flush()

    with pytest.raises(InvariantViolation, match='delta-scoped'):
        verify_outbox_deltas(session, 's', wm)
    session.rollback()


def test_delta_verifier_catches_false_removal_claim(env):
    """An outbox row claiming REMOVED while the pair is still reachable must fail."""
    session, idx = env
    idx.add_edge(..., 'user', 'alice', 'viewer', 'document', 'doc1')
    session.commit()
    wm = outbox_watermark(session, 's')

    alice = idx.node(..., 'user', 'alice', create_if_missing=False)
    doc = idx.node('viewer', 'document', 'doc1', create_if_missing=False)
    session.add(DeltaOutbox(store_id='s', subject_node_id=alice.id,
                              object_node_id=doc.id, action='REMOVED'))
    session.flush()

    with pytest.raises(InvariantViolation, match='delta-scoped'):
        verify_outbox_deltas(session, 's', wm)
    session.rollback()


def test_self_pair_is_reachable_only_through_a_cycle(env):
    """A closure row (s, s) is real only when a cycle returns to s. Planted (s, s)
    row plus an ADDED claim with no cycle must fail; with a real direct-edge cycle the
    same claim is consistent. Calls the verifier directly: at commit the cycle half
    would raise I2 first.

    Sabotage (2026-12-23, TK-339 S2): ``bfs_reaches`` seeds its answer with the source
    (``dst in seen`` counts as reached). Both older pins stay green under it (their
    endpoints are distinct); this one goes red, observed ``1 failed, 8 passed in
    2.99s``, ``Failed: DID NOT RAISE InvariantViolation`` on the no-cycle plant."""
    session, idx = env
    start_in_rows_form(session, 's')                 # the planted rows are edge rows
    idx.add_edge(..., 'user', 'alice', 'member', 'group', 'g1')
    session.commit()
    wm = outbox_watermark(session, 's')
    g1 = idx.node('member', 'group', 'g1', create_if_missing=False)
    alice = idx.node(..., 'user', 'alice', create_if_missing=False)
    assert list(iter_pairs(session, 's'))             # the store is not empty

    def plant(node):
        session.add(Edge(store_id='s', subject_id=node.id, object_id=node.id,
                         direct_edge_count=0, indirect_edge_count=1))
        session.add(DeltaOutbox(
            store_id='s', subject_node_id=node.id, object_node_id=node.id,
            action='ADDED', subject_type=node.type, subject_name=node.name,
            subject_predicate=node.predicate, object_type=node.type,
            object_name=node.name, object_predicate=node.predicate))
        session.flush()

    plant(g1)                                 # (g1, g1), no cycle
    assert len(outbox_rows(session, 's', wm)) == 1
    with pytest.raises(InvariantViolation, match='delta-scoped'):
        verify_outbox_deltas(session, 's', wm)
    session.rollback()

    # now a real cycle g1 -> alice (alice -> g1 exists): (g1, g1) is reachable
    wm = outbox_watermark(session, 's')
    session.add(Edge(store_id='s', subject_id=g1.id, object_id=alice.id,
                     direct_edge_count=1, indirect_edge_count=1))
    plant(g1)
    verify_outbox_deltas(session, 's', wm)           # consistent: no violation
    session.rollback()


def test_paranoia_runs_delta_verifier_per_commit():
    """make_wildcard_index wires §8.3 into every commit: a seeded bad delta aborts.

    The planted row carries its denormalized endpoints and the test names the clause
    (``match='delta-scoped'``): without them I10 (``missing denormalized endpoints``)
    raises first, and the bare ``pytest.raises(InvariantViolation)`` this pin used to
    be passed with the verifier call deleted. Sabotage (2026-12-23, TK-339 S1): delete
    the ``verify_outbox_deltas`` call in ``ParanoiaGuard.before_commit``. The OLD
    pin: GREEN (``8 passed in 2.37s``, the vacuity); this one: RED, observed
    ``1 failed, 8 passed in 1.94s``, ``Failed: DID NOT RAISE InvariantViolation``."""
    schema = '''
        type user
        type doc
          relations
            define viewer: [user]
    '''
    rs = parse_openfga_schema(schema)
    session, widx = make_wildcard_index(rs.schema_info)
    widx.add_tuple('...', 'user', 'alice', 'viewer', 'doc', 'd1')
    session.commit()

    alice = widx.idx.node('...', 'user', 'alice', create_if_missing=False)
    d1 = widx.idx.node('viewer', 'doc', 'd1', create_if_missing=False)
    # d1 -> alice is not reachable: the claim is false, and only the verifier says so
    session.add(DeltaOutbox(
        store_id='test', subject_node_id=d1.id, object_node_id=alice.id, action='ADDED',
        subject_type=d1.type, subject_name=d1.name, subject_predicate=d1.predicate,
        object_type=alice.type, object_name=alice.name, object_predicate=alice.predicate))
    with pytest.raises(InvariantViolation, match='delta-scoped'):
        session.commit()
    session.rollback()
    session.close()
