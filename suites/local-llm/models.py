"""Curated manifest of text LLMs on this Mac and the engines that apply to each."""
import glob, os
H = os.path.expanduser("~")
HF = f"{H}/.cache/huggingface/hub"
# The maintainer's shell sets HF_HOME=/Users/Shared/huggingface, so `hf download` lands there; search both caches
HF_CACHES = [HF]   # /Users/Shared/huggingface was merged into ~/.cache on 2026-11-08
LMS = f"{H}/.lmstudio/models"

def hfdir(repo):
    """Snapshot directory of a downloaded HF repo (MLX models, safetensors drafts), or None."""
    hits = sorted(h for c in HF_CACHES for h in glob.glob(f"{c}/models--{repo.replace('/', '--')}/snapshots/*/config.json"))
    return os.path.dirname(hits[-1]) if hits else None

def hf(repo, fname):
    hits = [h for c in HF_CACHES for h in glob.glob(f"{c}/models--{repo.replace('/', '--')}/snapshots/*/{fname}")]
    return hits[0] if hits else None

# id, family, params, quant, format, path, hf_repo (for Splash/oMLX naming)
MODELS = [
    # --- GGUF ---
    ("qwen3.6-35b-a3b:UD-Q4_K_M", "Qwen3.6-35B-A3B (MoE)", "35B/3B act", "UD-Q4_K_M", "gguf", hf("unsloth/Qwen3.6-35B-A3B-GGUF", "Qwen3.6-35B-A3B-UD-Q4_K_M.gguf"), "unsloth/Qwen3.6-35B-A3B-GGUF"),
    ("qwen3.6-35b-a3b-mtp:UD-Q4_K_XL", "Qwen3.6-35B-A3B (MoE)", "35B/3B act", "UD-Q4_K_XL", "gguf", f"{LMS}/unsloth/Qwen3.6-35B-A3B-MTP-GGUF/Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf", "unsloth/Qwen3.6-35B-A3B-MTP-GGUF"),
    ("qwen3.6-35b-a3b-mtp:UD-Q8_K_XL", "Qwen3.6-35B-A3B (MoE)", "35B/3B act", "UD-Q8_K_XL", "gguf", hf("unsloth/Qwen3.6-35B-A3B-MTP-GGUF", "Qwen3.6-35B-A3B-UD-Q8_K_XL.gguf"), "unsloth/Qwen3.6-35B-A3B-MTP-GGUF"),
    ("qwen3.8-27b:Q8_0", "Qwen3.8-27B (dense)", "27B", "Q8_0", "gguf", f"{LMS}/lmstudio-community/Qwen3.8-27B-GGUF/Qwen3.8-27B-Q8_0.gguf", "lmstudio-community/Qwen3.8-27B-GGUF"),
    ("qwen3.8-27b:UD-Q4_K_XL", "Qwen3.8-27B (dense)", "27B", "UD-Q4_K_XL", "gguf", f"{LMS}/unsloth/Qwen3.8-27B-GGUF/Qwen3.8-27B-UD-Q4_K_XL.gguf", "unsloth/Qwen3.8-27B-GGUF"),
    ("qwen3-coder-next:UD-Q4_K_XL", "Qwen3-Coder-Next (MoE)", "80B/3B act", "UD-Q4_K_XL", "gguf", f"{LMS}/unsloth/Qwen3-Coder-Next-GGUF/Qwen3-Coder-Next-UD-Q4_K_XL.gguf", "unsloth/Qwen3-Coder-Next-GGUF"),
    ("sieve-31b-v3:Q4_K_M", "Sieve-31B-v3 (dense)", "31B", "Q4_K_M", "gguf", f"{LMS}/mradermacher/Sieve-31B-v3-GGUF/Sieve-31B-v3.Q4_K_M.gguf", "mradermacher/Sieve-31B-v3-GGUF"),
    ("knowline-31b:Q4_K_S", "KnowLine-31B-Gen1 (dense)", "31B", "Q4_K_S", "gguf", f"{LMS}/mradermacher/KnowLine-31B-Gen1-GGUF/KnowLine-31B-Gen1.Q4_K_S.gguf", "mradermacher/KnowLine-31B-Gen1-GGUF"),
    ("knowline-31b:Q8_0", "KnowLine-31B-Gen1 (dense)", "31B", "Q8_0", "gguf", hf("mradermacher/KnowLine-31B-Gen1-GGUF", "KnowLine-31B-Gen1.Q8_0.gguf"), "mradermacher/KnowLine-31B-Gen1-GGUF"),
    ("kev-9b:Q8_0", "Kev-9B (dense)", "9B", "Q8_0", "gguf", hf("ggml-org/Kev-9B-GGUF", "Kev-9B-Q8_0.gguf"), "ggml-org/Kev-9B-GGUF"),
    # added 2026-11-10: decision-model GGUFs from ggml-org (llama-server serves /v1/systemone natively for these);
    # skipped until on disk. Download: hf download ggml-org/<repo> <file>
    ("kev-4b:Q8_0", "Kev-4B (dense)", "4B", "Q8_0", "gguf", hf("ggml-org/Kev-4B-GGUF", "Kev-4B-Q8_0.gguf"), "ggml-org/Kev-4B-GGUF"),
    ("nimble-9b-v3:Q8_0", "Bespoke-Nimble-9B-v3 (dense)", "9B", "Q8_0", "gguf", hf("ggml-org/Bespoke-Nimble-9B-v3-GGUF", "Bespoke-Nimble-9B-v3-Q8_0.gguf"), "ggml-org/Bespoke-Nimble-9B-v3-GGUF"),
    ("clef:Q4_K_M", "Clef (dense)", "27B", "Q4_K_M", "gguf", hf("ggml-org/Clef-GGUF", "Clef-Q4_K_M.gguf"), "ggml-org/Clef-GGUF"),
    ("laya:Q8_0", "Laya (ModernBERT encoder)", "421M", "Q8_0", "gguf", hf("ggml-org/Laya-GGUF", "Laya-Q8_0.gguf"), "ggml-org/Laya-GGUF"),
    ("minimax-h3-pruned:UD-Q3_K_XL", "MiniMax-H3 pruned", "?", "UD-Q3_K_XL", "gguf", hf("unsloth/MiniMax-H3-GGUF", "minimax_h3_fl2va_pruned-UD-Q3_K_XL.gguf"), "unsloth/MiniMax-H3-GGUF"),
    ("qwen3vl-32b-minimax-h3:Q4_K_M", "Qwen3-VL-32B MiniMax-H3", "32B", "Q4_K_M", "gguf", hf("unsloth/MiniMax-H3-GGUF", "qwen3vl_32b_minimax_h3-Q4_K_M.gguf"), "unsloth/MiniMax-H3-GGUF"),
    ("qwen3.5-4b-mtp:UD-Q4_K_XL", "Qwen3.5-4B (dense)", "4B", "UD-Q4_K_XL", "gguf", hf("unsloth/Qwen3.5-4B-MTP-GGUF", "Qwen3.5-4B-UD-Q4_K_XL.gguf"), "unsloth/Qwen3.5-4B-MTP-GGUF"),
    ("qwen2.5-coder-3b:Q8_0", "Qwen2.5-Coder-3B (dense)", "3B", "Q8_0", "gguf", f"{LMS}/unsloth/Qwen2.5-Coder-3B-Instruct-GGUF/Qwen2.5-Coder-3B-Instruct-Q8_0.gguf", "unsloth/Qwen2.5-Coder-3B-Instruct-GGUF"),
    ("qwen2.5-coder-1.5b:Q8_0", "Qwen2.5-Coder-1.5B (dense)", "1.5B", "Q8_0", "gguf", f"{LMS}/unsloth/Qwen2.5-Coder-1.5B-Instruct-GGUF/Qwen2.5-Coder-1.5B-Instruct-Q8_0.gguf", "unsloth/Qwen2.5-Coder-1.5B-Instruct-GGUF"),
    ("qwen3.5-0.8b:Q4_K_M", "Qwen3.5-0.8B (dense)", "0.8B", "Q4_K_M", "gguf", f"{LMS}/lmstudio-community/Qwen3.5-0.8B-GGUF/Qwen3.5-0.8B-Q4_K_M.gguf", "lmstudio-community/Qwen3.5-0.8B-GGUF"),
    # --- added 2026-11-06 11:15 ---
    ("gemma-4-31b-it:UD-Q6_K_XL", "Gemma 4 31B it (dense)", "31B", "UD-Q6_K_XL", "gguf", hf("unsloth/gemma-4-31B-it-GGUF", "gemma-4-31B-it-UD-Q6_K_XL.gguf"), "unsloth/gemma-4-31B-it-GGUF"),
    ("muse-glimmer-30b:Q4_K_XL", "Muse Glimmer 30B", "30B", "KQuant-Dynamic-Q4_K_XL", "gguf", hf("meta-models/Muse-Glimmer-30B-GGUF", "Muse-Glimmer-30B-KQuant-Dynamic-Q4_K_XL.gguf"), "meta-models/Muse-Glimmer-30B-GGUF"),
    ("qwen3.8-27b:UD-Q8_K_XL", "Qwen3.8-27B (dense)", "27B", "UD-Q8_K_XL", "gguf", hf("unsloth/Qwen3.8-27B-GGUF", "Qwen3.8-27B-UD-Q8_K_XL.gguf"), "unsloth/Qwen3.8-27B-GGUF"),
    # --- MLX ---
    # added 2026-11-06 13:20 for oMLX MTP/DFlash (download pending); skipped until on disk
    ("gemma-4-31b-it:oQ4e-mtp", "Gemma 4 31B it (dense)", "31B", "oQ4e + MTP head", "mlx", hfdir("Jundot/gemma-4-31B-it-oQ4e-mtp"), "Jundot/gemma-4-31B-it-oQ4e-mtp"),
    ("gemma-4-26b-a4b-it:mlx-8bit", "Gemma 4 26B-A4B it (MoE)", "26B/4B act", "MLX 8bit", "mlx", hfdir("mlx-community/gemma-4-26b-a4b-it-8bit"), "mlx-community/gemma-4-26b-a4b-it-8bit"),
    ("muse-glimmer-30b:mlx-4bit", "Muse Glimmer 30B", "30B", "MLX 4bit", "mlx", hfdir("mlx-community/Muse-Glimmer-30B-4bit"), "mlx-community/Muse-Glimmer-30B-4bit"),
    # added 2026-11-06 15:00: Qwen3.8-27B builds for mlx-lm / oMLX / Splash (requested)
    ("qwen3.8-27b:mlx-8bit", "Qwen3.8-27B (dense)", "27B", "MLX 8bit", "mlx", hfdir("lmstudio-community/Qwen3.8-27B-MLX-8bit"), "lmstudio-community/Qwen3.8-27B-MLX-8bit"),
    ("qwen3.8-27b:mlx-4bit", "Qwen3.8-27B (dense)", "27B", "MLX 4bit", "mlx", hfdir("lmstudio-community/Qwen3.8-27B-MLX-4bit"), "lmstudio-community/Qwen3.8-27B-MLX-4bit"),
    ("qwen3.8-27b:oQ4e-mtp", "Qwen3.8-27B (dense)", "27B", "oQ4e + MTP head", "mlx", hfdir("Jundot/Qwen3.8-27B-oQ4e-mtp"), "Jundot/Qwen3.8-27B-oQ4e-mtp"),
    ("qwen3.6-35b-a3b:mlx-8bit", "Qwen3.6-35B-A3B (MoE)", "35B/3B act", "MLX 8bit", "mlx", f"{LMS}/lmstudio-community/Qwen3.6-35B-A3B-MLX-8bit", "lmstudio-community/Qwen3.6-35B-A3B-MLX-8bit"),
    ("qwen3-coder-next:mlx-4bit", "Qwen3-Coder-Next (MoE)", "80B/3B act", "MLX 4bit", "mlx", f"{LMS}/lmstudio-community/Qwen3-Coder-Next-MLX-4bit", "lmstudio-community/Qwen3-Coder-Next-MLX-4bit"),
    ("qwen3-next-80b-a3b:mlx-4bit", "Qwen3-Next-80B-A3B (MoE)", "80B/3B act", "MLX 4bit", "mlx", f"{LMS}/lmstudio-community/Qwen3-Next-80B-A3B-Instruct-MLX-4bit", "lmstudio-community/Qwen3-Next-80B-A3B-Instruct-MLX-4bit"),
    ("qwen3.5-0.8b:mlx-4bit", "Qwen3.5-0.8B (dense)", "0.8B", "MLX 4bit", "mlx", f"{LMS}/mlx-community/Qwen3.5-0.8B-MLX-4bit", "mlx-community/Qwen3.5-0.8B-MLX-4bit"),
]
# Separate speculative-decoding draft files shipped with a model: model id -> (llama.cpp spec type, draft gguf)
SPEC_DRAFTS = {
    "gemma-4-31b-it:UD-Q6_K_XL": ("draft-mtp", hf("unsloth/gemma-4-31B-it-GGUF", "mtp-gemma-4-31B-it.gguf")),
    "qwen3.8-27b:Q8_0": ("draft-dflash", hf("incoai/Qwen3.8-27B-DFlash2-GGUF", "Qwen3.8-27B-DFlash2-BF16.gguf")),
    "qwen3.8-27b:UD-Q4_K_XL": ("draft-dflash", hf("incoai/Qwen3.8-27B-DFlash2-GGUF", "Qwen3.8-27B-DFlash2-BF16.gguf")),
    "qwen3.8-27b:UD-Q8_K_XL": ("draft-dflash", hf("incoai/Qwen3.8-27B-DFlash2-GGUF", "Qwen3.8-27B-DFlash2-BF16.gguf")),
    "muse-glimmer-30b:Q4_K_XL": ("draft-dflash", hf("meta-models/Muse-Glimmer-30B-GGUF", "dflash-Muse-Glimmer-30B-Q4_K_M.gguf")),
}
# oMLX dflash_draft_model per model (without it oMLX only looks for a dflash/ folder inside the model)
_q36 = hfdir("incoai/Qwen3.6-35B-A3B-DFlash2")
OMLX_DFLASH = {
    "qwen3.6-35b-a3b:UD-Q4_K_M": _q36, "qwen3.6-35b-a3b-mtp:UD-Q4_K_XL": _q36, "qwen3.6-35b-a3b-mtp:UD-Q8_K_XL": _q36, "qwen3.6-35b-a3b:mlx-8bit": _q36,
    "gemma-4-31b-it:oQ4e-mtp": hfdir("RedHatAI/gemma-4-31B-it-speculator.dflash2"),
    "gemma-4-26b-a4b-it:mlx-8bit": hfdir("z-lab/gemma-4-26B-A4B-it-DFlash"),
    "muse-glimmer-30b:mlx-4bit": hfdir("incoai/Muse-Glimmer-30B-DFlash2"),
    "qwen3.8-27b:mlx-8bit": hfdir("incoai/Qwen3.8-27B-DFlash2"),
    "qwen3.8-27b:mlx-4bit": hfdir("incoai/Qwen3.8-27B-DFlash2"),
    "qwen3.8-27b:oQ4e-mtp": hfdir("incoai/Qwen3.8-27B-DFlash2"),
}
QWEN38_DRAFT_ST = hfdir("incoai/Qwen3.8-27B-DFlash2")   # safetensors draft, the one Splash resolves by name
QWEN38_DRAFT = glob.glob(f"{HF}/models--incoai--Qwen3.8-27B-DFlash2-GGUF/snapshots/*")   # downloaded 2026-11-06 12:04
QWEN36_DRAFT = glob.glob(f"{HF}/models--incoai--Qwen3.6-35B-A3B-DFlash2/snapshots/*")

def engines_for(fmt):
    return ["llama.cpp", "omlx", "splash"] if fmt == "gguf" else ["mlx-lm", "omlx", "splash"]

if __name__ == "__main__":
    for m in MODELS:
        ok = m[5] and os.path.exists(m[5])
        print(("OK " if ok else "MISSING ") + m[0], m[5])
    print("draft:", QWEN36_DRAFT)
