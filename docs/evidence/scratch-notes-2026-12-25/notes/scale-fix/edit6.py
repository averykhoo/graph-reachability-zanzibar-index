p='benchmarks/closure_sets_scale.py'; s=open(p).read()
a=s.index("    # a group's members as the subject"); b=s.index("    if orc:\n        from oracle")
s=s[:a]+s[b:]
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(s.count(a),a); s=s.replace(a,b)
R("if __name__ == '__main__': {'facts'",'''def group(src, target):
    """What can the MEMBERS of a group see, as a set (``group:x#member``)? The shipped code answers that with one check per object and
    boolean relation, whatever the storage. Counted here on small sites only."""
    idx = C.open_sets(Session(open_db(target)), 's', schema_of(src)); n = [0]; real = idx.check
    def check(*a): n[0] += 1; return real(*a)
    idx.check = check; c = time.process_time(); g = idx.idx.session.execute(text("select name from zanzibar_node where store_id='s' and type='group' and predicate='member' and wildcard='' order by id")).scalars().first()
    ot = 'ticket' if json.load(open(src + '.meta'))[0] == 'jira' else 'page'; got, _ = idx._forward_names('member', 'group', g, ot, 'can_view'); say('what can a group see', group=g, answers=len(got), checks=n[0], client_ms=round((time.process_time() - c) * 1e3))


if __name__ == '__main__': {'group': group, 'facts\'''')
R("    python -m benchmarks.closure_sets_scale ask FACTS","    python -m benchmarks.closure_sets_scale group FACTS.db TARGET          the lookup of a userset, on a small site\n    python -m benchmarks.closure_sets_scale ask FACTS")
open(p,'w').write(s)
