# scale-count running note
- worktree wtsc (b15243b, detached). Scripts notes/scale-count/{count,validate,stats}.py, run.sh; numpy in lib/.
- counter validated equal to shipped builder (pairs, direct, path counts, derived, nodes, residues) on 10+ small worlds; bulk refuses Confluence (recursive can_view), so incremental there.
- RUN full Jira open: 4,527,357,990 pairs, 20.9M nodes, 540,275 distinct sets, counted in 95 CPU s / 797 MB. scoped, Confluence, team follow (full.sh resumes by file).
- RUN full: scoped 3,444,316,657; Confluence 87,406,978; team 515,221,356 (28,602,431 without people on leaves). Oracle samples at full size: 0 differences in 3,556 checks. Set-engine figures of the redesign note matched.
- RUN node/residue row bytes on PG 158.5 / 177.6 / 122.8 (nodebytes.py). full2.sh = sensitivity + finer byte samples.
- done; report.md; commit in detached worktree (now removed). To rerun: pip numpy into lib/.
