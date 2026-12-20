def merge_ranges(ranges):
    rs=[]
    for a,b in ranges:
        if a>b: raise ValueError((a,b))
        if a<b: rs.append((a,b))
    rs.sort(); out=[]
    for a,b in rs:
        if out and a<=out[-1][1]: out[-1]=(out[-1][0],max(out[-1][1],b))
        else: out.append((a,b))
    return out
