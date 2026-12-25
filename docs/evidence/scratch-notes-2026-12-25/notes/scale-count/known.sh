for a in "jira open 0.003 1000" "jira scoped 0.003 1000" "jira team 1 1000 issue_mult=0.01" "confluence open 0.01 1000"; do set -- $a; ./run.sh count.py $1 $2 $3 $4 k.pkl ${5:-} >/dev/null; ./run.sh stats.py k.pkl k.json bytes=0 roar=0 > /dev/null
python3 - "$a" <<'P'
import json,sys
R=json.load(open('k.json'))['relations']
for k in ('ticket#can_view','ticket#can_edit','page#can_view'):
    if k in R: print(sys.argv[1],k,'objects',R[k]['nodes'],'people pairs',R[k]['people'],'sets',R[k]['repeat']['sets'],'members',R[k]['repeat']['members'], 'nonempty', R[k]['repeat']['nodes'])
P
done
