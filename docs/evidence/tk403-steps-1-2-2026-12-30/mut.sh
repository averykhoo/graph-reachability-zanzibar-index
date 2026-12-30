#!/bin/bash
# mut.sh name file 'python replace expr old|||new' tests...   (literal, must match once)
S=/tmp/claude-0/s/568974596689/scratchpad; T=$S/wt/tk403s12-verify-mut; cd $T
name=$1; f=src/zanzibar/graphindex/$2; spec=$3; shift 3
/root/.venvs/zanzibar/bin/python - "$f" "$spec" <<'P' || exit 9
import sys; f,s=sys.argv[1:]; a,b=s.split('|||'); t=open(f).read(); assert t.count(a)==1,(t.count(a),a); open(f,'w').write(t.replace(a,b))
P
echo "=== $name dsn=${ZANZIBAR_TEST_DSN:+pg}"; L=$(mktemp $S/tk403s12-verify/mut-XXXX.log)
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$T:$T/src timeout 900 /root/.venvs/zanzibar/bin/python -m pytest -q -p no:cacheprovider -x --maxfail=30 "$@" > $L 2>&1; echo "rc=$?"
grep -E "^(FAILED|ERROR|E   [A-Z])|passed|failed" $L | cut -c1-230 | sort | uniq -c | head -14
git checkout-index -f -- $f; git status --short
