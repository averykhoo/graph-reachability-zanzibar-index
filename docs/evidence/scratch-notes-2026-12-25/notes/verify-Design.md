verify-Design (a78a86a): RUN independent fuzz (vf.py, rf.py, af.py) 0 differences; section 5 defect and headline counts reproduced; sabotages reproduced.
Finding: Lean section omits GraphIndex/TtuDriver.lean (models tupleset/target feeders, ttu fan-out; zcli runs it; pinned capstones). Stable twins are 17, not 6. Node ids are never reused on SQLite.
