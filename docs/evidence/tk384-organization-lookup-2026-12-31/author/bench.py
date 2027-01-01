import sys
from pathlib import Path
from benchmarks import atlassian_scale_bench as bench, full_scale as fs
fs.LOCK = Path('/tmp/claude-0/s/568974596689/scratchpad/tk384/bench/lock')
raise SystemExit(bench.main())
