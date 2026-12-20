#!/bin/zsh
# Move /Users/Shared/huggingface into ~/.cache/huggingface (same APFS volume: renames, no copying).
setopt nullglob
SRC=/Users/Shared/huggingface; DST=$HOME/.cache/huggingface
echo "== hub"
for d in $SRC/hub/* $SRC/hub/.[!.]*; do
  b=${d:t}
  if [[ -e $DST/hub/$b ]]; then echo "SKIP (already in ~/.cache) $b"; else mv -- "$d" "$DST/hub/$b" && echo "moved $b"; fi
done
echo "== login token files"
for f in token stored_tokens; do
  [[ -e $SRC/$f && ! -e $DST/$f ]] && mv -- "$SRC/$f" "$DST/$f" && echo "moved $f"
done
echo "== ~/.zshenv"
cp ~/.zshenv ~/.zshenv.bak-2026-11-08
sed -i '' 's|^export HF_HOME="\$SHARED/huggingface"|export HF_HOME="$HOME/.cache/huggingface"   # was $SHARED/huggingface until 2026-11-08|' ~/.zshenv
grep -n HF_HOME ~/.zshenv
echo "== left in $SRC"
ls -la $SRC $SRC/hub
