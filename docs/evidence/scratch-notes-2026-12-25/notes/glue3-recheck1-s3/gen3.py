"""my generator under the names the older harness scripts use"""
import g
schema = g.make; pool = g.universe; batch = g.ops; grid = g.grid
def first(r, pl):
    p = r.choice((.08, .15, .25)); return [('add', t) for t in pl if r.random() < p]
