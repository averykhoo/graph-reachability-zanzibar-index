"""
The changes a write makes (boolean spec §4, §8.3):

  * the list reproduces exactly the flips of a write, order included;
  * only the processor's window writes a direct edge into a derived relation (TK-388);
  * a closure-maintenance bug is refused: by the recount of the pair sets, or, where the
    cascade was told something that is not stored, by ``check_changes_reported``.
"""

import pytest
from sqlmodel import Session, SQLModel, create_engine

from zanzibar.graphindex import ReachabilityIndex, IndexStore, stored_pairs
from zanzibar.graphindex.invariants import (InvariantViolation, check_changes_reported,
                                            check_invariants)
from zanzibar.graphindex.overlay import Overlay
from zanzibar.graphindex.pairstore import iter_pairs
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_openfga_schema
from tests.wildcard_helpers import make_wildcard_index, plant_pairs


@pytest.fixture
def env():
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    session.add(IndexStore(id='s'))
    session.commit()
    yield session, ReachabilityIndex(session, store_id='s')
    session.close()


def test_the_changes_of_a_write_are_its_flips(env, changes):
    """The canonical transitive scenario: alice->g1 then g1->doc1 makes exactly two flips
    (g1->doc1 direct and alice->doc1 transitive), in emission order."""
    session, idx = env

    idx.add_edge(..., 'user', 'alice', 'member', 'group', 'g1')
    session.commit()
    mark = len(changes)

    idx.add_edge('member', 'group', 'g1', 'viewer', 'document', 'doc1')
    session.commit()

    made = changes.of('s', mark)
    alice = idx.node(..., 'user', 'alice', create_if_missing=False).id
    g1 = idx.node('member', 'group', 'g1', create_if_missing=False).id
    doc = idx.node('viewer', 'document', 'doc1', create_if_missing=False).id

    assert [(c.subject_node_id, c.object_node_id, c.action) for c in made] == [
        (alice, doc, 'ADDED'),      # transitive expansion emits first (core order)
        (g1, doc, 'ADDED'),         # then the direct edge
    ]

    # symmetric removal retires both, reverse flips
    mark = len(changes)
    idx.remove_edge('member', 'group', 'g1', 'viewer', 'document', 'doc1')
    session.commit()
    assert sorted((c.subject_node_id, c.object_node_id, c.action)
                  for c in changes.of('s', mark)) == sorted([
                      (alice, doc, 'REMOVED'), (g1, doc, 'REMOVED')])


def test_only_the_processor_writes_a_derived_relation():
    """No flag is stored: the processor's window is what lets a write into the derived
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

    def refused():
        """A write into the derived relation that is not the processor's."""
        for write in (widx.idx.add_edge, widx.idx.remove_edge):
            with pytest.raises(InvariantViolation, match='only the delta processor'):
                write('...', 'user', 'alice', 'viewer', 'doc', 'd1')

    # ordinary (leaf) write. Flushed and rolled back, not
    # committed: an uncascaded leaf write on a boolean schema may not commit (TK3), and
    # running the cascade here would mint the derived edge the next step writes by hand.
    widx.add_tuple('...', 'user', 'alice', 'viewer.0', 'doc', 'd1')
    session.flush()
    session.rollback()
    refused()

    # processor write into the derived-public family
    widx.idx.node('viewer', 'doc', 'd1', create_if_missing=True, implicit=False)  # as it does
    widx.processor_writes = True
    widx.add_tuple('...', 'user', 'alice', 'viewer', 'doc', 'd1')
    widx.processor_writes = False
    session.commit()
    direct = [e for e in iter_pairs(session, 'test') if e.direct_edge_count]
    assert len(direct) == 1 and direct[0].direct_edge_count == 1
    refused()

    # processor removal
    widx.processor_writes = True
    widx.remove_tuple('...', 'user', 'alice', 'viewer', 'doc', 'd1')
    widx.processor_writes = False
    session.commit()
    assert not [e for e in iter_pairs(session, 'test') if e.direct_edge_count]
    refused()
    session.close()


# ---------------------------------------------------------------------------
# Closure-maintenance bugs are refused at the write that makes them
# ---------------------------------------------------------------------------

def test_a_missing_transitive_pair_is_refused(env):
    """A direct edge written WITHOUT its transitive closure pairs: the recount of the pair
    sets from the direct edges names the missing one."""
    session, idx = env
    idx.add_edge(..., 'user', 'alice', 'member', 'group', 'g1')
    session.commit()

    g1 = idx.node('member', 'group', 'g1', create_if_missing=False)
    doc = idx.node('viewer', 'document', 'doc1', create_if_missing=True)
    session.flush()
    plant_pairs(session, 's', {(g1.id, doc.id): (1, 1)})

    with pytest.raises(InvariantViolation, match='pair sets: path count of'):
        check_invariants(session, 's')
    session.rollback()


def test_a_removal_claimed_for_a_stored_pair_is_refused(env):
    session, idx = env
    idx.add_edge(..., 'user', 'alice', 'viewer', 'document', 'doc1')
    session.commit()
    alice = idx.node(..., 'user', 'alice', create_if_missing=False)
    doc = idx.node('viewer', 'document', 'doc1', create_if_missing=False)

    with pytest.raises(InvariantViolation, match='last reported added=False'):
        check_changes_reported(session, 's', {}, {(alice.id, doc.id): False})


def test_an_addition_claimed_for_an_unstored_pair_is_refused(env):
    """(s, s) is reachable only through a cycle back to s: there is none."""
    session, idx = env
    idx.add_edge(..., 'user', 'alice', 'member', 'group', 'g1')
    session.commit()
    g1 = idx.node('member', 'group', 'g1', create_if_missing=False)
    assert list(stored_pairs(session, 's'))          # the store is not empty

    with pytest.raises(InvariantViolation, match='last reported added=True'):
        check_changes_reported(session, 's', {}, {(g1.id, g1.id): True})


def test_paranoia_checks_the_reports_at_every_commit(monkeypatch):
    """A boolean schema: a write whose flips never reach the cascade's memory does not
    commit."""
    schema = '''
        type user
        type doc
          relations
            define banned: [user]
            define viewer: [user] but not banned
    '''
    rs = parse_openfga_schema(schema, enable_boolean=True)
    session, widx = make_wildcard_index(rs.schema_info)
    proc = DeltaProcessor(widx, rs.compiled)
    monkeypatch.setattr(Overlay, '_feed', lambda self: self.flips.clear())
    widx.add_tuple('...', 'user', 'alice', 'viewer.0', 'doc', 'd1')
    proc.run_cascade()
    with pytest.raises(InvariantViolation, match='not reported to the cascade'):
        session.commit()
    session.rollback()
    session.close()
