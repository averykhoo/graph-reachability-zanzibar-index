import sys, json
p='docs/tk350-full-size-plan-2026-12-25.md'; s=open(p).read(); V=json.load(open(sys.argv[1]))
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(s.count(a),a[:90])
    for k,v in V.items(): b=b.replace('@'+k+'@',v)
    assert '@' not in b,b[b.index('@')-20:][:60]
    s=s.replace(a,b)
R("**RUN** unless labelled. Code:","**RUN** unless labelled. **All figures of this section except the team tenant's are of the code after section 14's fixes** (the first version's are in this file's history at `62dec85`). Code:")
R("Raw output: `docs/evidence/tk350-full-size-prototype-2026-12-25/`.","Raw output: `docs/evidence/tk350-full-size-prototype-2026-12-25/`, the second version's in its folder `second/`.")
R("Two kill rules went red as worded (2 and 4). Neither stops the plan, for the reasons given below, but both are the owner's to overrule.","Two kill rules went red as worded (2 and 4). This plan goes on in spite of both, for the reasons given below, which is PROVISIONAL: the owner has not ruled on either.")
a=s.index("| small stores, read:"); b=s.index("Schemas the compiler refuses are left out")
new="""| small stores, read: every pair and count, checks and lookups against the shipped index, in both forms | 189 stores equal; 132,618 checks, 36,709 lookups | 38 equal; 32,350 checks, 7,964 lookups |
| the same stores against the oracle | 11,334 questions, 1,271 of them yes, 0 different | 2,280, 249 yes, 0 different |
| histories: the shipped index's net change applied to the sets, everything compared after every write, some writes rolled back | 156 equal; 8,940 writes, 1,042 rolled back, 36,679 changed pairs | @pgw@ |
| two connections writing the same rows, 80 transactions | not applicable | 0 wrong pairs with the store lock, @race@ without it |
| a second store, a rebuild from other facts, a build rolled back | right, no id given twice | right; also two builders and a writer at once, @par@ |
| two builds one fact apart, the difference applied to the first (up to 45 million pairs, 13,537 changed) | @reb@ equal | not run |

Three small stores of four had rows cut to 8 to 64 ids, so 123 of the 189 crossed a row (before, almost none did); ids began at a random place, and a third had their runs of ids split.
"""
for k,v in V.items(): new=new.replace('@'+k+'@',v)
assert '@' not in new; s=s[:a]+new+s[b:]
R("| Jira open, PostgreSQL | 2,000 (1,382), 0 | 1,000 (194), 0 | 10, 0 |","| Jira open, PostgreSQL | 2,000 (1,382), 0 | 1,000 (194), 0 | 20, 0 |")
R("| 20, 0 (5 of them empty) |","| 20, 0 (6 of them empty) |"); R("| 10, 0 (2 of them empty) |","| 20, 0 (6 of them empty) |")
R("| Jira team tenant, SQLite | 2,500","| each relation of an issue or page asked alone, both sites, both databases | | | 248, 0 (@emp@ of them empty) |\n| Jira team tenant, SQLite (first version) | 2,500")
a=s.index("**Deliberate breaks: 10 of 10 went red**"); b=s.index("### What it costs")
s=s[:a]+"""**Deliberate breaks: 15 of 15 went red**, and the unbroken code stayed green: a path count lost on repack; a direct count lost; a removal that reaches one table; a chunk off by one at a boundary; an empty row kept;
a removed node left in its family; a node numbered twice; **ids numbered from 1 (on both databases)**; **a new chunk not told to `zanzibar_reach_where`**; **an emptied chunk left in it**; **a relation left out of it by the builder**;
**the star forgotten in "who can see Y"**; small audience differences forgotten; a bridge count above 1 dropped; an excluded subject ignored in a lookup. The sixteenth is the lock, above.
The id break was green at first: the check put the unbroken function back before it ran. Repaired, then red (`second/sab-numbers.log`).

"""+s[b:]
R("| full size | Jira, SQLite | Jira, PostgreSQL | Confluence, SQLite | Confluence, PostgreSQL | team, SQLite |","| full size | Jira, SQLite | Jira, PostgreSQL | Confluence, SQLite | Confluence, PostgreSQL | team, SQLite (first version) |")
R("| build, CPU s (client + server) | 584 | 479 + 379 | 280 | 200 + 128 | 97 |","| build, CPU s (client + server) | @jb@ | @jpb@ | 262 to 271 | 194 to 215 + 142 to 154 | 97 |")
R("| peak memory of the builder | 843 MB | 598 MB | 646 MB | 405 MB | 457 MB |","| peak memory of the builder | @jm@ MB | @jpm@ MB | 663 MB | 417 MB | 457 MB |")
R("| whole graph index on disk | 4.88 GB | **9.74 GB** | 1.56 GB | **3.32 GB** | 0.97 GB |","| whole graph index on disk | 4.93 GB | **9.85 GB** | 1.58 GB | **3.39 GB** | 0.97 GB |")
R("| of it the reach tables | 1.79 GB | 3.90 GB | 0.34 GB | 1.12 GB | 0.25 GB |","| of it the four reach tables | 1.86 GB | 4.01 GB | 0.36 GB | 1.18 GB | 0.25 GB |\n| of these `zanzibar_reach_where` | 31 MB | 116 MB | 17 MB | 64 MB | none |")
R("| check through the shipped code, CPU ms (client + server) | 0.65 | 0.90 + 0.44 | 0.94 | 1.24 + 0.65 | 0.76 |","| check through the shipped code, CPU ms (client + server) | @jc@ | @jpc@ | 0.83 | 1.69 + 0.65 | 0.76 |")
R("| the roaring engine's check, client ms | 1.9 | 2.1 | 484 | 403 | 1.3 |","| the roaring engine's check, client ms | @jr@ | @jpr@ | 419 | 430 | 1.3 |")
R("| the statement on one pair alone, microseconds | 12 | 14 + 20 | 10 | 13 + under 50 | 9 |","| the statement on one pair alone, microseconds | 12 | 16 + 30 | 10 | 19 + under 50 | 9 |")
R("| what can X see: answers; CPU ms, median | 909,916; 1,592 | 888,716; 1,559 + 1,460 | 27,659; 119 | 28,868; 87 + 70 | 5,719; 22 |","| what can X see: answers; CPU ms, median | @jl@ | @jpl@ | 30,982; 68 | 30,982; 100 + 90 | 5,719; 22 |\n| the same for a relation with no answer (parent of an issue or page) | 0; 0.02 | 0; @jp0@ | 0; 0.02 | 0; 0.1 + 0.7 | not run |\n| the same for one with few answers (reporter; restricted editor) | @jrep@ | @jprep@ | 104; 1.7 | 104; 1.3 + 2.7 | not run |")
R("| who can see Y: CPU ms, median (largest) | 0.8 (47) | 0.5 (48) | 0.5 (1.8) | 0.7 (1.4) | 0.2 (0.8) |","| who can see Y: CPU ms, median (largest) | @jw@ | @jpw@ | 0.2 (1.3) | 0.5 (1.7) | 0.2 (0.8) |")
R("(4.12 GB of Jira's 9.74)","(4.12 GB of Jira's 9.85)")
R("- The build costs more than predicted because","- The machine was busier than in the first runs (load 4 to 6 on 4 cores), and the same build varied by a third between runs: read CPU as a size.\n- The build costs more than predicted because")
# writes
a=s.index("| new issue: its project | 4,980 |"); b=s.index("- **A new issue at full size**")
s=s[:a]+V['wr']+"\n"+s[b:]
R("1,016 subject rows, 7 statements, 12 to 15 ms of client CPU and 10 to 20 on the server, 430 KB of log on average over 200 of them.","1,016 subject rows, 8 statements, 24 ms of client CPU and 18 on the server, 474 KB of log on average over 200 of them\n  (first version: 27, 17 and 430 KB in the same test). It also writes 44 rows of `zanzibar_reach_where` on average: 2,600 to 4,000 for the one issue in about 195 that opens a chunk, 3 to 5 for the others.")
R("(0.35 CPU s, 30 MB of log) and the largest 253,512 (4.1 CPU s, 338 MB)","(0.6 CPU s, 29 MB of log) and the largest 253,512 (5.6 CPU s, 339 MB)")
R(s[s.index("| 2. a real write over 3 times"):s.index("| 3. 200 writes without")],"| 2. a real write over 3 times today's log or CPU | @k2@ |\n")
R("grew the two tables by 0.05 MB of 1,309 and 0.13 MB of 2,558.","grew the two large tables by 0.02 MB of 1,309 and 0.13 MB of 2,558, the two small ones by nothing.")
R("On the smallest store the subject table went from 0.27 to 1.41 MB, and","On the smallest store the subject table went from 0.27 to 1.41 MB (twice, both versions), and in the first version")
a=s.index("| 4. a check over 1 ms of CPU | **Red"); b=s.index("| 5. the seam needs")
s=s[:a]+V['k4']+"\n"+s[b:]
R("2. **`zanzibar_reach_family(store_id, type, predicate, chunk, body)`**: which ids of a chunk are nodes of one relation. Without it, a lookup of one relation decodes and names everything the person reaches. 128,985 rows, 28 MB for Jira on PostgreSQL.",
"2. **`zanzibar_reach_family`** and **`zanzibar_reach_where`**: which ids of a chunk are nodes of one relation, and which chunks hold any for a person. Without the first, a lookup of one relation names everything the person reaches;\n   without the second it still reads and decodes all of it. 128,944 and 806,179 rows, 29 and 116 MB for Jira on PostgreSQL.")
R("Dense: 21,055,304 nodes, highest id 21,090,682.","Dense: 21,055,304 nodes, highest id 21,055,338 in an empty database. The ids come from the database's sequence.")
R("6. **A dense answer (over 5,000 names and an eighth of the relation) is named by one scan of the relation.** Smaller ones are named 900 at a time, which is why Confluence's lookups take 26 to 57 statements.",
"6. **A dense answer (over 5,000 names and a third of the relation) is named by one scan of the relation.** The relation's size is counted no further than three times the answers, so this stays bounded by them.\n   Smaller ones are named 900 at a time, which is why Confluence's lookups take 25 to 53 statements.")
R("| 1 streaming builder into today's tables | **go now** | pairs, counts, nodes and residues equal to the shipped index on every store compared, entity numbers too where the shipped builder was the bulk one (otherwise it numbers names as they arrive); the residue reference table was filled but not compared row by row; under 850 MB.",
"| 1 streaming builder into today's tables | **go now, with node ids from the sequence** (the first version said go without it: wrong) | pairs, counts, the derived mark, nodes, residues and residue references equal to the shipped index on every store compared, entity numbers too where the shipped builder was the bulk one (otherwise it numbers names as they arrive); a second store and a rebuild in one database; under 900 MB.")
R("full-size reads on both databases. Four tables and one index, not three tables |","full-size reads on both databases. Five tables with the form row, and one index. A person's lookup follows its answers; a userset's does not (row 7) |")
R("| 6 set engine lookups over memory | **no evidence here** | not touched |","| 6 set engine lookups over memory | **no evidence here** | not touched |\n| 7 lookups for a userset | **go, needed before the claim \"every lookup is answer-sized\"** | section 14 |")
s=s.rstrip('\n')+"\n\n"+open('/tmp/claude-0/s/625499367457/scratchpad/notes/scale-fix/s14.md').read()
for k,v in V.items(): s=s.replace('@'+k+'@',v)
assert '@' not in s[s.index('## 13.'):], s[s.rindex('@')-80:][:120]
open(p,'w').write(s)
