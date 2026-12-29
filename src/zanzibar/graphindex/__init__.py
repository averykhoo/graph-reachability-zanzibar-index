"""The graph index: the materialized transitive closure (``ReachabilityIndex``) plus
wildcard bridges and the boolean derived-relation read path (``WildcardIndex``), whose
derived (``and`` / ``but not``) relations ``DeltaProcessor`` maintains.

``check`` is a few indexed lookups whatever the data size; writes pay to keep the closure
current. The state lives in ``zanzibar_*`` tables; the pairs are kept as compressed sets.
Most programs reach it through ``zanzibar.store.Store``, whose ``lookup`` /
``lookup_reverse`` return this package's ``LookupResult``. ``stored_pairs`` reads every pair
the index holds.
"""
from .models import PermissionDelta, IndexStore, Node, Edge  # noqa: F401  (PermissionDelta: internal)
from .core import ReachabilityIndex, AdmissionRejected, WriteLockUnsafe
from .cascade_mark import CascadeNotRun
from .invariants import InvariantViolation
from .wildcard import WildcardIndex, LookupResult
from .outbox import outbox_watermark, prune_outbox
from .pairstore import StoredPair, stored_pairs
from .processor import DeltaProcessor

# Exceptions and warnings are NOT listed here (`TK164`): their one public home is the
# top-level package (``from zanzibar import StaleRead``). The import lines stay, so an
# old ``from zanzibar.graphindex import <Exception>`` still resolves, but it is not API.
__all__ = [
    "IndexStore",
    "Node",
    "Edge",
    "ReachabilityIndex",
    "WildcardIndex",
    "LookupResult",
    # Maintains the derived (and / but not) relations; pass one as ``proc`` when you
    # drive the apply step yourself (``Store`` builds its own).
    "DeltaProcessor",
    # Every pair the index holds, for code that keeps a copy of it.
    "stored_pairs",
    "StoredPair",
    # Manual outbox retention (never auto-called).
    "outbox_watermark",
    "prune_outbox",
]
