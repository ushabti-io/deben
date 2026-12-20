import re
def _v(s):
    if not re.fullmatch(r"\d+\.\d+\.\d+", s): raise ValueError(s)
    return tuple(map(int,s.split(".")))
def satisfies(version, spec):
    v=_v(version); parts=spec.split()
    if not parts: raise ValueError(spec)
    for c in parts:
        m=re.fullmatch(r"(>=|<=|>|<|\^|~)?(.+)", c); op,rest=m.group(1),m.group(2); r=_v(rest)
        if op is None: ok=v==r
        elif op==">=": ok=v>=r
        elif op=="<=": ok=v<=r
        elif op==">": ok=v>r
        elif op=="<": ok=v<r
        elif op=="^": hi=(r[0]+1,0,0) if r[0]>0 else (0,r[1]+1,0); ok=r<=v<hi
        else: ok=r<=v<(r[0],r[1]+1,0)
        if not ok: return False
    return True
