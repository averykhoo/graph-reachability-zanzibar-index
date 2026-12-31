"""`TK130`: the one-hop note's caps cannot be evaded by line LENGTH. The whole file is capped
in bytes (`scripts/handoff_lint.py::MAX_BYTES`), and its banner in lines and line width
(`::BANNER_MAX_LINES`, `::BANNER_MAX_WIDTH`, `::check_banner_size`; moved there by `TK-409`).

Sabotage of the two banner halves (TK-409, 2026-12-31), literal output in
docs/evidence/tk409-task-tool-removal-2026-12-31.md.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        "tk130_" + name, str(REPO_ROOT / "scripts" / (name + ".py")))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


HL = _load("handoff_lint")


def _ceilings(root: Path) -> list[str]:
    out: list[str] = []
    old = HL.REPO
    HL.REPO = str(root)
    try:
        HL.check_ceilings(out.append)
    finally:
        HL.REPO = old
    return out


def _seed_ceiling_root(root: Path, handoff: bytes) -> None:
    """A temp root holding every file `check_ceilings` reads: a missing one is its own red."""
    (root / "formal").mkdir(parents=True, exist_ok=True)
    (root / "formal" / "HANDOFF.md").write_bytes(b"# formal\n")
    # byte-capped too since TK131, and a slack RATCHET since fix-hk (2026-10-07d): a stub far
    # under its cap would be its own red (MAX_BYTES_SLACK), so it is written AT the cap.
    claude = b"# CLAUDE\n"
    (root / "CLAUDE.md").write_bytes(claude + b"x" * (HL.MAX_BYTES["CLAUDE.md"] - len(claude)))
    (root / "HANDOFF.md").write_bytes(handoff)


def _layered_note() -> str:
    """The 2026-10-07 shape: few lines, each a stack of dated layers ~1.3k chars wide."""
    layer = "2026-09-22c -- an old layer that should have been rewritten, not kept. " * 18
    banner = "\n".join("> " + layer for _ in range(HL.BANNER_MAX_LINES))
    return ("# HANDOFF -- the one-hop note\n\n## Banner\n\n" + banner +
            "\n\n## Still owed\n\n- Nothing.\n\n## Next session\n\n- board\n")


# --- the whole-file byte cap (handoff_lint.py::MAX_BYTES) --------------------------------

def test_a_note_inside_its_line_cap_but_over_its_byte_cap_is_red(tmp_path):
    """The evasion itself: under MAX_LINES, over MAX_BYTES. The line ceiling stays SILENT on
    this file -- that silence is the hole -- and the byte ceiling is the one red."""
    text = _layered_note()
    assert len(text.split("\n")) < HL.MAX_LINES["HANDOFF.md"]
    assert len(text.encode("utf-8")) > HL.MAX_BYTES["HANDOFF.md"]
    _seed_ceiling_root(tmp_path, text.encode("utf-8"))
    fails = _ceilings(tmp_path)
    assert len(fails) == 1, fails
    assert fails[0].startswith("HANDOFF.md is %d bytes, ceiling %d"
                               % (len(text.encode("utf-8")), HL.MAX_BYTES["HANDOFF.md"])), fails
    assert "lines, ceiling" not in fails[0], fails


def test_the_byte_cap_is_exact_at_its_boundary_and_blind_to_crlf(tmp_path):
    """At the cap is legal, one byte over is red, and a CRLF checkout of an at-cap file is
    legal: Windows working trees are CRLF (`core.autocrlf`) and CI is LF, and the two must
    measure the same file the same way."""
    cap = HL.MAX_BYTES["HANDOFF.md"]
    head = "# HANDOFF\n\n## Banner\n\n> 2026-10-07d -- x\n\n"
    body_lines = (cap - len(head)) // 150
    at_cap = head + ("y" * 149 + "\n") * body_lines
    at_cap += "z" * (cap - len(at_cap.encode("utf-8")))
    assert len(at_cap.encode("utf-8")) == cap
    assert len(at_cap.split("\n")) <= HL.MAX_LINES["HANDOFF.md"]

    _seed_ceiling_root(tmp_path, at_cap.encode("utf-8"))
    assert _ceilings(tmp_path) == []

    _seed_ceiling_root(tmp_path, (at_cap + "z").encode("utf-8"))
    fails = _ceilings(tmp_path)
    assert len(fails) == 1 and ("is %d bytes, ceiling %d" % (cap + 1, cap)) in fails[0], fails

    crlf = at_cap.replace("\n", "\r\n").encode("utf-8")
    assert len(crlf) > cap
    _seed_ceiling_root(tmp_path, crlf)
    assert _ceilings(tmp_path) == [], "a CRLF checkout must measure as its LF text"


def test_a_byte_cap_on_a_missing_file_is_itself_red(tmp_path):
    """A ceiling on a file that does not exist guards nothing, so both ceilings say so:
    one MISSING from the line loop and one from the byte loop."""
    (tmp_path / "formal").mkdir()
    (tmp_path / "formal" / "HANDOFF.md").write_bytes(b"# formal\n")
    (tmp_path / "CLAUDE.md").write_bytes(b"# CLAUDE\n")
    fails = _ceilings(tmp_path)
    assert sum(f.startswith("MISSING: HANDOFF.md") for f in fails) == 2, fails


def test_the_byte_cap_covers_the_root_note_and_rides_the_gated_check():
    """`check_ceilings` is `CHECKS[0]`, and `verify.sh` lean step 4f runs the script whose
    `main` walks CHECKS; a cap held in a dict nobody iterates would pass by reading nothing."""
    assert "HANDOFF.md" in HL.MAX_BYTES
    assert HL.CHECKS[0] is HL.check_ceilings
    verify = (REPO_ROOT / "formal" / "verify.sh").read_text(encoding="utf-8")
    assert '"$REPO_ROOT/scripts/handoff_lint.py"' in verify
    assert 'task tree lint: RETIRED' in verify  # 4g retired 2026-11-03 (context-engine CE-167)


# --- the banner caps (handoff_lint.py::check_banner_size) --------------------------------

def _banner_fails(tmp_path: Path, banner_lines: list[str]) -> list[str]:
    note = ("# HANDOFF\n\n## Banner (2026-10-07d)\n\n" +
            "\n".join("> " + ln for ln in banner_lines) + "\n\n## Still owed\n\n- Nothing.\n")
    (tmp_path / "HANDOFF.md").write_bytes(note.encode("utf-8"))
    out: list[str] = []
    old = HL.REPO
    HL.REPO = str(tmp_path)
    try:
        HL.check_banner_size(out.append)
    finally:
        HL.REPO = old
    return out


def test_an_overwide_banner_line_is_red_even_at_the_line_cap(tmp_path):
    """Exactly BANNER_MAX_LINES lines, so the line cap is silent, and ONE line -- not the
    first -- one character too wide."""
    w = HL.BANNER_MAX_WIDTH
    lines = ["2026-10-07d -- headline"] + ["ok line %d" % n
                                          for n in range(HL.BANNER_MAX_LINES - 1)]
    lines[5] = "x" * (w + 1)
    fails = _banner_fails(tmp_path, lines)
    assert len(fails) == 1, fails
    assert ("wider than %d characters" % w) in fails[0], fails
    assert ("banner line 6 is %d" % (w + 1)) in fails[0], fails


def test_the_real_evading_line_is_red(tmp_path):
    """The widest banner line on 2026-10-07 was 3762 characters as written; a cap raised
    past it guards nothing."""
    lines = ["2026-10-07d -- headline", "layered " * 470 + "xx"]
    assert len(lines[1]) == 3762
    fails = _banner_fails(tmp_path, lines)
    assert len(fails) == 1 and "banner line 2 is 3762" in fails[0], fails


def test_a_banner_one_line_over_the_line_cap_is_red(tmp_path):
    """At the cap is legal and one over is red; a `## ` line inside a fence does not end the
    section, so a fence cannot hide the lines after it."""
    lines = ["line %d" % n for n in range(HL.BANNER_MAX_LINES)]
    assert _banner_fails(tmp_path, lines) == []
    fails = _banner_fails(tmp_path, lines + ["one more"])
    assert len(fails) == 1 and "banner is %d lines" % (HL.BANNER_MAX_LINES + 1) in fails[0], fails
    fenced = ("## Banner\n\n```\n## not a heading\n```\n" + "x\n" * HL.BANNER_MAX_LINES)
    assert len(HL._banner_sections(fenced.split("\n"))[0]) == HL.BANNER_MAX_LINES + 3


def test_the_byte_cap_binds_before_a_full_banner_of_full_width_lines():
    """The caps are a pair: a full banner of full-width lines overflows MAX_BYTES, so the
    file cap binds first and the width cap only stops one line from swallowing it."""
    assert HL.BANNER_MAX_LINES * HL.BANNER_MAX_WIDTH > HL.MAX_BYTES["HANDOFF.md"]


def test_a_banner_line_exactly_at_the_width_cap_is_legal(tmp_path):
    """The `> ` blockquote marker is not counted."""
    lines = ["2026-10-07d -- headline", "y" * HL.BANNER_MAX_WIDTH]
    assert _banner_fails(tmp_path, lines) == []


def test_the_banner_caps_ride_the_gated_check():
    assert HL.check_banner_size in HL.CHECKS
    assert HL.BANNER_MAX_WIDTH > 0
