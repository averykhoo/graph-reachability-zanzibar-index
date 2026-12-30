"""Identifier validation and the error types shared by both backends.

Part of `zanzibar.schema`.
"""
# Provenance (moved out of the docstring, TK123 item 14): split out of the single-file module
# by TK120 (2026-10-06).
import re


# ---------------------------------------------------------------------------
# Identifier validation (strict surrogate ids for both backends)
# ---------------------------------------------------------------------------
#
# Entity types, entity names, and relations are the *surrogate* identities. They are
# stored and interned verbatim, so we constrain them to a conservative, delimiter-free
# charset -- keeping DSL/parsing delimiters (``: # @ , ( ) space`` and the ``or`` /
# ``but not`` keywords already excluded by whitespace), control characters, quotes, and
# injection payloads out of identity strings entirely. Names may additionally be the
# wildcard sentinel ``'*'``; a subject predicate may be the bare sentinel ``'...'``.
# Internal ids remain strictly numeric (allocated int32s), decoupled from these strings.

IDENTIFIER_CHARSET = r'A-Za-z0-9_./@+=-'
# NOTE the anchoring: `\Z`, never `$`. Python's `$` also matches immediately BEFORE a
# trailing newline, so `^[...]{1,256}$` accepted `'alice\n'` and (since the newline is
# not counted by the {1,256} repeat) 257-character names ending in a newline -- a
# control character reaching persisted identity strings, and an off-by-one against the
# documented 1-256 bound, in direct contradiction of this module's header contract.
# Found by the zero-trust review 2026-07-26 (ZT-P1-1); pinned by
# tests/test_reg15_identifier_anchoring.py. `re.fullmatch` below is belt-and-braces
# with `\Z` -- either alone is sufficient; both together make the intent unmissable.
_IDENTIFIER_RE = re.compile(rf'[{IDENTIFIER_CHARSET}]{{1,256}}\Z')


class ZanzibarError(Exception):
    """The root of every exception this package raises on purpose.

    ``except zanzibar.ZanzibarError`` catches every refusal, limit and freshness error the
    library defines. Each subclass ALSO has a builtin base (``ValueError``,
    ``RuntimeError``, ``KeyError`` ...), listed after this one, so code that catches the
    builtin keeps working. Every refusal of a schema (parse or compile) is a
    ``ValueError``; ``UnsupportedByGraphIndex`` gained that base in 0.1.0.

    Deliberately NOT a subclass of this: ``zanzibar.InvariantViolation``. It is
    an ``AssertionError`` that means the stored index is CORRUPT, not that a call was
    refused, and a handler written for refusals must never swallow it. Also outside:
    ``UnprovenExtensionWarning``, which is a warning, not an error.
    """


class InterruptedWrite(ZanzibarError, RuntimeError):
    """A commit, or a further call, was refused because an earlier write on the same session
    did not finish and its transaction is still open. It was cut off part way by
    ``KeyboardInterrupt``, ``SystemExit`` or another exception that is not an ``Exception``; or
    it raised part way where running it again would not finish the work: a ``DeltaProcessor``
    call, ``advance_index``, or a graph index write refused for size (one tuple can be several
    of those).

    Committing would store half of that write: a tuple without its log entry, or a graph index
    that allows someone who is blocked. Nothing of it is stored yet. RECOVERABLE: call
    ``session.rollback()`` and make the whole write again; a rollback to a savepoint taken
    before it is enough (for ``add_tuple``, before the first edge of the tuple). A ``Store``
    rolls its own unfinished writes back by itself. ``write`` names the call that did not
    finish."""
    # Provenance: TK-347, TK-357.

    def __init__(self, write: str, why: str = 'committing now would store half of it'):
        self.write = write
        super().__init__(
            f'{write} did not finish (it was interrupted, or it raised part way) and its '
            f'transaction is still open; {why}. '
            f'Call session.rollback(), then make the write again')


class GraphIndexOwnsWrites(ZanzibarError, RuntimeError):
    """A ``BitmapStore`` refused to write because a graph index follows the same store id, in
    this database. Nothing was changed.

    That index would not see the write, and the ``Store`` that serves it answers untokened reads
    without looking at how far behind it is: a revoked user would stay allowed there. Write
    through that ``Store`` instead. The ``BitmapStore`` keeps answering, and follows the
    ``Store``'s log by itself. ``store_id`` and ``index_store_id`` name the two."""
    # Provenance: TK-332, docs/tk332-finish-plan-2026-12-23.md D3.

    def __init__(self, store_id: str, index_store_id: str):
        self.store_id = store_id
        self.index_store_id = index_store_id
        super().__init__(
            f'store {store_id!r} has a graph index ({index_store_id!r}), which would not see a '
            f'BitmapStore write: its reads could go on allowing what this write revokes. Write '
            f'through Store(session, {store_id!r}); this BitmapStore follows its log. To add a '
            f'graph index to a store of bitmaps, build it first, with zanzibar.store.build_index'
            f'(session, {store_id!r}), and open the Store after that: a Store opened before the '
            f'index is built denies everybody until its catch_up() or its next write')

    def __reduce__(self):
        return type(self), (self.store_id, self.index_store_id)


class StaleCursor(ZanzibarError, ValueError):
    """``BitmapStore.lookup_page`` got a cursor from before the store was rebuilt. A rebuild
    numbers the objects afresh, so the cursor no longer says which of them were listed already.

    Start the listing again, without a cursor. ``store_id`` is the store."""
    # Provenance: TK-332, docs/tk332-finish-plan-2026-12-23.md D14.

    def __init__(self, store_id: str):
        self.store_id = store_id
        super().__init__(f'store {store_id!r} was rebuilt since this cursor was made, and lists '
                         f'its objects in another order now. Start again without a cursor')

    def __reduce__(self):
        return type(self), (self.store_id,)


class SnapshotRequired(ZanzibarError, RuntimeError):
    """The change log (outbox) was read from a position before a build of the index in one
    step, or before the log was switched on or off. It does not list what the build stored or
    threw away, nor what changed while the log was off, so a copy of the index that follows it
    cannot be brought up to date: a revoked pair would stay in it.

    Throw the copy away and take a new one, in a session of its own (at REPEATABLE READ on
    PostgreSQL): read ``outbox_watermark(session, store_id)`` FIRST, then every pair of
    ``stored_pairs(session, store_id)`` (both are in ``zanzibar.graphindex``), end that
    session, and follow the outbox from that position.
    ``store_id`` is the store, ``after_id`` the position asked for, and ``built_at`` the
    position of the newest such build or switch in the outbox. After the log was switched off
    it gets no more rows: a copy taken then is not brought up to date until it is on again."""

    def __init__(self, store_id: str, after_id: int, built_at: int):
        self.store_id = store_id
        self.after_id = after_id
        self.built_at = built_at
        super().__init__(
            f'the outbox of store {store_id!r} cannot be read on from position {after_id}: the '
            f'index was built in one step, or its change log switched on or off, at position '
            f'{built_at}, and the outbox does not list what changed there. A copy kept from the '
            f'outbox must be thrown away and taken again, in a '
            f'session of its own (REPEATABLE READ on PostgreSQL): read '
            f'outbox_watermark(session, {store_id!r}), then every pair of '
            f'zanzibar.graphindex.stored_pairs(session, {store_id!r}), end that session, then '
            f'follow the outbox from that position. (DeltaProcessor.run_cascade does not '
            f'read the outbox; to derive everything again, call backfill().)')

    def __reduce__(self):
        return type(self), (self.store_id, self.after_id, self.built_at)


class SchemaError(ZanzibarError, ValueError):
    """A schema text (DSL or OpenFGA JSON) was refused by the parser.

    Raised for syntax errors, dangling or cyclic relation references, and every schema
    shape the PARSER refuses; the message says what is wrong and, for a refused shape, what
    to write instead. A ``ValueError`` subclass, so ``except ValueError`` still catches it.
    Shapes refused later, when the schema is compiled for the graph index, raise
    ``UnsupportedByGraphIndex`` (also a ``ValueError``) instead.
    """


class AdmissionRejected(ZanzibarError, ValueError):
    """A write was CORRECTLY REFUSED at admission -- never a sign of corruption.

    The exact mirror of ``zanzibar.InvariantViolation`` ("a rejection is a
    *correct* refusal; a violation is corruption"). This class is the *rejection* half
    said out loud, as a TYPE rather than as message text: the store is intact, the
    write was inadmissible. The refusal families are

      * a cycle (a self-referential edge, a back-path, a star self-edge),
      * an identifier outside the declared charset/length,
      * a tuple no declared type restriction admits (incl. a raw write naming a
        compiler-generated leaf predicate),
      * an undeclared subject-/object-wildcard shape,
      * a remove of an edge/node/tuple that is not there.

    ``ClosureFanoutExceeded`` (below) is a SUBCLASS and a deliberate outlier: it is
    the one refusal family that admission cannot predict, so it needs its own type.

    It is NOT for internal-contract failures -- a stale node id, a malformed wildcard
    encoding, a write routed onto a processor-owned derived relation, a "shortcut only supports count == -1". Those stay
    plain ``ValueError`` deliberately: they mean a CALLER (or this library) is broken,
    and a consumer that classifies exceptions must be able to tell them apart. When in
    doubt a site stays unclassified, because the fail-closed direction is for the
    classifier to propagate it.

    It subclasses ``ValueError``, so code that catches ``ValueError`` around a write keeps
    working unchanged. Catching ``AdmissionRejected`` instead is opt-in, and it buys one
    thing: telling a correct refusal apart from a plain ``ValueError``, which is a bug.
    Both backends raise this same type.
    """
    # Moved out of the docstring (TK169, 2026-10-28): every in-tree caller catches
    # ValueError around a write -- zanzibar.store._store._write's narrow rejection path,
    # the test harnesses' backends (tests/parity.py, tests/test_matrix.py),
    # zanzibar.graphindex.processor's cycle guard, and zanzibar.store.apply._apply_row,
    # which replays an already-admitted log row and so promotes ANY ValueError (this class
    # included) to InvariantViolation -- except IndexResourceLimit, which admission could
    # not predict. The class lives in the shared schema layer so both backends can raise
    # it without importing each other; zanzibar.graphindex.core re-exports it.
    # Provenance (moved out of the docstring, TK123 item 14): the routing breach is invariant
    # I5.


class IndexResourceLimit(AdmissionRejected):
    """The graph index declined to MATERIALISE an admitted write: a resource limit
    over the closure, not a property of the tuple and the schema.

    The base of the index-side resource limits. A store replaying its tuple log treats
    these as limits, never as corruption, so they are never reported as
    ``InvariantViolation``. Two members: ``ClosureFanoutExceeded`` and
    ``PathCountExceeded``.
    """
    # TK169 (2026-10-28): zanzibar.store.apply._apply_row catches THIS class, so a new
    # member is exempt from its ValueError->InvariantViolation promotion by construction.
    # Provenance (moved out of the docstring, TK123 item 14): ClosureFanoutExceeded is
    # ZT-P1-6a.
    # Provenance (moved out of the docstring, TK123 item 14): ``TK111``.


class PathCountExceeded(IndexResourceLimit):
    """A write would push a closure row's path count past ``2**31 - 1``.

    The graph index counts derivations (paths) between two nodes, not mere reachability,
    so a K-layer diamond chain makes that count ``2**K``. The bound is the int4 ceiling on
    BOTH dialects, so the same write is refused the same way on SQLite as on PostgreSQL.
    """
    # TK169 (2026-10-28), moved out of the docstring: the bound is
    # graphindex/core.py::MAX_PATH_COUNT (not exported), over the path count of a pair.
    # Before this refusal the write failed at FLUSH with a raw DataError (PostgreSQL, K=31)
    # or OverflowError (SQLite, K=63), which Store._write treated as an unknown bug.
    # Saturating the count instead was rejected: it breaks the exact decrement a later
    # removal relies on.
    # Provenance (moved out of the docstring, TK123 item 14): the refusal landed with TK111.
    # Provenance (moved out of the docstring, TK123 item 14): ``TK111``.


class ClosureFanoutExceeded(IndexResourceLimit):
    """The per-write closure fan-out cap refused a write.

    The cap bounds how many permission-closure rows ONE write may add, and so how long
    that write holds the store's write locks; it is a blast-radius bound, not an
    authorization policy. It is set by the ``ZANZIBAR_MAX_CLOSURE_FANOUT`` environment
    variable (default 100,000; ``0`` disables it); a directly built ``ReachabilityIndex``
    also takes ``max_closure_fanout=``. The refusal is atomic: the write is absent from the tuple
    log, the set engine and the graph index alike, so both backends still agree.

    It can bite at the default: granting, banning or adding a member to a group whose
    closure would grow by more than 100,000 rows -- for example a grant to a group of more
    than 100,000 members -- is refused. Under ``but not`` a ban is such a write too, and it
    is capped like any other.

    WHY IT NEEDS ITS OWN TYPE. Every other ``AdmissionRejected`` family is a property of
    the tuple and the schema, decided before the row reaches the log. The fan-out cap is
    an INDEX-side resource limit over the materialised closure: the same tuple is
    admissible or not depending on how large the closure has grown. So it is enforced on
    synchronous writes only. A row already in the log that the index replays
    (``Store.catch_up``, ``build_index``) is applied with a logged warning instead,
    because refusing a committed row would stall the index.

    A subclass of ``IndexResourceLimit``, so a replayed over-cap row is never reported as
    corruption (``InvariantViolation``).
    """
    # Provenance: corrected 2026-10-17 (TK153; the TK150 scout,
    # docs/closure-fanout-cost-2026-10-14.md Correction 2026-10-16 (c)). The old text said
    # the cap "does not bite at the 100,000 default, which is why no test caught it" (false
    # since TK112: docs/spec-deviations.md "Corrected 2026-10-03b") and that the store
    # "cannot advance past" an over-cap row (false since replay runs inside
    # ReachabilityIndex.fanout_cap_suspended). Found 2026-07-29 while measuring the
    # hub-topology DoS: a tuned-down cap surfaced through the store as
    # InvariantViolation('... corruption or a validity-parity bug ...').
    # Provenance (moved out of the docstring, TK123 item 14): ZT-P1-6a.


class UndeclaredTypeOrRelation(ZanzibarError, ValueError):
    """A read named a type, relation or subject relation the schema does not declare.

    Raised by ``Store.check`` / ``lookup`` / ``lookup_reverse`` / ``expand`` and by the
    set engine's ``check`` / ``lookup`` / ``lookup_reverse`` / ``expand`` /
    ``filter_result``, before anything is read: ``check("user:alice", "vewer",
    "doc:1")`` says ``type 'doc' declares no relation 'vewer'; did you mean 'viewer'?``,
    the same words a write with that mistake is refused with. Before 0.1.3 such a read
    answered ``False`` (or an empty result), so a typo read as "denied".

    Checked: the subject's type, and its relation when it is a userset
    (``group:eng#member``); the object's type and the relation on it (a type with no
    relations, such as ``type user``, cannot be a read's object); a lookup's
    ``object_type`` / ``relation`` and ``subject_type`` / ``subject_predicate`` filters.
    Not checked: NAMES. An unknown object or subject name (``doc:999``) is not an
    error and matches nothing, and the wildcard names ``user:*`` and ``folder:*`` are
    names too. A subject predicate of ``None`` or ``"..."`` is the bare subject.

    A lookup result key is ``(type, name, predicate)``, but ``check`` takes the subject as
    ``(subject_predicate, subject_type, subject_name)``, so ``check(*key, ...)`` puts the
    type where the predicate goes. When the refused subject looks like that, the message
    says so and ends with the corrected call.

    Attributes: ``method`` (``'check'``, ``'lookup'``, ``'lookup_reverse'``,
    ``'expand'`` or ``'filter_result'``), ``role`` (``'subject'``, ``'object'`` or
    ``'filter'``), ``type_name`` (the type the refusal is about, or ``None`` for a
    relation filter given without a type) and ``relation`` (the relation, or ``None``
    when the refused name is a type).
    """
    # Provenance: TK185 step 4 (C5 + C7), decision DEC-16, owner decision 2026-11-01. The
    # validator is ``schema/readcheck.py``; the graph index (``WildcardIndex``) stays
    # lenient, and ``Store`` refuses before it is reached.

    def __init__(self, message: str, *, method: str, role: str, type_name: str | None,
                 relation: str | None = None):
        super().__init__(message)
        self.method = method
        self.role = role
        self.type_name = type_name
        self.relation = relation


def is_valid_identifier(value) -> bool:
    """Strict charset membership ONLY. ``'*'`` (the wildcard name) is outside the
    charset, so this returns False for it; ``'...'`` (the bare subject predicate) is
    three ``'.'`` and inside it, so this returns True. Both are reserved by POSITION,
    not by this predicate: ``'*'`` only as a name, ``'...'`` only as a subject
    predicate. Writes through ``Store`` validate both."""
    return isinstance(value, str) and _IDENTIFIER_RE.fullmatch(value) is not None


def _require(value, label: str, *, allow_star: bool = False, allow_ellipsis: bool = False) -> None:
    # The sentinels are admitted only as the exact ``str`` (or ``Ellipsis``), never by
    # ``==`` alone: a non-str whose ``__eq__`` matched ``'*'`` / ``'...'`` used to pass
    # here and reach the database driver as an unbindable parameter (TK125, 2026-10-08,
    # pinned by tests/test_tk125_write_field_types.py). ``None`` is NOT the bare
    # predicate on a WRITE -- ``norm_pred``'s ``None -> '...'`` is read-side leniency.
    is_str = isinstance(value, str)
    if allow_ellipsis and (value is Ellipsis or (is_str and value == '...')):
        return
    if allow_star and is_str and value == '*':
        return
    if not is_valid_identifier(value):
        extra = ''.join([" or '*'" if allow_star else '', " or '...'" if allow_ellipsis else ''])
        # TK123 item 17: a 'type:name' string in a type or name field is the commonest
        # first-hour mistake (the OpenFGA form passed to a six-part call); say so.
        if is_str and ':' in value and label.endswith(('_type', '_name')):
            extra += (f"; {value!r} looks like 'type:name' -- pass the type and the name "
                      f"as separate arguments, or use the three-argument form "
                      f"add_tuple('user:alice', 'viewer', 'doc:d1')")
        # AdmissionRejected: an out-of-charset identifier is a correct refusal of the
        # WRITE, not evidence of a broken store.
        raise AdmissionRejected(
            f"invalid {label} {value!r}: must match [{IDENTIFIER_CHARSET}] (1-256 chars){extra}")


def reject_ellipsis_predicate(subject_predicate, method: str, *, write: bool) -> None:
    """Refuse the Python ``Ellipsis`` as a subject predicate at the public entries of
    ``Store``, ``TupleSource`` and ``SetEngine``: the bare predicate is the STRING
    ``'...'``. A write raises ``AdmissionRejected`` (as a ``None`` predicate does); a
    read raises ``TypeError``. The graph index's internal API still takes
    ``Ellipsis``."""
    # TK123 item 9: ``...`` and ``'...'`` used to be interchangeable on some entries and
    # not others; the public surface now takes one spelling.
    if subject_predicate is Ellipsis:
        msg = (f"{method}: subject_predicate is the Python Ellipsis (...); write the "
               f"string '...' for a bare subject")
        if write:
            raise AdmissionRejected(msg)
        raise TypeError(msg)


def validate_write_identifiers(subject_predicate, subject_type, subject_name,
                               relation, object_type, object_name) -> None:
    """Reject any out-of-charset identifier on a tuple write (shared by both backends).

    Types and relations must be plain identifiers; names may be the wildcard ``'*'``; the
    subject predicate may be the bare ``'...'`` (or ``Ellipsis``). Every field must be a
    ``str`` (``Ellipsis`` aside): ``None``, ``int``, ``bytes`` are refused in EVERY
    field, the subject predicate included -- call this on the RAW argument,
    before ``norm_pred``, which would turn a ``None`` predicate into ``'...'``."""
    # Provenance (moved out of the docstring, TK123 item 14): TK125.
    _require(subject_type, 'subject_type')
    _require(relation, 'relation')
    _require(object_type, 'object_type')
    _require(subject_name, 'subject_name', allow_star=True)
    _require(object_name, 'object_name', allow_star=True)
    _require(subject_predicate, 'subject_predicate', allow_ellipsis=True)


def validate_store_id(store_id, label: str = 'store_id') -> None:
    """A store id must be a ``str`` with at least one non-whitespace character.

    Called first by every constructor that takes a store id and can persist under it
    (``Store``, ``TupleSource``, ``SetEngine``, ``ReachabilityIndex``) and by
    ``save_schema``, so the refusal precedes any statement. ``None`` used to reach the
    NOT NULL ``store_id`` column as a raw ``IntegrityError``; ``5``, ``b'x'``, ``''`` and
    ``' '`` were accepted as ids no caller meant. The identifier CHARSET is deliberately
    NOT applied: a store id is the caller's key (``tenant:acme``, a UUID), not a tuple
    field. ``AdmissionRejected`` because it is a correct refusal of the caller's input,
    never a sign of a broken store."""
    # Provenance (moved out of the docstring, TK123 item 14): TK127 follow-up, 2026-10-08,
    # pinned by ``tests/test_tk127_store_id.py``.
    if not isinstance(store_id, str) or not store_id.strip():
        raise AdmissionRejected(
            f'invalid {label} {store_id!r}: must be a str with a non-whitespace character')


def validate_node_identifiers(predicate, entity_type, entity_name) -> None:
    """Validate a single node identity (predicate/type/name) for node-level writes."""
    _require(entity_type, 'entity_type')
    _require(entity_name, 'entity_name', allow_star=True)
    _require(predicate, 'predicate', allow_ellipsis=True)


# ===========================================================================
# Expression AST (spec §2.1) + recursive-descent parser (spec §2.2)
# ===========================================================================
#
# Parsing is split from compilation (spec §2.3): the DSL is parsed into a
# ``SchemaAST`` -- a plain, backend-agnostic tree -- which BOTH the graph index
# (via ``compile_ruleset``) and the set engine / oracle consume. The graph index
# only supports pure-union definitions; ``compile_ruleset`` refuses ``and`` /
# ``but not`` loudly (``UnsupportedByGraphIndex``) so a boolean schema can never be
# silently mis-ingested.


#: Appended to every "no known use yet" scope refusal (``DEC-29``). Both backends refuse these
#: shapes, so the message says so and says why: nobody has asked for the shape yet, not that it
#: cannot be done.
NO_KNOWN_USE = (
    " Both the graph index and the set engine refuse this shape: it is not supported because "
    "it has no known use yet (it is not impossible, so ask for it if you need it).")


class UnsupportedByGraphIndex(ZanzibarError, ValueError):
    """A schema construct that is not supported: the wildcard-object scope families
    (an object-wildcard shape, a star tupleset or a wildcard userset meeting a derived
    relation) and, only with ``enable_boolean=False``, a boolean operator.

    Raised by ``compile_ruleset`` naming the offending relation. Since ``DEC-29`` both
    backends accept the same schemas, so ``SetEngine`` and ``Store`` raise it too for the
    scope families: they are refused because they have no known use yet, not because they
    are impossible. ``enable_boolean=False`` is a caller-chosen restriction that neither
    ``SetEngine`` nor ``Store`` can reach. The name is historical.

    A ``ValueError`` subclass since 0.1.0, like every other schema refusal, so
    ``except ValueError`` around ``parse_openfga_schema`` / ``Store(...)`` /
    ``compile_ruleset`` catches it. It is NOT a ``SchemaError``: the schema text parsed.
    """


class DoublyBridgedShapeError(UnsupportedByGraphIndex):
    """A shape that is BOTH a wildcard-userset shape (``T:*#p`` restriction ->
    ``bridged_in_shapes``) and an object-wildcard shape (``bridged_out_shapes``)
    -- the "doubly-bridged" precondition of a latent cycle. A wildcard write on such a shape
    materializes a ``w_any(T,p) -> w_all(T,p)`` path; every present-or-future
    concrete node of that shape carries both bridges (concrete->w_any in-bridge,
    w_all->concrete out-bridge), so the path is a latent cycle -- the graph
    accepts the wildcard write then permanently REJECTS every later innocent
    concrete write of that shape (accept/reject + completeness divergences vs the
    set engine, plus an innocent-write lockout).

    A subclass of ``UnsupportedByGraphIndex``, refused on BOTH backends identically: the
    state must be unconstructible everywhere."""
    # TK169 (2026-10-28), moved out of the docstring: these are the F1/F2 divergences;
    # the set engine re-raises this type, as it now does every scope rejection (DEC-29;
    # setengine/engine.py::SetEngine.__init__).
    # Provenance (moved out of the docstring, TK123 item 14): the decision-15 family.
    # Provenance (moved out of the docstring, TK123 item 14): see docs/spec-deviations.md
    # 2026-07-17.


class CyclicDerivedDependency(ZanzibarError, ValueError):
    """Derived relations form a dependency cycle through ``but not`` (recursion through
    an exclusion has no single meaning; positive recursion is supported, ``TK-312``). A ``ValueError`` subclass, but its own type so a
    caller can handle exactly this refusal without catching every ``ValueError``."""
    # TK-320 (2026-12-09): no in-tree consumer degrades on it any more; the set engine
    # (`SetEngine.__init__`) and `ParityEngine` re-raise it, as `Store` does.
    # Provenance (moved out of the docstring, TK123 item 14): boolean spec sec 1.9.


class UnprovenSchemaRefused(ZanzibarError, ValueError):
    """A schema outside the scope of the formal equivalence proofs was refused.

    Raised when the environment variable ``ZANZIBAR_STRICT_SCOPE`` is ``1`` and a schema
    uses a wildcard extension beyond OpenFGA or fails a condition of the proved scope; the
    message lists every failing condition. Without the variable (or with ``0``) the same
    schema is served and ``UnprovenExtensionWarning`` is issued instead. The variable is
    read at each construction and applies to the whole process. A ``ValueError`` subclass,
    like every refusal of a schema."""


class SchemaMismatch(ZanzibarError, ValueError):
    """An explicit schema disagrees with the store's persisted (immutable) schema.

    Raised by ``zanzibar.store`` (``ensure_schema``, so ``Store(...,
    schema=...)``) and by ``zanzibar.setengine.SetEngine`` opened on a
    store id that has a ``SchemaRecord``: a set engine answering under a schema other than
    the store's would serve different answers from the same tuples (a dropped ``but not``
    reads as a stale ALLOW). It lives HERE, in the shared layer, so the set engine can raise
    it without importing the composition layer; ``zanzibar.store`` re-exports the
    same class, so ``except zanzibar.store.SchemaMismatch`` still catches it."""
    # Provenance (moved out of the docstring, TK123 item 14): the SetEngine half is TK123 A53.


class ShapeNoLongerAccepted(SchemaError):
    """A schema shape that zanzibar-index 0.0.4 and earlier ACCEPTED and 0.0.5
    refuses: a ``schema`` line naming a version but ``1.1``, extra words on
    a header line, ``but not`` sharing a level with another operator, or a
    restriction to an undeclared type. Raised by the parser (``parse_schema_ast``,
    ``parse_openfga_schema``, ``Store(..., schema=...)``). Since 0.1.0 it is also raised,
    by ``compile_ruleset``, for an ``object_wildcard_shapes`` entry that names no declared
    relation (0.0.5 and earlier accepted it as a no-op).

    It exists for ONE reader: a store re-parses its PERSISTED schema text on every open,
    so a store saved under 0.0.4 with one of these shapes stops opening. Telling that
    version break apart from corruption needs a type, not message matching; the store
    turns it into ``zanzibar.PersistedSchemaRefused``. ``instead`` is the rewrite that
    keeps the meaning the 0.0.4 store was serving.

    A ``SchemaError`` (so a ``ValueError``) subclass, so every caller that catches the
    parser's refusals is unchanged. A consumer usually catches ``SchemaError`` (a fresh
    schema) or ``PersistedSchemaRefused`` (a stored one); the class is exported from the
    top level with every other exception.

    ``instead`` (a ``str``) is the meaning-preserving rewrite, in words a user can act on,
    for example ``"change the line to 'schema 1.1'"``. The message ends with the rewrite
    too: an ``object_wildcard_shapes`` refusal ends with ``". To rewrite: "`` and
    ``instead``, a schema-text refusal with the same advice in its own words.
    ``accepted_through`` is the last version that accepted the shape (``'0.0.4'`` for the
    header-line, ``but not`` and restriction shapes, ``'0.0.5'`` for an
    ``object_wildcard_shapes`` entry) and ``refused_since`` the first that refuses it;
    ``PersistedSchemaRefused`` quotes both."""
    # Provenance (moved out of the docstring, TK123 item 14): TK137 (2026-10-14); S7 / S8 are
    # its row items.
    # Provenance (moved out of the docstring, TK123 item 14): review challenge C10 in
    # `docs/tk137-dsl-openfga-refusals-2026-10-14.md`.
    # Provenance (moved out of the docstring, TK123 item 14): H1; H2.

    # TK147 (2026-10-17) added accepted_through / refused_since: an object_wildcard_shapes
    # entry naming an undeclared type or relation was accepted through 0.0.5, so a store
    # saved by 0.0.5 can hold one, and "saved by 0.0.4 or earlier" would be false for it.

    # TK185 (C3, 0.1.2 install trial): the object_wildcard_shapes refusals had the rewrite
    # only in ``instead``. Their raise sites pass ``rewrite_in_message=True``, which appends
    # it. The parser's sites do not: each message already ends with its rewrite in words of
    # its own (and userdocs/how-to/errors.md prints one verbatim). ``_reason`` is the message
    # without the appended rewrite, so ``PersistedSchemaRefused`` does not quote it twice.

    def __init__(self, message: str, instead: str, *, accepted_through: str = '0.0.4',
                 refused_since: str = '0.0.5', rewrite_in_message: bool = False):
        super().__init__(f'{message}. To rewrite: {instead}' if rewrite_in_message else message)
        self._reason = message
        self.instead = instead
        self.accepted_through = accepted_through
        self.refused_since = refused_since


class PersistedSchemaRefused(ZanzibarError, ValueError):
    """A store's PERSISTED schema text uses a shape this version refuses, so the store
    cannot be opened.

    Every open re-parses the stored text (the compiled schema is cache), so a store saved
    by zanzibar-index 0.0.4 or earlier with a shape 0.0.5 refuses (or by 0.0.5 or
    earlier with an ``object_wildcard_shapes`` entry naming no declared relation, which
    0.1.0 refuses) stops opening. The
    message says so, quotes the parser's refusal, and gives the rewrite that keeps the
    meaning the store was serving, so the break reads as a version break, not corruption.
    There is no lenient mode on purpose: schemas are write-once, and a store opened under
    a schema the parser refuses would run text no fresh store may hold. ``store_id``,
    ``refusal`` (the parser's ``ShapeNoLongerAccepted``, also ``__cause__``) and
    ``instead`` are attributes. A ``ValueError`` subclass, as the parser's refusal was.

    It is the ONE type for this condition, whatever opens the store: ``Store(session,
    id)`` with or without ``schema=``, ``SetEngine(session, id, ...)`` with the old text,
    a rewritten text or none, ``open_set_engine``, ``save_schema``, ``ensure_schema``
    and ``build_index``. A schema text YOU pass that uses such a shape, for a store with
    no persisted schema, is ``ShapeNoLongerAccepted`` instead: nothing is stored yet, so
    there is nothing to migrate."""
    # Provenance: TK153 F17 (2026-10-17) made SetEngine raise this too; it used to raise
    # SchemaMismatch (rewritten text) or ShapeNoLongerAccepted (the old text) for the same
    # stored store. Moved here from store/schema_io.py so the set engine can raise it.
    # Provenance (moved out of the docstring, TK123 item 14): TK137.
    # Provenance (moved out of the docstring, TK123 item 14): `TK137` review challenge C10,
    # 2026-10-14.

    def __init__(self, store_id: str, refusal: ShapeNoLongerAccepted):
        self.store_id = store_id
        self.refusal = refusal
        self.instead = refusal.instead
        super().__init__(
            f"store {store_id!r}: its persisted schema was saved by zanzibar-index "
            f"{refusal.accepted_through} or earlier using a shape this version refuses: "
            f"{getattr(refusal, '_reason', refusal)}. To rewrite: {refusal.instead}. "
            f"Schemas are write-once, so the "
            f"rewritten schema needs a NEW store id, with this store's tuples written again "
            f"(see the {refusal.refused_since} changelog).")
