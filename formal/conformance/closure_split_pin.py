#!/usr/bin/env python3
"""TK-103 pin: which AUDITED Lean names the HEADLINE theorems rest on.

`formal/audited_closure.txt` lists every name of `formal/audited_theorems.txt` that lies in
the transitive project-constant closure of the `HEADLINE_AUDITS` theorems (the union
closure; method and controls: `formal/probes/tk103_audited_vs_headline_2026-12-10.lean`,
map: `docs/tk103-audited-vs-headline-closure-2026-12-10.md`).

  --check     (default; verify.sh `lean` step 4a2) run the probe and compare.
              FAILS if a pinned name left the closure (a headline stopped resting on
              it), if a new audited name entered the closure (regenerate deliberately),
              if the probe's own controls fail, or if any audited name is UNRESOLVED.
              Audited names OUTSIDE the closure are free to grow (adding audits is free).
  --generate  rewrite the pin from a live probe run.

Needs built oleans and `lake` (`~/.elan/bin`); runs from formal/lean.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIN = ROOT / "formal" / "audited_closure.txt"
PROBE = "../probes/tk103_audited_vs_headline_2026-12-10.lean"
HEADER = """# formal/audited_closure.txt -- TK-103 pin: the audited names IN the union dependency closure of
# the HEADLINE_AUDITS theorems (formal/verify.sh). Every other audited name is OUT: proved,
# audited, but no headline rests on it (staged W3a/W3d ladder, witnesses, structural lemmas).
# Enforced by formal/conformance/closure_split_pin.py (verify.sh lean step 4a2).
# REGENERATE DELIBERATELY: python formal/conformance/closure_split_pin.py --generate
# and say in the commit why the load-bearing set moved.
"""


def headline_audits() -> set[str]:
    """The names in formal/verify.sh's HEADLINE_AUDITS="..." assignment."""
    m = re.search(r'^HEADLINE_AUDITS="([^"]*)"', (ROOT / "formal" / "verify.sh")
                  .read_text(encoding="utf-8"), re.M)
    if not m:
        sys.exit("FAIL: HEADLINE_AUDITS not found in formal/verify.sh")
    return set(m.group(1).split())


def run_probe() -> tuple[set[str], set[str], list[str], str]:
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".elan" / "bin") + os.pathsep + env["PATH"]
    r = subprocess.run(["lake", "env", "lean", PROBE], cwd=ROOT / "formal" / "lean",
                       env=env, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        sys.exit(f"FAIL: probe exited {r.returncode}:\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
    ins: set[str] = set()
    roots: set[str] = set()
    outs: set[str] = set()
    bad: list[str] = []
    for line in r.stdout.splitlines():
        m = re.match(r"^ROOTNAME\s+(\S+)\s*$", line)
        if m:
            roots.add(m.group(1))
            continue
        m = re.match(r"^(IN|OUT|UNRESOLVED|ROOT MISSING|CONTROL FAIL)\b\s*(.*)$", line)
        if not m:
            continue
        if m.group(1) == "IN":
            ins.add(m.group(2).strip())
        elif m.group(1) == "OUT":
            outs.add(m.group(2).strip())
        else:
            bad.append(line)
    hl = headline_audits()
    if roots != hl:
        bad.append("probe roots differ from verify.sh::HEADLINE_AUDITS: "
                   f"only in probe {sorted(roots - hl)}, only in verify.sh {sorted(hl - roots)}")
    if "CONTROL positive true negative true" not in r.stdout:
        bad.append("probe controls did not report 'positive true negative true'")
    return ins, outs, bad, r.stdout


def pinned() -> set[str]:
    return {l.strip() for l in PIN.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#")}


def main() -> int:
    gen = "--generate" in sys.argv
    ins, outs, bad, _ = run_probe()
    if bad:
        print("FAIL: probe problems:\n  " + "\n  ".join(bad))
        return 1
    audited = {l.strip() for l in (ROOT / "formal" / "audited_theorems.txt")
               .read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}
    if ins | outs != audited:
        print("FAIL: probe's audited universe differs from audited_theorems.txt:",
              sorted((ins | outs) ^ audited)[:10])
        return 1
    if gen:
        PIN.write_text(HEADER + "".join(n + "\n" for n in sorted(ins)), encoding="utf-8", newline="\n")
        print(f"wrote {PIN} ({len(ins)} IN, {len(outs)} OUT)")
        return 0
    pin = pinned()
    if len(pin) < 100:
        print(f"FAIL: {PIN} lists only {len(pin)} names; the pin itself was gutted.")
        return 1
    left, entered = sorted(pin - ins), sorted(ins - pin)
    if left or entered:
        print("FAIL: audited-vs-headline closure moved.")
        for n in left:
            print("  left the headline closure:", n)
        for n in entered:
            print("  entered the headline closure:", n)
        print("  regenerate deliberately: python formal/conformance/closure_split_pin.py --generate")
        return 1
    print(f"  headline closure split: {len(ins)} audited names load-bearing, "
          f"{len(outs)} not (pin matches)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
