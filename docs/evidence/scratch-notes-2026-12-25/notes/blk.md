# blk: whole blocks on the repaired glue (started 14:10 UTC 12-25)
- READ study report, plan 1-12, seam, glue, step3, processor. Prototype runs on c1128f0's src: copies blk/base (plain) and blk/ref (by_reference.py applied); blk/oldproto = 8a32cb7 prototype ("before")
- RUN resid.py: 531 of 926 keys of the 300i widest join (861 of 1164 site join) HAVE a residue (upos names two usersets, no stars) -> the study's "residue objects stay per key" would fall under its own kill rule 3; so B must take residues in sets
- PLAN: A = blocks in seam (Block subs x objs, bump rectangle, known rectangles as sets, mapping per family); B = Across (sets of objects per person) + Down (sets of people per object), no per-key path for bare persons; C = sealed reads + schema-declared check
- RUN A done: fuzz 100-124, 3000-3039 bound 1, 3100-3139 bound 5 paths 2 cap 4: 0 wrong, witness green/red as before; snapshot blk/protoA. Next B
- RUN B first version works (sets.py + glue run loop): widest 1000i 142/146 ms sqlite, 300i 43/50, fuzz 65 seeds clean; snapshot protoB0
- RUN digests 300i (rows+outbox) == RpMAG for all 10 states, also SEAM_BOUND=700; conf rows == RpMAGZN all 8, outbox == 8a32cb7's (which already differed from RpMAGZN's from `restrict` on)
- RUN sabotages all red (witness.py 14 worlds): losssign, side, negignored (across+down), undeclared, undeclared+blind, unread, unread+blind, oneparent, row_stale; fuzz: lostsign, losssign, side, nobut
- PG: my server port 56471, dir /var/tmp/blk-pg-pLmX08 (postgres user cannot traverse /tmp/claude-0, 0700, so NOT in the notes folder); stop: bash blk/pg.sh stop
- RUN fuzz + fuzz2 campaigns (fuzz2.done, fuzz1_part.log, fuzz3.log): 0 wrong; C's table check first refused by-ref schemas (fixed)
- RUN second timing series: widest 1000i do median 152.5 (> 150), first series 136.5: AT the kill line. Need a pre-fixed larger run; pool everything, report all
- RULE FIXED BEFORE THE RUN (kill line, widest 1000i SQLite): code frozen as in $F now. 12 alternating rounds, 5 repeats per process, before/final. The kill figure is the median over ALL final repeats of `do`, and of `undo`, separately; either over 150 ms = KILL B. No round dropped, no second run. Both earlier series (136.5 and 152.5) are reported beside it.
1bc65401fff8833c490801a20cc1ded9262ab6e50c034b5a194cd48ad63b10e0  seam.py
b11ecfdb3b647a380c37559bed425eaa69f8e5ac4b3a13fe79483215c6fb322e  glue.py
50367a0f76d0db696c8c66c915de0248105c6884736136a9024d6b8b288ce3cc  sets.py
- RUN fixed-rule series: final widest 1000i do/undo scaled 129.8/127.5, unscaled 146.4/135.6 (6 of 12 unscaled do runs >150, 1 of 12 scaled). GO by the rule, thin margin. bench keeps one median per process, so the rule was applied to 12 process medians, not to every repeat
- DONE: committed, server stopped and deleted, copies removed
