import re
from collections import Counter
R=re.compile(r'^\S+ \S+ \S+ \[[^\]]+\] "(\S+) (\S+) [^"]*" (\d{3}) \S+')
def top_paths(lines, status_prefix="5", n=3):
    c=Counter()
    for l in lines:
        m=R.match(l)
        if m and m.group(3).startswith(status_prefix): c[m.group(2).split("?")[0]]+=1
    return sorted(c.items(), key=lambda x:(-x[1],x[0]))[:n]
