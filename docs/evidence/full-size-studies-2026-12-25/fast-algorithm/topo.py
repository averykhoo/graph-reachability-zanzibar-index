"""Private prototype (fast-algorithm, 2026-12-25): solve a recursive component by the strongly
connected parts of its KEY graph, in topological order, instead of clearing the whole region.

A part that is one key with no edge to itself is reconciled once, in place, and only when it was
scheduled or a key it reads changed. Only a part that really is a data cycle is cleared and iterated,
as the shipped solve does for the whole region. STAT counts what happened."""
from collections import Counter, deque
from zanzibar.graphindex import processor as P

STAT = Counter()
SAB = None          # sabotages: 'nocycle' every part treated as acyclic; 'reverse' readers before what they read; 'nodirty' a change is not passed on


def parts(adj):
    """Tarjan, iterative. Returns the strongly connected parts, readers LAST (sources first)."""
    index, low, on, stack, out, n = {}, {}, set(), [], [], 0
    for root in sorted(adj):
        if root in index:
            continue
        work = [(root, iter(adj[root]))]
        index[root] = low[root] = n; n += 1; stack.append(root); on.add(root)
        while work:
            v, it = work[-1]
            for w in it:
                if w not in index:
                    index[w] = low[w] = n; n += 1; stack.append(w); on.add(w)
                    work.append((w, iter(adj[w]))); break
                if w in on:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    comp = []
                    while True:
                        w = stack.pop(); on.discard(w); comp.append(w)
                        if w == v:
                            break
                    out.append(sorted(comp))
    return out[::-1]


def _solve_scc(self, sid, scheduled):
    members = set(self.compiled.sccs[sid])
    adj = {}
    queue = deque(sorted(scheduled))
    while queue:
        k = queue.popleft()
        if k in adj:
            continue
        if (k[0], k[1]) not in members:
            raise P.InvariantViolation(f'_solve_scc({sid}): key {k} is not a member of SCC {sorted(members)}')
        adj[k] = self._scc_dependents(k, sid)
        queue.extend(d for d in adj[k] if d not in adj)
    STAT['solves'] += 1; STAT['region'] += len(adj)
    dirty = set(scheduled)
    for comp in (parts(adj)[::-1] if SAB == 'reverse' else parts(adj)):
        if not dirty.intersection(comp):
            STAT['skipped'] += len(comp)
            continue
        if SAB == 'nocycle' or (len(comp) == 1 and comp[0] not in adj[comp[0]]):
            for k in comp:
                STAT['in_place'] += 1
                if self.reconcile(*k):
                    STAT['changed'] += 1
                    if SAB != 'nodirty':
                        dirty.update(adj[k])
            continue
        STAT['cyclic_keys'] += len(comp)
        inside = set(comp)
        for k in comp:
            self._clear_derived_key(k)
        node_rows = self.session.exec(P.select(P.func.count()).select_from(P.Node).where(P.Node.store_id == self.store_id)).one()
        cap, steps, pending, work = (len(comp) + 1) * (node_rows + 1), 0, set(comp), deque(comp)
        while work:
            k = work.popleft(); pending.discard(k); steps += 1
            if steps > cap:
                raise P.InvariantViolation(f'_solve_scc({sid}) did not converge within {cap} reconciles (region {comp})')
            if self.reconcile(*k):
                for d in self._scc_requeue(adj, k):
                    if d in inside and d not in pending:
                        pending.add(d); work.append(d)
        for k in comp:                      # cleared and rebuilt: tell every reader, changed or not
            dirty.update(adj[k])


def install():
    P.DeltaProcessor._solve_scc = _solve_scc
