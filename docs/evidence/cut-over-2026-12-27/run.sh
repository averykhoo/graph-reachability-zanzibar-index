cd /tmp/claude-0/s/568974596689/scratchpad/cutover
OLD() { echo -n "  old(0.1.3) $*: "; nice v013/bin/python -I scripts/both.py $DB "$@"; }
NEW() { echo -n "  new(proto) $*: "; PYTHONPATH=$PWD/proto/src nice /root/.venvs/zanzibar/bin/python scripts/both.py $DB "$@"; }
