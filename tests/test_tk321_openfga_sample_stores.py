"""TK-321: OpenFGA's own sample-store assertions against the oracle, SetEngine and Store.

An EXTERNAL expected-value source: ``tests/openfga_sample_stores/`` is a pinned, vendored copy
of the ``store.fga.yaml`` files of https://github.com/openfga/sample-stores (commit
``6802b4d859d2773eea72c2315b3a9f027a2893a0``, Apache-2.0, ``LICENSE`` + ``NOTICE.txt`` beside
it), whose ``check`` / ``list_objects`` / ``list_users`` expectations neither backend's authors
wrote. Each yaml test runs on a FRESH instance of three legs: ``tests/oracle.py::Oracle``, a
standalone ``SetEngine`` and the graph-served ``Store``; every leg must give OpenFGA's answer.
The gate has no network, so nothing is fetched at test time; a drift guard pins the vendored
bytes (``VENDORED_SHA256``). PyYAML is a hard import: it comes with ``myst-parser``, a declared
test dependency (``requirements.txt``), so there is no ``importorskip`` here.

How the three assertion kinds are compared
------------------------------------------
* ``check``: the leg's ``check`` against the expected boolean.
* ``list_objects``: a brute-force lookup over every object of the asked type named by a tuple
  or by the expectation (the oracle has no lookup; the repo's own lookup gate,
  ``tests/test_lookup_oracle.py``, does the same).
* ``list_users``: the same over every subject of the filter type, in OpenFGA's FORM: a wildcard
  grant is reported as ``type:*`` ALONE (the concretes it covers are not enumerated), so a
  leg's answer is ``{type:*}`` when the ``type:*`` subject passes ``check``, else the concrete
  subjects that do.

What is skipped, and why (counted, printed, pinned)
---------------------------------------------------
* ``conditions``: models with ``with <condition>`` restrictions. DEC-30 (owner, 2026-12-05):
  both backends refuse conditions, so these stores are a permanent, counted skip.
* ``modules``: the ``modular/`` store (``schema 1.2``, ``fga.mod``), refused by every parser.
* ``other``: any other refusal. Pinned at zero: a NEW reason is red.
The skip classification is read off the LIVE admission result of each leg (``admission()``),
not a hardcoded guess: ``ORACLE_SETENGINE_ADMITS`` and ``GRAPH_ADMITS`` pin the admitted sets,
separately, so a change to which schemas the graph accepts (TK-320) edits ONE constant and the
test says exactly which store moved.

Sabotage (permanent; the literal observed outputs are in the docstrings of the two
``test_sabotage_*`` tests): inverted expectations make EVERY assertion of a store red, and a
leg that answers ``True`` to everything is red on every expected-false check.
"""
from __future__ import annotations

import hashlib
import warnings
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Callable

import pytest
import yaml
from sqlmodel import Session, SQLModel, create_engine

from tests import oracle as orc
from zanzibar.schema import parse_openfga_schema
from zanzibar.setengine import SetEngine
from zanzibar.store import Store

ROOT = Path(__file__).parent / "openfga_sample_stores"
PINNED_COMMIT = "6802b4d859d2773eea72c2315b3a9f027a2893a0"
LEGS = ("oracle", "setengine", "store")

# Content pin of the vendored tree (sha256 over sorted (relative path, LF-normalised bytes)).
# Re-vendor deliberately: a changed byte in a yaml changes what OpenFGA "said".
VENDORED_SHA256 = "c1c92b1fb02c67e31618744ef62083f641aa39653ab864caece8657496fcb068"

# Live admission, pinned per leg (see module docstring). Names are ``<dir>/<yaml stem>``.
ORACLE_SETENGINE_ADMITS: frozenset[str] = frozenset({
    "abac-with-rebac/store",
    "accounting/store",
    "ads/store",
    "applicant-tracking-system/store",
    "calendar/store",
    "call-center/store",
    "chat/store",
    "crm/store",
    "custom-roles/store",
    "developer-portal/store",
    "ecommerce/store",
    "entitlements/store",
    "expenses/store",
    "file-storage/store",
    "gdrive/store",
    "github/store",
    "healthcare/store",
    "hospitality/store",
    "human-resources/store",
    "iot/store",
    "issue-tracking/store",
    "kms/store",
    "knowledge-base/store",
    "lms/store",
    "manufacturing/store",
    "modeling-guide/step-1-basic",
    "modeling-guide/step-2-multi-tenancy",
    "modeling-guide/step-3-groups",
    "modeling-guide/step-4-public-access",
    "modeling-guide/step-5-relation-based-abac",
    "modeling-guide/step-6-super-admin",
    "multitenant-rbac/store",
    "payment/store",
    "real-estate/store",
    "role-assignments/store",
    "slack/store",
})
# The graph-served Store; separate so a TK-320 change to graph admission edits only this line.
GRAPH_ADMITS: frozenset[str] = ORACLE_SETENGINE_ADMITS

# Skips by reason: {reason: (yaml files, check, list_objects, list_users)}.
PINNED_SKIPS: dict[str, tuple[int, int, int, int]] = {
    "conditions": (14, 175, 9, 4),
    "modules": (4, 11, 0, 0),
}
# Executed assertions per leg: (check, list_objects, list_users).
PINNED_RUN: dict[str, tuple[int, int, int]] = {
    "oracle": (1417, 220, 108),
    "setengine": (1417, 220, 108),
    "store": (1417, 220, 108),
}


# --------------------------------------------------------------------------- loading

def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def vendored_digest() -> str:
    h = hashlib.sha256()
    for p in sorted(q for q in ROOT.rglob("*") if q.is_file()):
        h.update(p.relative_to(ROOT).as_posix().encode() + b"\0")
        h.update(_text(p).encode("utf-8") + b"\0")
    return h.hexdigest()


class StoreCase:
    def __init__(self, name: str, path: Path):
        self.name = name
        doc = yaml.safe_load(_text(path))
        self.is_tuple_file = not isinstance(doc, dict)      # `core-tuples.yaml` is a bare list
        if self.is_tuple_file:
            doc = {}
        self.doc = doc
        self.model_file = doc.get("model_file")
        self.modular = bool(self.model_file) and str(self.model_file).endswith(".mod")
        if "model" in doc:
            self.model = doc["model"]
        elif self.model_file and not self.modular:
            self.model = _text(path.parent / self.model_file)
        else:
            self.model = None
        self.tuples = list(doc.get("tuples") or [])
        self.tests = list(doc.get("tests") or [])

    def counts(self) -> tuple[int, int, int]:
        """(check, list_objects, list_users) assertions in the yaml, whatever the model."""
        c = lo = lu = 0
        for t in self.tests:
            for ck in t.get("check") or []:
                c += len(ck.get("assertions") or {})
            for x in t.get("list_objects") or []:
                lo += len(x.get("assertions") or {})
            for x in t.get("list_users") or []:
                lu += len(x.get("assertions") or {}) * len(x["user_filter"])
        return c, lo, lu


@lru_cache(maxsize=None)
def load_cases() -> tuple[StoreCase, ...]:
    out = []
    for p in sorted((ROOT / "stores").glob("*/*.yaml")):
        stem = p.name[:-len(".fga.yaml")] if p.name.endswith(".fga.yaml") else p.stem
        case = StoreCase(f"{p.parent.name}/{stem}", p)
        if not case.is_tuple_file:      # a tuple_file is not a store
            out.append(case)
    return tuple(out)


# --------------------------------------------------------------------------- legs

def _sess() -> Session:
    e = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(e)
    return Session(e)


def split_subject(s: str) -> tuple[str, str, str]:
    """``type:name[#pred]`` -> (predicate, type, name); a bare subject has predicate ``...``."""
    head, _, pred = s.partition("#")
    ty, nm = head.split(":", 1)
    return pred or "...", ty, nm


class Leg:
    """One backend behind a common ``write`` / ``check`` face (6-argument check)."""
    name = "?"

    def write(self, user: str, relation: str, obj: str) -> None: ...

    def check(self, pred: str, ty: str, nm: str, rel: str, ot: str, on: str) -> bool: ...


class OracleLeg(Leg):
    name = "oracle"

    def __init__(self, text: str):
        self.text, self.tuples = text, []
        orc.Oracle(text, [])        # refuses what the oracle's own parser refuses
        self._o = None

    def write(self, user, relation, obj):
        p, ty, nm = split_subject(user)
        ot, on = obj.split(":", 1)
        self.tuples.append(orc.t(p, ty, nm, relation, ot, on))
        self._o = None

    def check(self, pred, ty, nm, rel, ot, on):
        if self._o is None:
            self._o = orc.Oracle(self.text, list(self.tuples))
        return self._o.check(pred, ty, nm, rel, ot, on)


class SetLeg(Leg):
    name = "setengine"

    def __init__(self, text: str):
        self.e = SetEngine(_sess(), "x", text)

    def write(self, user, relation, obj):
        p, ty, nm = split_subject(user)
        ot, on = obj.split(":", 1)
        self.e.add_tuple(p, ty, nm, relation, ot, on)

    def check(self, pred, ty, nm, rel, ot, on):
        return self.e.check(pred, ty, nm, rel, ot, on)


class StoreLeg(Leg):
    name = "store"

    def __init__(self, text: str):
        self.s = Store(_sess(), "s", schema=text)

    def write(self, user, relation, obj):
        self.s.add_tuple(user, relation, obj)

    def check(self, pred, ty, nm, rel, ot, on):
        return self.s.check(pred, ty, nm, rel, ot, on)


class AlwaysTrueLeg(Leg):
    """Sabotage instrument: a leg that says yes to everything."""
    name = "always-true"

    def __init__(self, text: str):
        pass

    def write(self, user, relation, obj):
        pass

    def check(self, pred, ty, nm, rel, ot, on):
        return True


LEG_CLASSES: dict[str, Callable[[str], Leg]] = {
    "oracle": OracleLeg, "setengine": SetLeg, "store": StoreLeg}


def has_condition(model: str | None) -> bool:
    """True when the model text uses an OpenFGA condition (a ``with <cond>`` restriction or a
    ``condition`` block). Read off the text, only to NAME the reason a leg refused."""
    if model is None:
        return False
    for line in model.splitlines():
        s = line.strip()
        if s.startswith("condition ") or (" with " in s and "[" in s):
            return True
    return False


@lru_cache(maxsize=None)
def admission(name: str) -> dict[str, str | None]:
    """Live admission per leg: None when the leg accepts the model, else the refusal message."""
    case = next(c for c in load_cases() if c.name == name)
    res: dict[str, str | None] = {}
    for leg, cls in LEG_CLASSES.items():
        if case.model is None:
            res[leg] = "no model text (modules)"
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                cls(case.model)
            res[leg] = None
        except Exception as ex:           # recorded and classified, never swallowed
            res[leg] = f"{type(ex).__name__}: {ex}"[:200]
    return res


def reason(case: StoreCase) -> str | None:
    """Why a store is NOT run on every leg it would otherwise be run on: None when all admit."""
    if case.modular:
        return "modules"
    adm = admission(case.name)
    if all(v is None for v in adm.values()):
        return None
    if has_condition(case.model):
        return "conditions"
    return "other"


# --------------------------------------------------------------------------- the runner

def run_case(case: StoreCase, leg_names=LEGS, *, invert=False, leg_classes=None):
    """Run every assertion of one store on each named leg, on a fresh leg per yaml test that adds tuples of its own (a test that adds none shares the
    store-level leg: the checks never write, and a fresh Store per test cost minutes).

    Returns (counter of assertions run per leg and kind, list of mismatches). ``invert``
    corrupts every expectation (sabotage): booleans flipped, object/user lists lose a member (``invert="drop"``) or gain an
    impossible one (``invert="add"``), so a comparator loosened in either direction is caught
    (each mode catches one loosening, which no single corruption can)."""
    classes = leg_classes or LEG_CLASSES
    ran: Counter = Counter()
    bad: list[tuple] = []
    shared: dict[str, Leg] = {}     # one leg per backend for tests that add no tuples of their own
    for tst in case.tests:
        tuples = case.tuples + list(tst.get("tuples") or [])
        for ln in leg_names:
            leg = shared.get(ln) if not tst.get("tuples") else None
            if leg is None:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    leg = classes[ln](case.model)
                for t in tuples:
                    leg.write(t["user"], t["relation"], t["object"])
                if not tst.get("tuples"):
                    shared[ln] = leg
            for ck in tst.get("check") or []:
                p, ty, nm = split_subject(ck["user"])
                ot, on = ck["object"].split(":", 1)
                for rel, exp in (ck.get("assertions") or {}).items():
                    ran[(ln, "check")] += 1
                    want = (not exp) if invert else exp
                    got = leg.check(p, ty, nm, rel, ot, on)
                    if got is not want:
                        bad.append((ln, "check", tst.get("name"), ck["user"], rel, ck["object"], exp, got))
            for lo in tst.get("list_objects") or []:
                p, ty, nm = split_subject(lo["user"])
                otype = lo["type"]
                for rel, exp in (lo.get("assertions") or {}).items():
                    ran[(ln, "list_objects")] += 1
                    want = sorted(exp)
                    if invert:  # "drop": want < got (kills a comparator loosened to want <= got); "add": want > got (kills got <= want)
                        want = want[1:] if invert == "drop" else want + [f"{otype}:__sabotage__"]
                    names = ({tp["object"].split(":", 1)[1] for tp in tuples
                              if tp["object"].startswith(otype + ":")}
                             | {x.split(":", 1)[1] for x in exp})
                    got = sorted(f"{otype}:{n}" for n in sorted(names)
                                 if leg.check(p, ty, nm, rel, otype, n))
                    if got != sorted(want):
                        bad.append((ln, "list_objects", tst.get("name"), lo["user"], rel, otype, want, got))
            for lu in tst.get("list_users") or []:
                ot, on = lu["object"].split(":", 1)
                for flt in lu["user_filter"]:
                    ftype, frel = flt["type"], flt.get("relation") or "..."
                    suffix = "" if frel == "..." else "#" + frel
                    for rel, a in (lu.get("assertions") or {}).items():
                        ran[(ln, "list_users")] += 1
                        exp = set(a.get("users") or [])
                        want = set(exp)
                        if invert:  # same two-way corruption as list_objects
                            want = set(sorted(exp)[1:]) if invert == "drop" else exp | {f"{ftype}:__sabotage__"}
                        names = ({tp["user"].split(":", 1)[1].split("#")[0] for tp in tuples
                                  if tp["user"].startswith(ftype + ":")}
                                 | {x.split(":", 1)[1].split("#")[0] for x in exp
                                    if x.startswith(ftype + ":")}) - {"*"}
                        if leg.check(frel, ftype, "*", rel, ot, on):
                            got = {f"{ftype}:*{suffix}"}          # OpenFGA form: star alone
                        else:
                            got = {f"{ftype}:{n}{suffix}" for n in sorted(names)
                                   if leg.check(frel, ftype, n, rel, ot, on)}
                        if got != want:
                            bad.append((ln, "list_users", tst.get("name"), lu["object"], rel,
                                        ftype, sorted(want), sorted(got)))
    return ran, bad


@lru_cache(maxsize=None)
def run_live(name: str):
    """Run a store on the legs that live-admit it (the accepted set is NOT assumed)."""
    case = next(c for c in load_cases() if c.name == name)
    adm = admission(name)
    legs = tuple(ln for ln in LEGS if adm[ln] is None and not case.modular)
    return run_case(case, legs)


def totals():
    skips: dict[str, list[int]] = {}
    run: Counter = Counter()
    for case in load_cases():
        r = reason(case)
        if r is not None:
            s = skips.setdefault(r, [0, 0, 0, 0])
            s[0] += 1
            for i, n in enumerate(case.counts()):
                s[i + 1] += n
        ran, _ = run_live(case.name)
        run.update(ran)
    return skips, run


def report() -> str:
    skips, run = totals()
    lines = ["OpenFGA sample stores @ " + PINNED_COMMIT[:7] + f": {len(load_cases())} store yaml files"]
    for r, s in sorted(skips.items()):
        lines.append(f"  skipped {r}: {s[0]} files, assertions check={s[1]} list_objects={s[2]} list_users={s[3]}")
    for leg in LEGS:
        lines.append(f"  ran on {leg}: check={run[(leg, 'check')]} list_objects="
                     f"{run[(leg, 'list_objects')]} list_users={run[(leg, 'list_users')]}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- tests

def test_vendored_tree_is_the_pinned_copy():
    """Provenance: license present and Apache-2.0, attribution kept, bytes pinned."""
    assert "Apache License" in _text(ROOT / "LICENSE") and "Version 2.0" in _text(ROOT / "LICENSE")
    notice = _text(ROOT / "NOTICE.txt")
    assert "github.com/openfga/sample-stores" in notice and "Okta" in notice
    assert vendored_digest() == VENDORED_SHA256, (
        "vendored OpenFGA sample stores changed; re-vendor deliberately from commit "
        + PINNED_COMMIT)


@pytest.mark.parametrize("case", load_cases(), ids=lambda c: c.name)
def test_sample_store_assertions(case):
    r = reason(case)
    if r is not None:
        # counted, printed and pinned by test_skip_and_run_counts_are_pinned; not a pytest skip
        assert r in PINNED_SKIPS, f"{case.name}: new skip reason {r!r}: {admission(case.name)}"
        return
    ran, bad = run_live(case.name)
    assert sum(ran.values()) > 0, f"{case.name}: ran nothing"
    want_legs = (({"oracle", "setengine"} if case.name in ORACLE_SETENGINE_ADMITS else set())
                 | ({"store"} if case.name in GRAPH_ADMITS else set()))
    assert {ln for ln, _ in ran} == want_legs, (
        f"{case.name}: legs that ran {sorted({ln for ln, _ in ran})} != legs pinned {sorted(want_legs)}")
    assert not bad, f"{case.name}: {len(bad)} mismatches, first: {bad[:3]}"


def test_admission_is_pinned():
    """The live admission per leg equals the pinned sets (TK-320 may move the graph's)."""
    cases = [c for c in load_cases() if not c.modular]
    names = {c.name for c in cases}
    oracle_ok = {n for n in names if admission(n)["oracle"] is None}
    set_ok = {n for n in names if admission(n)["setengine"] is None}
    graph_ok = {n for n in names if admission(n)["store"] is None}
    assert oracle_ok == set_ok == set(ORACLE_SETENGINE_ADMITS), (
        sorted(oracle_ok ^ set(ORACLE_SETENGINE_ADMITS)), sorted(oracle_ok ^ set_ok))
    assert graph_ok == set(GRAPH_ADMITS), sorted(graph_ok ^ set(GRAPH_ADMITS))


def test_skip_and_run_counts_are_pinned(capsys):
    skips, run = totals()
    print(report())
    assert {k: tuple(v) for k, v in skips.items()} == PINNED_SKIPS, report()
    assert {leg: (run[(leg, "check")], run[(leg, "list_objects")], run[(leg, "list_users")])
            for leg in LEGS} == PINNED_RUN, report()


def test_every_refusal_reason_is_a_known_one():
    """No store is refused for a reason that is neither conditions nor modules (DEC-30)."""
    assert "other" not in {reason(c) for c in load_cases()}


def test_sabotage_inverted_expectations_make_every_assertion_red():
    """Permanent sabotage, corpus-wide: with every expectation corrupted, EVERY assertion of
    EVERY admitted store mismatches (mismatches == assertions run), so the comparator cannot
    pass by passing. Run on the oracle leg over every store it admits (the legs share one
    runner, and the per-leg pin in ``test_sample_store_assertions`` ties the legs to the
    admitted sets); a clean run of the same stores must have no mismatch and the same count.
    Observed 2026-12-09 on gdrive alone, all three legs: ``ran == 3+1+5`` per leg, mismatches
    ``== ran``; the corpus-wide figures are printed in the failure message and pinned by
    ``PINNED_RUN``'s oracle row (the survey's control was 1418 inverted checks)."""
    total = bad_total = 0
    for case in load_cases():
        if case.modular or case.name not in ORACLE_SETENGINE_ADMITS:
            continue
        for mode in ("drop", "add"):
            ran, bad = run_case(case, ("oracle",), invert=mode)
            n = sum(ran.values())
            assert n > 0, case.name
            assert len(bad) == n, (case.name, mode, len(bad), dict(ran))
            total += n
            bad_total += len(bad)
    assert total == bad_total == 2 * sum(PINNED_RUN["oracle"]), (total, bad_total)
    gd = next(c for c in load_cases() if c.name == "gdrive/store")
    for mode in ("drop", "add"):
        ran, bad = run_case(gd, invert=mode)
        assert len(bad) == sum(ran.values()) > 0, mode
    clean_ran, clean_bad = run_case(gd)
    assert not clean_bad and clean_ran == ran


def test_sabotage_a_leg_that_says_yes_to_everything_is_red():
    """Permanent sabotage of the INSTRUMENT: a leg that always answers True is red on every
    expected-false ``check`` of a store with such assertions, so the legs are really asked."""
    case = next(c for c in load_cases() if c.name == "accounting/store")
    expect_false = sum(1 for t in case.tests for ck in t.get("check") or []
                       for v in (ck.get("assertions") or {}).values() if v is False)
    assert expect_false > 0
    _, bad = run_case(case, ("always-true",), leg_classes={"always-true": AlwaysTrueLeg})
    assert sum(1 for b in bad if b[1] == "check") == expect_false


def test_list_users_star_form_is_openfga_form():
    """gdrive ``doc:public-roadmap#viewer`` expects ``user:*`` ALONE, though anne, beth and
    charles are covered: a leg that enumerated the concretes would be a mismatch."""
    case = next(c for c in load_cases() if c.name == "gdrive/store")
    assert any(a.get("users") == ["user:*"]
               for t in case.tests for lu in t.get("list_users") or []
               for a in (lu.get("assertions") or {}).values())
    _, bad = run_case(case)
    assert not bad


_CONDITIONAL_MODEL = (
    "model\n  schema 1.1\ntype user\ntype doc\n  relations\n"
    "    define viewer: [user with in_office]\n")


@pytest.mark.parametrize("parse", [parse_openfga_schema, orc.parse_schema_ast],
                         ids=["product", "oracle"])
def test_condition_refusal_says_why_and_what_instead(parse):
    """TK-321 Log: the refusal of a conditional restriction (the sample stores' ``with``)
    must give the WHY (request-time context cannot be precomputed into the closure) and
    the INSTEAD (evaluate in the app around check, or an app-maintained relation such as an
    ip-range or time-window group), in BOTH parsers. test_tk137 pins only the prefix, so
    deleting either clause would otherwise leave every test green."""
    with pytest.raises(ValueError) as ei:
        parse(_CONDITIONAL_MODEL)
    msg = str(ei.value)
    for needle in ("conditional type restriction 'user with in_office'",
                   "request-time context cannot be precomputed into the closure",
                   "evaluate the condition in the app around check",
                   "app-maintained relation", "ip-range or time-window group"):
        assert needle in msg, (needle, msg)


_CONDITION_BLOCK_MODEL = (
    "model\n  schema 1.1\ncondition in_office(ip: string) {\n  ip == \"x\"\n}\n"
    "type user\n")


@pytest.mark.parametrize("parse", [parse_openfga_schema, orc.parse_schema_ast],
                         ids=["product", "oracle"])
def test_condition_block_refusal_says_why_and_what_instead(parse):
    """TK-321 verify fix: the ``condition`` block head is refused with the same WHY and
    INSTEAD as the ``with`` restriction, in BOTH parsers."""
    with pytest.raises(ValueError) as ei:
        parse(_CONDITION_BLOCK_MODEL)
    msg = str(ei.value)
    for needle in ("OpenFGA conditions",
                   "request-time context cannot be precomputed into the closure",
                   "evaluate the condition in the app around check",
                   "ip-range or time-window group"):
        assert needle in msg, (needle, msg)


def test_json_conditions_refusal_says_why_and_what_instead():
    """TK-321 verify fix: a JSON-ported model with ``conditions`` hits the front end first;
    its refusal gives the same WHY and INSTEAD."""
    from zanzibar.schema import parse_openfga_json
    model = {"schema_version": "1.1", "type_definitions": [{"type": "user"}],
             "conditions": {"in_office": {"name": "in_office", "expression": "true"}}}
    with pytest.raises(ValueError) as ei:
        parse_openfga_json(model)
    msg = str(ei.value)
    for needle in ("OpenFGA conditions",
                   "request-time context cannot be precomputed into the closure",
                   "evaluate the condition in the app around check",
                   "ip-range or time-window group"):
        assert needle in msg, (needle, msg)
