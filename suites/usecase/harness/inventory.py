"""Disk inventory: unique real bytes per model folder (follows HF snapshot/blob symlinks once; dedups by inode)."""
import glob, os, sys
H = os.path.expanduser("~")
roots = glob.glob(f"{H}/.lmstudio/models/*/*") + glob.glob(f"{H}/.cache/huggingface/hub/models--*") + glob.glob("/Users/Shared/huggingface/hub/models--*")
seen = set(); rows = []
for r in roots:
    base = os.path.join(r, "snapshots") if os.path.isdir(os.path.join(r, "snapshots")) else r
    tot = 0; files = []
    for dp, dn, fn in os.walk(base, followlinks=False):
        for f in fn:
            p = os.path.realpath(os.path.join(dp, f))
            try: st = os.stat(p)
            except OSError: continue
            k = (st.st_dev, st.st_ino)
            if k in seen: continue
            seen.add(k); tot += st.st_blocks * 512; files.append(f)
    if tot > 50e6: rows.append((tot / 2**30, r.replace(H, "~"), ";".join(sorted(x for x in files if x.endswith((".gguf", ".safetensors")) and "-000" not in x or x.endswith("00001-of-00002.gguf"))[:6])))
rows.sort(reverse=True)
for g, r, f in rows: print(f"{g:7.1f}\t{r}\t{f}")
print(f"{sum(g for g,_,_ in rows):7.1f}\tTOTAL")
