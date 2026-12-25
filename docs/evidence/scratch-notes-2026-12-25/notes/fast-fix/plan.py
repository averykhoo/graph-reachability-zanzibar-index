p='docs/tk349-fastest-glue-plan-2026-12-25.md'; s=open(p).read()
def sub(a,b):
    global s
    assert s.count(a)==1,(a[:70],s.count(a)); s=s.replace(a,b)
sub("> Labels: **RUN**","""> **2026-12-25, later still: an independent check of the prototype found five faults that section 10 had not said.** All five are fixed and measured again: **section 11**, which also corrects sections 3, 5, 7 and 10 where they are marked.
> No build decision is reversed; steps 3 and 5 each gain things they owe.
> Labels: **RUN**""")
sub("(first value 50,000; REASONED). Correct by rule (c) of section 2.","(first value 50,000; REASONED). Correct by rule (c) of section 2. **Corrected in section 11:** testing the bound between batches does not bound anything; the work itself must be cut into pieces.")
sub("| `::_keys_referencing` fetching every object that records a dying person (RUN, profile: 3,650 statements at 1,000 issues) | issues | an existence query, in step 3 |","| `::_keys_referencing` fetching every object that records a dying person (RUN, profile: 3,650 statements at 1,000 issues) | issues | an existence query, in step 3; missing in the first prototype, now there: section 11, item 1 |")
sub("| bounded, section 3, item 7 |","| bounded, section 3, item 7, and only so with section 11, item 5; the list of objects still to be evaluated is not bounded by it |")
sub("| 5 | operands by reference | **build, last**, after the Lean estimate of section 4 |","| 5 | operands by reference | **build, last**, after the Lean estimate of section 4, **and only with the lookup repair of section 11, item 3** (without it \"who has this permission\" sends 32% to 39% more statements) |")
sub("| **build**, with the five amendments below |","| **build**, with the five amendments below and the four of section 11 |")
a=s.index("Stop rule of section 7: the new issue, the level change, the narrow join and the site join are within"); b=s.index("What is left there is our Python per changed pair"); s=s[:a]+"""Stop rule of section 7, corrected (the first text named misses on SQLite only, and called the new issue in): with steps 2 to 4 as measured in section 11, **on SQLite** the widest join (66 against 8) and the page restriction (151 against 24) miss it, and the new issue (79 against 27) and the
Confluence site join (20 against 1) pass with nothing to spare. **On PostgreSQL**, with 6a and 6b, the Confluence site join misses it (37 against 5) and the widest join does by a little (117 against 37); the restriction (198 against 112) is in.
"""+s[b:]
sub("- The prototype does not warn when a suspended fan-out limit is passed, as the shipped code does; the limit itself is kept. The limits on fan-out and path count were not sabotaged.\n","- The limits on fan-out and path count were not sabotaged here, and both had a fault: section 11, items 2 and 4.\n")
s=s.rstrip('\n')+'\n'+open('../notes/fast-fix/sec11.md').read()
open(p,'w').write(s)
