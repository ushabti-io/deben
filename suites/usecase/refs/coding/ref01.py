import re
def parse_duration(s):
    if not s or not s.strip(): raise ValueError(s)
    order="dhms"; mult={"d":86400,"h":3600,"m":60,"s":1}; pos=0; last=-1; total=0; t=s.strip()
    for m in re.finditer(r"\s*(\d+)([a-z])\s*", t):
        if m.start()!=pos: raise ValueError(s)
        u=m.group(2)
        if u not in order or order.index(u)<=last: raise ValueError(s)
        last=order.index(u); total+=int(m.group(1))*mult[u]; pos=m.end()
    if pos!=len(t) or last<0: raise ValueError(s)
    return total
