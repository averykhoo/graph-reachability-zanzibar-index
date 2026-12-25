# scale-builder running note
- 03:32 worktree wtsb at b15243b. READ: shipped bulk_build refuses Confluence (recursive page#can_view, compiled.sccs) -> falls back to incremental.
- Design: int ids = family base + ordinal in topological order; In-set per object node as roaring bitmaps, counts bit-sliced; derived nodes by set algebra;
  star = the w_any node id inside the set; entities in topological order (LIFO), evict when last dependent is done; second direction per 65,536-object chunk.
- files: notes/scale-builder/sb.py (builder), cmp.py (equality), run.py (scale)
- 03:50 RUN: both sites equal to shipped at small size (pairs, counts, flags, residues, rc). Jira open f=0.1: 452,296,844 pairs, 28.7 CPU s, 210 MB peak, 98 MB output.
- 04:00 RUN: JIRA OPEN f=1.0: 4,527,357,990 pairs, 300 CPU s, 552 MB peak RSS, file 692 MB (forward 335 MB, reverse 117 MB, residues 11 MB payload). log jo.log
- random schemas equal (rand 0-60, bsb/sb/rec 0-40). Campaign: camp.sh; sampled exactness at full size: t4.py
- 04:20 RUN: JO sampled 40 issues at f=1.0: 177,885 rows + 106 residues equal to shipped, forward direction equal (t4-jo.log). CONFLUENCE f=1.0: 87,406,978 pairs, 114 CPU s, 398 MB peak, file 325 MB (cf.log).
- queue q1.sh runs: t4 cf, then jira scoped 1.0 (js), team 1.0 (jt). Then: camp.sh, PG copy (rows.py), split compute/output, cleanup worktree + data/.
- 04:40 RUN f=1.0: team 515,221,356 pairs, 39 CPU s, 165 MB, 37 MB file (jt.log, sample equal); scoped 3,444,316,657 pairs, 254 CPU s, 480 MB, 694 MB file (js.log).
- t4 for confluence (pid 29862) paused by SIGSTOP while others run; resume with kill -CONT, or kill.
- 04:55 campaign 1000-1400 per family: 1,331 equal, 0 different (camp.log); 7 sabotages all red (sab.log, sab2, deep.py). Rows route: SQLite 4.3 us/pair, PG 16.6 us server CPU + 0.5 client, 135 B/pair (small world).
- own PG stopped and deleted. t4-cf resumed (pid 29862). Left: report, cleanup (worktree, data/).
- done: report.md written, data and worktree removed. py.sh needs a worktree at wtsb (b15243b) to run again.
