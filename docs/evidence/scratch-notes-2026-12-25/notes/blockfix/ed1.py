def sub(f,a,b):
    s=open(f).read(); assert s.count(a)==1,(f,a[:60],s.count(a)); open(f,'w').write(s.replace(a,b))
sub('seam.py','''        """What flipped above ``after``, sent or not: blocks."""
        if after >= FAKE or after == self.wm0:
            k = after - FAKE + 1 if after >= FAKE else 0; return self.flips[k - self.spilt:] if k >= self.spilt else Spilt(self, k)
        old = [x for x in shipped(real, self.s, self.st, after) if self.first is None or x.id <= self.first]
        return [*map(told, old), *self.flips]
''','''        """What flipped above ``after``, sent or not: blocks.  ``after`` is a place in this call, or an outbox id.  The id is what a caller holds who wrote first and
        then opened a call for the cascade alone (``run_cascade(watermark)``, as ``Store`` does): then the answer is the rows of those writes AND everything this call flipped, spilt blocks too."""
        if after >= FAKE or after == self.wm0:
            k = after - FAKE + 1 if after >= FAKE else 0; return self.flips[k - self.spilt:] if k >= self.spilt else Spilt(self, k)
        if 'spiltlost' in SAB: return [*map(told, [x for x in shipped(real, self.s, self.st, after) if self.first is None or x.id <= self.first]), *self.flips]
        return Since(self, after)
''')
sub('seam.py','''def told(r, at=None): return Block(r.id if at is None else at, r''','''def told(r): return Block(r.id, r''')
sub('seam.py','''            by, seen = {}, {}
            for r in m.ex(self.Q, dict(st=m.st, after=after, top=min(5000, self.end - pos))).fetchall():
                after = r[0]
                if pos >= self.k: seen.setdefault(r[1], named(r[1], *r[4:7])); by.setdefault((r[2], r[3], *r[7:]), []).append(r[1])
                pos += 1
            for (o, act, *on), ss in by.items(): yield Block(self.last, act == 'ADDED', tuple(seen[s] for s in ss), (named(o, *on),))
        yield from self.tail
''','''            got = m.ex(self.Q, dict(st=m.st, after=after, top=min(5000, self.end - pos))).fetchall(); after = got[-1][0]; yield from self.blocks(got[max(0, self.k - pos):], self.last); pos += len(got)
        yield from self.tail
    @staticmethod
    def blocks(rows, at):
        by, seen = {}, {}
        for r in rows: seen.setdefault(r[1], named(r[1], *r[4:7])); by.setdefault((r[2], r[3], *r[7:]), []).append(r[1])
        for (o, act, *on), ss in by.items(): yield Block(at, act == 'ADDED', tuple(seen[s] for s in ss), (named(o, *on),))
class Since:
    """Everything above the outbox id ``after``: the rows sent before this call and the rows of its spilt blocks, both read from the table a stretch at a time, then the blocks still in memory.
    Too much is safe (a key evaluated again gives the same answer), too little is a wrong answer: an ``after`` taken in the middle of a call gets all blocks in memory."""
    def __init__(self, m, after): self.m, self.after, self.tail = m, after, m.flips[:]; self.upto = m.marks[-1][1] if m.marks else m.first
    def __iter__(self):
        m, after, last = self.m, self.after, FAKE + self.m.spilt - 1 if self.m.spilt else None
        while self.upto is None or after < self.upto:
            got = [r for r in m.ex(Spilt.Q, dict(st=m.st, after=after, top=5000)).fetchall() if self.upto is None or r[0] <= self.upto]
            if got: after = got[-1][0]; yield from Spilt.blocks(got, after if last is None else last)
            if len(got) < 5000: break
        yield from self.tail
''')
sub('glue.py','''        blocks = P.outbox_rows(self.session, self.store_id, start); todo = None
        if m.spilt or m.flips or blocks:
            last = max((b.id for b in blocks), default=start); start = last
        todo = mapping''','''        blocks = list(P.outbox_rows(self.session, self.store_id, start)); start = max((b.id for b in blocks), default=start); todo = mapping''')
