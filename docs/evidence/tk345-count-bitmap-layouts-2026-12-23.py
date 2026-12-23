"""Layouts for a per-entity COUNT held in roaring bitmaps: size, bulk +1 time, correctness.

Liveness: FROZEN (a dated measurement; in memory only, synthetic data, no database).
Run: python docs/evidence/tk345-count-bitmap-layouts-2026-12-23.py
  interleaved  one bitmap, position = entity * 32 + bit   (all the bits of an entity together)
  sliced       one bitmap, position = bit << 27 | entity  (bit first, then entity)
  exist+extra  "count > 0" as its own bitmap, then count - 1 sliced
"""
import random
import time
from collections import Counter

from pyroaring import BitMap

N = 1_000_000


def size(bitmaps):
    total = 0
    for b in bitmaps:
        b = BitMap(b)
        b.run_optimize()
        total += len(b.serialize())
    return total


def bits(counts, sub=0):
    out = [[] for _ in range(32)]
    for e, c in counts.items():
        c -= sub
        i = 0
        while c:
            if c & 1:
                out[i].append(e)
            c >>= 1
            i += 1
    while out and not out[-1]:
        out.pop()
    return out


def inc(slices, ids, i=0):
    while ids:
        while len(slices) <= i:
            slices.append(BitMap())
        ids, slices[i] = slices[i] & ids, slices[i] ^ ids
        i += 1


def dec(slices, ids):
    i = 0
    while ids:
        ids, slices[i] = ids - slices[i], slices[i] ^ ids
        i += 1


def value(slices, e):
    return sum(1 << i for i, b in enumerate(slices) if e in b)


class ExistExtra:
    def __init__(self):
        self.e, self.x = BitMap(), []

    def add(self, ids):
        inc(self.x, ids & self.e)
        self.e = self.e | ids

    def remove(self, ids):
        more = ids & BitMap.union(BitMap(), *self.x)
        dec(self.x, more)
        self.e = self.e - (ids - more)

    def count(self, e):
        return (1 + value(self.x, e)) if e in self.e else 0


def check(seed=1, steps=2000, n=2000):
    r, c, m, hist = random.Random(seed), ExistExtra(), Counter(), []
    for step in range(steps):
        if hist and r.random() < .45:
            a = hist.pop(r.randrange(len(hist)))
            c.remove(a)
            m.subtract(a)
            m = +m
        else:
            a = BitMap(r.sample(range(n), r.randint(1, 300)))
            c.add(a)
            hist.append(a)
            m.update(a)
        if step % 50 == 0:
            assert set(c.e) == set(m) and all(c.count(i) == m[i] for i in range(n)), step
    return max(m.values())


def worlds():
    r = random.Random(7)
    mostly1 = lambda: r.choices([1, 2, 3, r.randint(4, 40)], [85, 9, 4, 2])[0]
    blocks = [b for b in range(0, N, 2000) if r.random() < .3]
    grouped = [e for b in blocks for e in range(b, b + 2000) if r.random() < .995]
    scattered = r.sample(range(N), len(grouped))
    per_block = {b: mostly1() for b in blocks}
    yield 'ids grouped by project, count per project', {e: per_block[e // 2000 * 2000] for e in grouped}
    yield 'ids grouped by project, counts vary', {e: mostly1() for e in grouped}
    yield 'ids scattered, counts vary', {e: mostly1() for e in scattered}
    yield 'ids scattered, counts 1..1000', {e: r.randint(1, 1000) for e in scattered}


print('exist+extra equals a plain counter over 2,000 random steps; largest count', check())
for name, m in worlds():
    s, x = bits(m), bits(m, 1)
    inter = [e * 32 + i for e, c in m.items() for i in range(32) if c >> i & 1]
    one = [(i << 27) | e for i, b in enumerate(s) for e in b]
    print(f'\n{name}: {len(m):,} entities')
    print(f'  KB  interleaved {size([inter]) / 1e3:8.1f}   sliced {size([one]) / 1e3:8.1f}   '
          f'exist+extra {size([list(m), *x]) / 1e3:8.1f}   (plain 4-byte id + 4-byte count {len(m) * 8 / 1e3:.0f})')
    ids = BitMap(random.Random(3).sample(range(N), N // 10))
    t1, t2 = [], []
    for _ in range(15):
        sl = [BitMap(b) for b in s]
        t = time.perf_counter()
        inc(sl, ids)
        t1.append(time.perf_counter() - t)
        c = ExistExtra()
        c.e, c.x = BitMap(list(m)), [BitMap(b) for b in x]
        t = time.perf_counter()
        c.add(ids)
        t2.append(time.perf_counter() - t)
    exist = [BitMap(b) for b in s]
    t = time.perf_counter()
    for _ in range(50):
        BitMap.union(*exist)
    u = (time.perf_counter() - t) / 50
    print(f'  ms  +1 to 100k ids: sliced {min(t1) * 1e3:.2f}, exist+extra {min(t2) * 1e3:.2f}; '
          f'"who has any": sliced {u * 1e3:.3f}, exist+extra 0 (stored)')
