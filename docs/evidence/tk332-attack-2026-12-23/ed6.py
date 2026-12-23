s=open('plant.py').read()
a=" 'and-stops-after-two':"
assert s.count(a)==1
s=s.replace(a,""" 'subtrahend-direct-grants-only': (E, "return ms.subtract(base, self._eval(expr.subtract, t, rel), self.ops,", "return ms.subtract(base, self._eval(expr.subtract, t, rel) if not isinstance(expr.subtract, Direct) else self._row((t, rel, self.s_type, self.s_pred), -7 if self.s_ord is None else self.s_ord), self.ops,"),
"""+a)
open('plant.py','w').write(s)
