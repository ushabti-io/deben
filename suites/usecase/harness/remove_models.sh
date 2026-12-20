#!/bin/zsh
# Approved 2026-11-08: remove the "Remove" rows of analysis/disk_plan.csv plus the Muse GGUF.
# Usage: remove_models.sh check | delete
H=$HOME
PATHS=(
 "$H/.lmstudio/models/lmstudio-community/Qwen3.6-35B-A3B-MLX-8bit"
 "$H/.cache/huggingface/hub/models--unsloth--Qwen3.6-35B-A3B-MTP-GGUF"
 "$H/.lmstudio/models/unsloth/Qwen3.6-35B-A3B-MTP-GGUF"
 "/Users/Shared/huggingface/hub/models--lmstudio-community--Qwen3.8-27B-MLX-8bit"
 "$H/.lmstudio/models/lmstudio-community/Qwen3.8-27B-GGUF"
 "$H/.cache/huggingface/hub/models--unsloth--Qwen3.8-27B-GGUF"
 "$H/.lmstudio/models/unsloth/Qwen3.8-27B-GGUF"
 "/Users/Shared/huggingface/hub/models--Jundot--Qwen3.8-27B-oQ4e-mtp"
 "$H/.cache/huggingface/hub/models--incoai--Qwen3.8-27B-DFlash2-GGUF"
 "/Users/Shared/huggingface/hub/models--mlx-community--gemma-4-26b-a4b-it-8bit"
 "/Users/Shared/huggingface/hub/models--z-lab--gemma-4-26B-A4B-it-DFlash"
 "/Users/Shared/huggingface/hub/models--Jundot--gemma-4-31B-it-oQ4e-mtp"
 "$H/.cache/huggingface/hub/models--unsloth--gemma-4-31B-it-GGUF"
 "/Users/Shared/huggingface/hub/models--RedHatAI--gemma-4-31B-it-speculator.dflash2"
 "$H/.lmstudio/models/lmstudio-community/Qwen3-Coder-Next-MLX-4bit"
 "$H/.lmstudio/models/unsloth/Qwen3-Coder-Next-GGUF"
 "$H/.lmstudio/models/lmstudio-community/Qwen3-Next-80B-A3B-Instruct-MLX-4bit"
 "$H/.lmstudio/models/lmstudio-community/Qwen3.5-0.8B-GGUF"
 "$H/.lmstudio/models/mlx-community/Qwen3.5-0.8B-MLX-4bit"
 "$H/.lmstudio/models/mlx-community/Qwen3.5-0.8B-draft-4bit"
 "$H/.cache/huggingface/hub/models--meta-models--Muse-Glimmer-30B-GGUF"
)
KEEP=(
 "$H/.cache/huggingface/hub/models--unsloth--Qwen3.6-35B-A3B-GGUF"
 "$H/.cache/huggingface/hub/models--incoai--Qwen3.6-35B-A3B-DFlash2"
 "/Users/Shared/huggingface/hub/models--lmstudio-community--Qwen3.8-27B-MLX-4bit"
 "/Users/Shared/huggingface/hub/models--incoai--Qwen3.8-27B-DFlash2"
 "/Users/Shared/huggingface/hub/models--mlx-community--Muse-Glimmer-30B-4bit"
 "/Users/Shared/huggingface/hub/models--incoai--Muse-Glimmer-30B-DFlash2"
 "$H/.cache/huggingface/hub/models--unsloth--Qwen3.5-4B-MTP-GGUF"
)
if [[ $1 == check ]]; then
  for p in $PATHS; do [[ -e $p ]] && echo "OK   $p" || echo "GONE $p"; done
  echo "--- files open by any process under removal paths:"
  lsof -n 2>/dev/null | grep -F -f <(printf '%s\n' $PATHS) | awk '{print $1,$2,$NF}' | sort -u | head
  echo "--- symlinks under removal paths that resolve into a KEEP folder:"
  for p in $PATHS; do find "$p" -type l 2>/dev/null | while read l; do r=$(realpath "$l" 2>/dev/null); for k in $KEEP; do [[ $r == $k* ]] && echo "$l -> $r"; done; done; done
  echo "--- end"
elif [[ $1 == delete ]]; then
  for p in $PATHS; do [[ -e $p ]] && { rm -rf -- "$p" && echo "removed $p" || echo "FAILED $p"; }; done
  for k in $KEEP; do [[ -e $k ]] || echo "WARNING keep folder missing: $k"; done
fi
