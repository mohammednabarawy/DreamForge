"""Local inventory helpers for DreamForge CLI wrappers.

This module intentionally avoids importing DreamForge internals so listing models,
styles, presets, and system fonts stays fast and does not load GPU libraries.
"""

import argparse
import csv
import json
import os
from functools import lru_cache
from pathlib import Path


from _paths import BACKEND_ROOT, MODELS_ROOT, PROJECT_ROOT, extend_sys_path

extend_sys_path()

MODEL_EXTENSIONS = {".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".gguf", ".svdq", ".nunchaku"}
FONT_EXTENSIONS = {".ttf", ".otf", ".ttc"}

MODEL_CATEGORIES = {
    "checkpoints": "checkpoints",
    "diffusion_models": "diffusion_models",
    "unet": "unet",
    "loras": "loras",
    "vae": "vae",
    "controlnet": "controlnet",
    "upscale_models": "upscale_models",
    "clip": "clip",
    "text_encoders": "text_encoders",
    "clip_vision": "clip_vision",
    "embeddings": "embeddings",
    "inpaint": "inpaint",
    "ipadapter": "ipadapter",
}

GENERATION_MODEL_CATEGORIES = ("checkpoints", "diffusion_models", "unet")

FONT_STYLE_ALIASES = {
    "default": ["arial", "segoeui", "tahoma"],
    "naskh": ["dtnaskh0", "dtnaskh1", "dtnaskh2", "arabtype", "arial"],
    "arabic": ["arabtype", "arabsq", "dtnaskh0", "arial"],
    "modern": ["cairo", "tajawal", "almarai", "segoe ui", "segoeui", "tahoma"],
    "heavy": ["impact", "arialbd", "tahomabd", "cairo-bold", "tajawal-bold", "segoeuib"],
    "traditional": ["andalus", "aldhabi", "trado", "tradbdo", "majalla", "arabtype"],
}

LIKELY_ARABIC_FONT_HINTS = (
    "arab",
    "naskh",
    "kufi",
    "urdu",
    "persian",
    "amiri",
    "scheherazade",
    "tahoma",
    "arial",
    "segoe",
    "trado",
    "andalus",
    "aldhabi",
    "majalla",
    "cairo",
    "tajawal",
    "almarai",
)


def detect_model_family(name: str, size_mb: float = 0, category: str | None = None) -> str | None:
    text = name.lower()
    if "kontext" in text:
        return "kontext"
    if "qwen" in text:
        return "qwen"
    if "hidream" in text:
        return "hidream"
    if "flux" in text or "schnell" in text or "nunchaku" in text:
        return "flux"
    if "sd3" in text or "sd3.5" in text:
        return "sd3"
    if "sdxl" in text or "sd_xl" in text or "sd-xl" in text:
        return "sdxl"
    if "sd15" in text or "sd_15" in text or "v1-5" in text or "v1.5" in text or "sd1.5" in text:
        return "sd15"

    if category in ("checkpoints", "diffusion_models", "unet"):
        if size_mb >= 10000:
            return "flux"
        if size_mb >= 2500 and "refiner" not in text and "inpaint" not in text:
            return "sdxl"
        if 1500 <= size_mb < 2500 and "refiner" not in text:
            return "sd15"

    return None


def _file_info(path, root, category=None):
    stat = path.stat()
    rel = path.relative_to(root).as_posix()
    size_mb = round(stat.st_size / (1024 * 1024), 2)
    return {
        "name": path.name,
        "stem": path.stem,
        "relative_path": rel,
        "path": str(path),
        "size_mb": size_mb,
        "family": detect_model_family(path.name, size_mb, category),
        "category": category,
    }


def _scan_files(root, extensions, category=None):
    if not root.exists():
        return []
    results = []
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in extensions:
            results.append(_file_info(path, root, category=category))
    return sorted(results, key=lambda item: item["relative_path"].lower())


def list_model_inventory():
    return _list_model_inventory_cached()


def clear_model_inventory_cache() -> None:
    """Drop cached inventory (tests or after model folder changes)."""
    _list_model_inventory_cached.cache_clear()


@lru_cache(maxsize=1)
def _list_model_inventory_cached():
    categories = {}
    for label, folder in MODEL_CATEGORIES.items():
        categories[label] = _scan_files(MODELS_ROOT / folder, MODEL_EXTENSIONS, category=label)

    presets = []
    presets_root = BACKEND_ROOT / "presets"
    if presets_root.exists():
        presets = sorted(path.stem for path in presets_root.glob("*") if path.is_file() and path.suffix.lower() in {".json", ".png"})

    styles = _list_style_recipe_ids()

    return {
        "models_root": str(MODELS_ROOT),
        "categories": categories,
        "presets": presets,
        "styles": styles,
    }


def _list_style_recipe_ids() -> list[str]:
    from dreamforge_style_recipes import STYLE_RECIPES

    return sorted(STYLE_RECIPES.keys(), key=str.lower)


def list_system_fonts(font_filter=None):
    font_roots = []
    windir = os.environ.get("WINDIR", r"C:\Windows")
    font_roots.append(Path(windir) / "Fonts")
    local_fonts = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"
    font_roots.append(local_fonts)

    seen = set()
    fonts = []
    for root in font_roots:
        if not root.exists():
            continue
        for path in root.iterdir():
            if not path.is_file() or path.suffix.lower() not in FONT_EXTENSIONS:
                continue
            key = str(path).lower()
            if key in seen:
                continue
            seen.add(key)
            alias = path.stem.lower()
            item = {
                "alias": alias,
                "name": path.name,
                "path": str(path),
                "extension": path.suffix.lower(),
                "likely_arabic": any(hint in alias for hint in LIKELY_ARABIC_FONT_HINTS),
            }
            fonts.append(item)

    fonts = sorted(fonts, key=lambda item: (not item["likely_arabic"], item["alias"]))
    if font_filter:
        f = font_filter.lower()
        fonts = [
            item for item in fonts
            if f in item["alias"] or f in item["name"].lower() or f in item["path"].lower()
        ]
    return fonts


def resolve_font_identifier(identifier):
    """Resolve a font path or exposed alias/stem to an installed font path."""
    if not identifier:
        return None
    expanded = os.path.expandvars(os.path.expanduser(identifier))
    if os.path.exists(expanded):
        return expanded

    normalized = identifier.lower().strip()
    normalized_stem = Path(normalized).stem
    for font in list_system_fonts():
        candidates = {
            font["alias"],
            font["name"].lower(),
            Path(font["name"]).stem.lower(),
        }
        if normalized in candidates or normalized_stem in candidates:
            return font["path"]
    return identifier


def resolve_model_name(category, model_name, inventory=None):
    """Resolve a model filename/stem/relative path inside an inventory category."""
    if not model_name:
        return None
    if not isinstance(model_name, str):
        model_name = str(model_name)
    if inventory is None:
        inventory = list_model_inventory()
    models = inventory["categories"].get(category, [])
    normalized = model_name.lower().strip()
    normalized_stem = Path(normalized).stem
    for model in models:
        candidates = {
            model["name"].lower(),
            model["stem"].lower(),
            model["relative_path"].lower(),
        }
        if normalized in candidates or normalized_stem in candidates:
            return model
    return None


def _engine_model_name(model):
    """Return a name that DreamForge can load via its checkpoints search root."""
    if not model:
        return None
    category = model.get("category")
    relative_path = model.get("relative_path") or model.get("name")
    if category == "checkpoints":
        return relative_path
    folder = MODEL_CATEGORIES.get(category)
    if folder:
        return str(Path("..") / folder / relative_path)
    return relative_path


def resolve_generation_model(model_name):
    """Resolve text/image generation models across checkpoints, diffusion_models, and unet."""
    inventory = list_model_inventory()
    for category in GENERATION_MODEL_CATEGORIES:
        model = resolve_model_name(category, model_name, inventory=inventory)
        if model:
            model = dict(model)
            model["category"] = category
            model["engine_name"] = _engine_model_name(model)
            model["family"] = infer_model_family(model["name"])
            return model
    return None


def infer_model_family(name):
    """Delegate to DreamForge/modules/model_ui_defaults (single source of truth)."""
    import sys

    dreamforge_path = str(BACKEND_ROOT)
    if dreamforge_path not in sys.path:
        sys.path.insert(0, dreamforge_path)
    try:
        from modules.model_ui_defaults import infer_model_family as _infer

        return _infer(name)
    except ImportError:
        lowered = (name or "").lower()
        if "qwen" in lowered:
            if "2.1" in lowered or "2_1" in lowered:
                return "qwen_image_2.1"
            return "qwen_image_edit" if "edit" in lowered else "qwen_image"
        if "hidream" in lowered:
            if "o1" in lowered or "hidream_o1" in lowered:
                return "hidream_o1"
            return "hidream"
        if "flux" in lowered:
            return "flux"
        if "sd3" in lowered:
            return "sd3"
        return "sdxl"


def _family_rank_for_profile(model, profile):
    from dreamforge_vram_profiles import profile_tier

    profile = profile_tier(profile)
    name = model["name"].lower()
    size_mb = model.get("size_mb") or 0
    score = 0
    if profile in ("5gb", "lowvram"):
        if any(token in name for token in ("q2", "q3", "q4", "fp4", "nf4", "svdq")):
            score += 40
        if "fp8" in name:
            score += 20
        score -= int(size_mb / 1024)
    elif profile in ("8gb", "midvram"):
        if any(token in name for token in ("q3", "q4", "q5", "fp4", "fp8", "mxfp8", "svdq")):
            score += 30
        if any(token in name for token in ("bf16", "full_f16")):
            score -= 15
        score -= max(0, int((size_mb - 12288) / 1024))
    elif profile in ("16gb", "rtx5060ti16"):
        if any(token in name for token in ("q4", "q5", "fp8", "mxfp8", "svdq")):
            score += 35
        if any(token in name for token in ("fp16", "bf16", "full_f16")):
            score -= 25
        score -= max(0, int((size_mb - 16384) / 1024))
    else:
        if any(token in name for token in ("fp8", "q5", "q6", "q8")):
            score += 20
    return score


def detect_vram_profile():
    from dreamforge_vram_profiles import detect_vram_profile as _detect

    return _detect()


def normalize_vram_profile(profile):
    from dreamforge_vram_profiles import normalize_vram_profile as _normalize

    return _normalize(profile)


def _estimate_route_vram_gb(model):
    """Fast model-size estimate used by the router before preflight runs."""
    size_mb = model.get("size_mb") or 0
    try:
        size_gb = float(size_mb) / 1024.0
    except (TypeError, ValueError):
        return None
    if not size_gb:
        return None
    name = (model.get("name") or "").lower()
    family = (model.get("family") or "").lower()
    if ".gguf" in name or any(tag in name for tag in ("q2_", "q3_", "q4_", "q5_", "q6_", "q8_")):
        return round(size_gb * 1.1 + 1.5, 2)
    if any(tag in name for tag in ("fp8", "e4m3", "e5m2", "nf4", "fp4", "svdq")):
        if family.startswith("flux"):
            return round(min(size_gb * 0.75 + 2.5, 14.5), 2)
        return round(size_gb * 0.8 + 2.0, 2)
    if family.startswith("flux"):
        return 24.0 if size_gb > 18 else round(size_gb * 0.95 + 4.0, 2)
    if family == "sd15":
        return round(size_gb * 1.25, 2)
    if family == "sdxl":
        return round(size_gb * 1.45, 2)
    if family.startswith("qwen"):
        return round(size_gb * 1.55, 2)
    if family.startswith("hidream"):
        return round(size_gb * 1.6, 2)
    return round(size_gb * 1.4, 2)


def _profile_vram_budget_gb(profile):
    from dreamforge_vram_profiles import profile_vram_budget_gb

    return profile_vram_budget_gb(profile)


def hidream_o1_placement_hint(model):
    """HiDream-O1 repackaged weights should load via checkpoints (aio), not raw diffusion_models."""
    if not model or model.get("family") != "hidream_o1":
        return None
    if model.get("category") == "checkpoints":
        return None
    return (
        "Place Comfy-Org repackaged HiDream-O1 checkpoints under DreamForge/models/checkpoints/ "
        "(e.g. hidream_o1_image_dev_mxfp8.safetensors). diffusion_models/ loads UNet-only and "
        "skips the built-in HiDream-O1 tokenizer unless the file is a full checkpoint."
    )


MODEL_DEPENDENCIES = {
    "hidream": [
        {
            "id": "hidream_clip_l",
            "relative": "text_encoders/clip_l.safetensors",
            "note": "HiDream I1 split UNet: QuadrupleCLIPLoader clip_l (skip when using a full checkpoint).",
            "optional": True,
        },
        {
            "id": "hidream_clip_g",
            "relative": "text_encoders/clip_g.safetensors",
            "note": "HiDream I1 split UNet: clip_g text encoder.",
            "optional": True,
        },
        {
            "id": "hidream_t5xxl",
            "relative": "text_encoders/t5xxl_fp16.safetensors",
            "note": "HiDream I1 split UNet: T5-XXL text encoder.",
            "optional": True,
        },
        {
            "id": "hidream_llama",
            "relative": "text_encoders/llama_3.1_8b_instruct_fp8_scaled.safetensors",
            "note": "HiDream I1 split UNet: Llama 3.1 8B instruct encoder.",
            "optional": True,
        },
        {
            "id": "vae_flux_ae",
            "relative": "vae/ae.safetensors",
            "note": "HiDream decode VAE (ae.safetensors).",
            "optional": True,
        },
    ],
    "hidream_o1": [],
    "qwen_image": [
        {
            "id": "clip_qwen25_vl_7b",
            "relative": "clip/qwen_2.5_vl_7b_fp8_scaled.safetensors",
            "note": "Required for Qwen Image generation. Placed in clip or text_encoders.",
        },
        {
            "id": "vae_qwen_image",
            "relative": "vae/qwen_image_vae.safetensors",
            "note": "Qwen image VAE.",
        },
    ],
    "qwen_image_2.1": [
        {
            "id": "clip_qwen3vl_8b_int8",
            "relative": "text_encoders/qwen3vl_8b_int8_convrot.safetensors",
            "note": "Required for Qwen Image 2.1 safetensors UNet (Comfy native).",
        },
        {
            "id": "vae_qwen_image_21",
            "relative": "vae/qwen_image_2.1_vae_bf16.safetensors",
            "note": "Qwen-Image-2.1 VAE.",
        },
    ],
    "qwen_image_edit": [
        {
            "id": "clip_qwen3vl_8b_int8",
            "relative": "text_encoders/qwen3vl_8b_int8_convrot.safetensors",
            "note": "Required for Qwen Image 2.1 safetensors UNet (Comfy native).",
            "optional": True,
        },
        {
            "id": "vae_qwen_image_21",
            "relative": "vae/qwen_image_2.1_vae_bf16.safetensors",
            "note": "Qwen-Image-2.1 VAE.",
            "optional": True,
        },
        {
            "id": "clip_qwen25_vl_7b",
            "relative": "text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors",
            "note": "Required for Qwen Image Edit safetensors UNet (Comfy native).",
            "optional": True,
        },
        {
            "id": "clip_qwen25_gguf_compatible",
            "relative": "clip/Qwen2.5-VL-7B-Instruct-Q4_K_S.gguf",
            "note": "Recommended for Qwen_Image_Edit-*.gguf.",
            "optional": True,
        },
        {
            "id": "clip_qwen25_edit_gguf",
            "relative": "clip/qwen_2.5_vl_7b_edit-q2_k.gguf",
            "note": "Legacy pathdb file; architecture 'pig' is rejected by the bundled GGUF loader.",
            "optional": True,
        },
        {
            "id": "vae_qwen_image",
            "relative": "vae/qwen_image_vae.safetensors",
            "note": "Qwen image VAE.",
        },
    ],
    "flux_fill": [
        {
            "id": "vae_flux_ae",
            "relative": "vae/ae.safetensors",
            "note": "Flux VAE (ae.safetensors).",
        },
        {
            "id": "clip_l_flux",
            "relative": "text_encoders/clip_l.safetensors",
            "note": "Flux CLIP-L text encoder.",
        },
        {
            "id": "clip_t5_flux_fp8",
            "relative": "text_encoders/t5xxl_fp8_e4m3fn_scaled.safetensors",
            "note": "Flux T5-XXL scaled fp8 text encoder (VRAM-friendly).",
        },
    ],
    "flux": [
        {
            "id": "vae_flux_ae",
            "relative": "vae/ae.safetensors",
            "note": "Flux VAE (ae.safetensors).",
        },
        {
            "id": "clip_l_flux",
            "relative": "text_encoders/clip_l.safetensors",
            "note": "Flux CLIP-L text encoder.",
        },
        {
            "id": "clip_t5_flux_fp8",
            "relative": "text_encoders/t5xxl_fp8_e4m3fn_scaled.safetensors",
            "note": "Flux T5-XXL scaled fp8 text encoder (VRAM-friendly, Kontext-compatible).",
        },
    ],
    "flux_kontext": [
        {
            "id": "vae_flux_ae",
            "relative": "vae/ae.safetensors",
            "note": "Flux VAE (ae.safetensors).",
        },
        {
            "id": "clip_l_flux",
            "relative": "text_encoders/clip_l.safetensors",
            "note": "Flux CLIP-L text encoder.",
        },
        {
            "id": "clip_t5_flux_fp8",
            "relative": "text_encoders/t5xxl_fp8_e4m3fn_scaled.safetensors",
            "note": "Flux T5-XXL scaled fp8 text encoder (VRAM-friendly, Kontext-compatible).",
        },
        {
            "id": "controlnet_flux_inpaint",
            "relative": "controlnet/FLUX.1-dev-Controlnet-Inpainting-Beta.safetensors",
            "note": "Optional for Flux Kontext inpainting workflows.",
            "optional": True,
        },
    ],
    "flux2": [
        {
            "id": "lora_klein_consistency",
            "relative": "loras/Klein-consistency.safetensors",
            "note": "Recommended LoRA for Flux 2 Klein models.",
            "optional": True,
        },
    ],
    "ideogram4": [
        {
            "id": "unet_ideogram4_unconditional",
            "relative": "diffusion_models/ideogram4_unconditional_fp8_scaled.safetensors",
            "note": "Required unconditional UNet for Ideogram 4 dual-model CFG.",
        },
        {
            "id": "clip_qwen3vl_ideogram4",
            "relative": "text_encoders/qwen3vl_8b_fp8_scaled.safetensors",
            "note": "Ideogram 4 Qwen3-VL text encoder (CLIP type ideogram4).",
        },
        {
            "id": "vae_flux2",
            "relative": "vae/flux2-vae.safetensors",
            "note": "Flux 2 VAE used by Ideogram 4 decode.",
        },
    ],
    "z_image": [
        {
            "id": "clip_z_image_qwen3_4b_fp4",
            "relative": "text_encoders/qwen_3_4b_fp4_mixed.safetensors",
            "note": "Required Qwen 3 4B FP4 mixed text encoder for Z-Image Turbo.",
        },
        {
            "id": "vae_flux_ae",
            "relative": "vae/ae.safetensors",
            "note": "AE VAE for Z-Image Turbo.",
        },
    ],
    "krea2": [
        {
            "id": "clip_krea2_qwen3vl_4b",
            "relative": "text_encoders/qwen3vl_4b_fp8_scaled.safetensors",
            "note": "Required Qwen3-VL-4B text encoder for Krea 2 (CLIP type krea2).",
        },
        {
            "id": "vae_qwen_image",
            "relative": "vae/qwen_image_vae.safetensors",
            "note": "Qwen Image VAE used by Krea 2 decode.",
        },
    ],
    "minimax_h3_image": [
        {
            "id": "clip_minimax_h3_qwen3vl_32b_int8",
            "relative": "text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
            "note": "Required Qwen3-VL-32B text encoder for MiniMax H3 Image (CLIP type minimax; NVFP4 AWQ also supported).",
        },
        {
            "id": "vae_minimax_h3_image",
            "relative": "vae/minimax_h3_image_vae_fp16.safetensors",
            "note": "MiniMax H3 Image VAE (16 MP native decode).",
        },
    ],
}


QWEN_EDIT_LIGHTNING_LORA = {
    "id": "lora_qwen_edit_lightning_4step",
    "relative": "loras/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors",
    "note": "Qwen Image Edit 2511 Lightning LoRA (4-step Speed preset).",
}

QWEN_EDIT_LIGHTNING_LORA_8STEP = {
    "id": "lora_qwen_edit_lightning_8step",
    "relative": "loras/Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors",
    "note": "Qwen Image Edit 2511 Lightning LoRA (8-step balanced portrait/edit preset).",
}

_QWEN_LIGHTNING_PERFORMANCES = frozenset({"lightning", "speed", "lcm"})


def qwen_lightning_lora_requested(performance: str | None) -> bool:
    """True when Qwen Edit should use the Lightning LoRA fast path."""
    perf = str(performance or "").strip().lower()
    return perf in _QWEN_LIGHTNING_PERFORMANCES


def qwen_lightning_lora_requirement(performance: str | None) -> dict:
    """Prefer 8-step Lightning for the default quality-biased Lightning preset."""
    perf = str(performance or "").strip().lower()
    if perf == "lightning":
        return dict(QWEN_EDIT_LIGHTNING_LORA_8STEP)
    return dict(QWEN_EDIT_LIGHTNING_LORA)


def normalize_routing_speed_preference(speed_preference: str | None) -> str:
    """Default to Lightning/fast routing unless the user chose a concrete tier."""
    perf = str(speed_preference or "").strip()
    if not perf or perf.lower() in {"custom...", "custom"}:
        return "Lightning"
    lowered = perf.lower()
    if lowered in {"lightning", "lcm"}:
        return "Lightning"
    if lowered in {"speed", "extreme speed"}:
        return "Speed"
    return perf


def score_qwen_edit_gallery_item(item: dict) -> int:
    family = str(item.get("family") or "").lower() if isinstance(item, dict) else ""
    hay = " ".join(
        str(item.get(key, ""))
        for key in ("family", "caption", "engine_name", "relative_path", "name")
    ).lower()
    is_qwen = "qwen" in hay or family.startswith("qwen")
    is_21 = "2.1" in hay or "2_1" in hay or family == "qwen_image_2.1"
    if not (is_qwen and is_21):
        return -1
    score = 0
    if is_21:
        score += 150
        if "int8" in hay or "convrot" in hay:
            score += 20
        elif "fp8" in hay:
            score += 10
    return score



def pick_best_qwen_edit_model(gallery: list) -> str:
    best_name = ""
    best_score = -1
    for item in gallery:
        if not isinstance(item, dict):
            continue
        score = score_qwen_edit_gallery_item(item)
        if score > best_score:
            best_score = score
            best_name = str(item.get("engine_name") or item.get("relative_path") or "")
    return best_name


def qwen_fused_lightning_model(model_name: str | None) -> bool:
    """True for Qwen Edit checkpoints that already include the Lightning distillation."""
    name = str(model_name or "").strip().lower()
    if "qwen" not in name or "edit" not in name or "lightning" not in name:
        return False
    return any(token in name for token in ("fp8", "e4m3fn", "scaled", "fused"))


def qwen_lightning_lora_present(*, min_bytes: int = 800 * 1024 * 1024) -> bool:
    """True if any known Qwen-Edit Lightning LoRA is on disk under models/loras/."""
    req = dict(QWEN_EDIT_LIGHTNING_LORA)
    if companion_file_present(req, min_bytes=min_bytes):
        return True
    for alt in COMPANION_ALTERNATE_PATHS.get(req["id"], []):
        alt_req = {**req, "relative": alt}
        if companion_file_present(alt_req, min_bytes=min_bytes):
            return True
    try:
        lora_dir = MODELS_ROOT / "loras"
        if not lora_dir.is_dir():
            return False
        for path in lora_dir.iterdir():
            if path.suffix.lower() not in (".safetensors", ".gguf", ".svdq", ".nunchaku"):
                continue
            if path.stat().st_size < min_bytes:
                continue
            low = path.name.lower()
            if "qwen" in low and "edit" in low and "lightning" in low:
                return True
    except OSError:
        return False
    return False


def qwen_specific_lightning_lora_present(req: dict, *, min_bytes: int = 800 * 1024 * 1024) -> bool:
    """True if the requested 4-step/8-step Lightning LoRA or a known alias is present."""
    if companion_file_present(req, min_bytes=min_bytes):
        return True
    for alt in COMPANION_ALTERNATE_PATHS.get(req.get("id", ""), []):
        if companion_file_present({**req, "relative": alt}, min_bytes=min_bytes):
            return True
    return False


def _dependency_path(relative: str) -> Path:
    folder, name = relative.split("/", 1) if "/" in relative else ("", relative)
    return MODELS_ROOT / folder / name if folder else MODELS_ROOT / name


def companion_asset_path(req: dict) -> Path | None:
    """Resolve the on-disk path for a companion or workflow-model dependency row."""
    expected = str(req.get("expected_path") or "").strip()
    if expected:
        return Path(expected)
    relative = str(req.get("relative") or "").replace("\\", "/").strip()
    if not relative:
        return None
    if relative.startswith("../custom_nodes/") or relative.startswith("custom_nodes/"):
        from _paths import COMFY_ROOT

        return Path(COMFY_ROOT) / relative.removeprefix("../")
    if relative.startswith("../"):
        from _paths import COMFY_ROOT

        return Path(COMFY_ROOT) / relative.removeprefix("../")
    return _dependency_path(relative)


# Same weights often live under clip/ or alternate filenames from older installs.
COMPANION_ALTERNATE_PATHS: dict[str, list[str]] = {
    "clip_qwen3vl_8b_int8": [
        "text_encoders/qwen3vl_8b_bf16.safetensors",
        "text_encoders/qwen3vl_8b_fp8_scaled.safetensors",
        "clip/qwen3vl_8b_fp8_scaled.safetensors",
    ],
    "clip_t5_flux_fp8": [
        "clip/t5xxl_fp8_e4m3fn_scaled.safetensors",
        "text_encoders/t5xxl_fp8_e4m3fn.safetensors",
        "clip/t5xxl_fp8_e4m3fn.safetensors",
    ],
    "clip_l_flux": [
        "clip/clip_l.safetensors",
    ],
    "vae_flux_ae": [
        "vae/flux_vae.safetensors",
    ],
    "clip_qwen25_vl_7b": [
        "clip/qwen_2.5_vl_7b_fp8_scaled.safetensors",
    ],
    "clip_z_image_qwen3_4b_fp4": [
        "text_encoders/qwen_3_4b.safetensors",
        "clip/qwen_3_4b.safetensors",
        "text_encoders/qwen_3_4b_fp8_mixed.safetensors",
        "clip/qwen_3_4b_fp8_mixed.safetensors",
    ],
    "lora_qwen_edit_lightning_4step": [
        "loras/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-fp32.safetensors",
        "loras/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors",
        "loras/Qwen-Image-Edit-Lightning-4steps-V1.0.safetensors",
        "loras/Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors",
        "loras/Qwen-Image-Edit-2509-Lightning-4steps-V1.0-fp32.safetensors",
        "loras/Qwen-Image-Edit-2509-Lightning-8steps-V1.0-fp32.safetensors",
        "loras/Qwen-Image-Edit-Lightning-8steps-V1.0.safetensors",
    ],
    "lora_qwen_edit_lightning_8step": [
        "loras/Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors",
        "loras/Qwen-Image-Edit-2511-Lightning-8steps-V1.0-fp32.safetensors",
        "loras/Qwen-Image-Edit-Lightning-8steps-V1.0-bf16.safetensors",
        "loras/Qwen-Image-Edit-Lightning-8steps-V1.0.safetensors",
        "loras/Qwen-Image-Lightning-8steps-V2.0-bf16.safetensors",
    ],
}


def companion_file_present(req: dict, *, min_bytes: int = 1024 * 1024) -> bool:
    """True if a companion file exists at the canonical or known alternate path."""
    catalog_id = str(req.get("catalog_id") or "").strip()
    if req.get("kind") == "workflow_model" and catalog_id:
        try:
            from dreamforge_comfy_manager import workflow_model_ready

            if workflow_model_ready(catalog_id):
                return True
        except Exception:
            pass

    direct = companion_asset_path(req)
    if direct is not None and direct.is_file() and direct.stat().st_size >= min_bytes:
        return True

    relative = req.get("relative") or ""
    if not relative:
        return False
    if str(relative).replace("\\", "/").startswith(("../", "custom_nodes/")):
        return False
    basename = Path(relative).name
    candidates: list[str] = [
        relative,
        f"text_encoders/{basename}",
        f"clip/{basename}",
    ]
    for alt in COMPANION_ALTERNATE_PATHS.get(req.get("id", ""), []):
        if alt not in candidates:
            candidates.append(alt)
    for rel in candidates:
        path = _dependency_path(rel)
        if path.is_file() and path.stat().st_size >= min_bytes:
            return True
    return False


def check_model_dependencies(model, *, performance: str | None = None):
    """Return missing companion files for modern model families."""
    if not model:
        return []
    family = model.get("family")
    name = " ".join(
        str(model.get(key) or "")
        for key in ("name", "engine_name", "relative_path")
    ).lower()
    qwen_identity = f"{family or ''} {name}".lower()
    if "qwen" in qwen_identity and ("2.1" in qwen_identity or "2_1" in qwen_identity):
        family = "qwen_image_2.1"
    if family == "qwen_image_edit" and name.endswith(".gguf"):
        compatible = _dependency_path("clip/Qwen2.5-VL-7B-Instruct-Q4_K_S.gguf")
        if compatible.exists():
            return []
    missing = []
    reqs = list(MODEL_DEPENDENCIES.get(family, []))
    if family == "krea2":
        from dreamforge_krea2_profiles import preset_companion

        companion = preset_companion(name, performance)
        if companion:
            reqs.append(companion)
    if (
        family == "qwen_image_edit"
        and qwen_lightning_lora_requested(performance)
        and not qwen_fused_lightning_model(name)
    ):
        reqs = [*reqs, qwen_lightning_lora_requirement(performance)]
    for req in reqs:
        if req.get("optional"):
            continue
        if req.get("id") in {
            QWEN_EDIT_LIGHTNING_LORA["id"],
            QWEN_EDIT_LIGHTNING_LORA_8STEP["id"],
        }:
            if qwen_specific_lightning_lora_present(req):
                continue
        elif companion_file_present(req, min_bytes=int(req.get("min_bytes") or 1024 * 1024)):
            continue
        path = _dependency_path(req["relative"])
        missing.append({**req, "expected_path": str(path)})
    from dreamforge_companion_download import enrich_missing_dependency

    return [enrich_missing_dependency(item) for item in missing]


def ensure_model_companions_downloaded(
    model,
    *,
    progress_cb=None,
    performance: str | None = None,
) -> dict:
    """Download missing companion weights to MODELS_ROOT when URLs are known."""
    from dreamforge_companion_download import download_missing_companions

    missing = check_model_dependencies(
        model,
        performance=performance,
    )
    if not missing:
        return {"status": "ready", "missing": [], "downloaded": 0, "errors": [], "results": []}

    downloadable = [item for item in missing if item.get("url")]
    if not downloadable:
        return {"status": "missing", "missing": missing, "downloaded": 0, "errors": [], "results": []}

    if progress_cb:
        progress_cb(len(downloadable))

    payload = download_missing_companions(downloadable)
    still_missing = check_model_dependencies(
        model,
        performance=performance,
    )
    status = "ready" if not still_missing else "missing"
    if payload.get("errors") and still_missing:
        status = "missing"
    return {
        "status": status,
        "missing": still_missing,
        "downloaded": int(payload.get("downloaded") or 0),
        "errors": list(payload.get("errors") or []),
        "results": list(payload.get("results") or []),
    }


def check_studio_resources(studio_mode: str, *, upscale_method: str | None = None, model_name: str | None = None) -> list[dict]:
    """Missing upscaler/inpaint assets for studio tabs (Krita catalog)."""
    try:
        from dreamforge_krita_resources import check_studio_resources as _check
        from dreamforge_companion_download import enrich_missing_dependency as enrich
    except ImportError:
        return []
    if studio_mode.lower() == "edit" and model_name:
        model = resolve_generation_model(model_name)
        if not model:
            raise ValueError(f"Selected edit model is not installed: {model_name}")
        missing = check_model_dependencies(model)
        if model.get("family") == "krea2":
            requirement = {"id": "lora_krea2_identity_edit_v1_2",
                           "relative": "loras/krea2_identity_edit_v1_2.safetensors",
                           "note": "Required Krea 2 Identity Edit v1.2 LoRA (Edit only)."}
            if not companion_file_present(requirement, min_bytes=1600 * 1024 * 1024):
                missing.append({**requirement, "expected_path": str(_dependency_path(requirement["relative"]))})
    else:
        missing = _check(studio_mode, upscale_method=upscale_method)
    return [enrich(item) for item in missing]


def download_studio_resources(studio_mode: str, *, upscale_method: str | None = None, model_name: str | None = None) -> dict:
    from dreamforge_companion_download import download_missing_companions

    missing = check_studio_resources(studio_mode, upscale_method=upscale_method, **({"model_name": model_name} if model_name else {}))
    if not missing:
        return {"status": "ok", "results": [], "errors": [], "downloaded": 0, "skipped": 0}
    return download_missing_companions(missing)


def model_setup_warnings(model, *, performance: str | None = None):
    """Non-fatal setup notes (placement, optional enhancers)."""
    warnings = []
    placement = hidream_o1_placement_hint(model)
    if placement:
        warnings.append(placement)
    return warnings


def recommended_generation_models(profile="16gb"):
    profile = normalize_vram_profile(profile)
    inventory = list_model_inventory()
    models = []
    for category in GENERATION_MODEL_CATEGORIES:
        for item in inventory["categories"].get(category, []):
            model = dict(item)
            model["category"] = category
            model["engine_name"] = _engine_model_name(model)
            model["family"] = infer_model_family(model["name"])
            if model["family"] != "sdxl":
                model["profile_score"] = _family_rank_for_profile(model, profile)
                models.append(model)
    return sorted(models, key=lambda item: (item["profile_score"], -item["size_mb"]), reverse=True)


def route_best_model(capabilities, vram_profile="16gb", speed_preference="Quality", exclude_families=None):
    """Find the best available model for a set of capabilities, respecting VRAM and dependencies."""
    from dreamforge_model_registry import supports_capability
    
    exclude_families = exclude_families or set()
    requested_profile = vram_profile or "auto"
    effective_profile = normalize_vram_profile(requested_profile)
    vram_budget = _profile_vram_budget_gb(effective_profile)
    inventory = list_model_inventory()
    candidates = []

    def _looks_like_generation_weight(model):
        name = (model.get("name") or "").lower()
        size_mb = model.get("size_mb") or 0
        if size_mb and size_mb < 1200 and ("diffusion_pytorch_model" in name or name == "model.safetensors"):
            return False
        if size_mb and size_mb < 250:
            return False
        return True
    
    for category in GENERATION_MODEL_CATEGORIES:
        for item in inventory["categories"].get(category, []):
            model = dict(item)
            model["category"] = category
            model["engine_name"] = _engine_model_name(model)
            model["family"] = infer_model_family(model["name"])
            if not _looks_like_generation_weight(model):
                continue
            
            if model["family"] in exclude_families:
                continue
            
            valid = True
            for cap in capabilities:
                if not supports_capability(model["family"], cap):
                    valid = False
                    break
            
            if not valid:
                continue

            estimated_vram = _estimate_route_vram_gb(model)
            model["estimated_vram_gb"] = estimated_vram
            model["requested_vram_profile"] = requested_profile
            model["effective_vram_profile"] = effective_profile
            if vram_budget == 0.0:
                if model.get("family") not in {"sd15", "sdxl"} or (model.get("size_mb") or 0) > 2500:
                    continue
            elif vram_budget is not None and estimated_vram is not None:
                headroom = 1.5 if vram_budget <= 8 else 0.75
                if estimated_vram > vram_budget + headroom:
                    continue
                
            # Check dependencies, if missing, skip as a router candidate
            missing_deps = check_model_dependencies(model)
            if missing_deps:
                continue
                
            model["profile_score"] = _family_rank_for_profile(model, effective_profile)
            family_priority = {
                "qwen_image_edit": 78,
                "flux_kontext": 70,
                "flux": 60,
                "qwen_image": 55,
                "hidream_o1": 50,
                "hidream": 45,
                "sdxl": 40,
                "sd15": 20,
            }
            model["profile_score"] += family_priority.get(model["family"], 10)
            if category == "checkpoints" and (model.get("size_mb") or 0) >= 1500:
                model["profile_score"] += 10
            name = (model.get("name") or "").lower()
            if "qwen-image-edit-2511" in name or "qwen_image_edit_2511" in name:
                model["profile_score"] += 25
            if qwen_fused_lightning_model(name):
                model["profile_score"] += 18
            
            if speed_preference == "Lightning":
                if name.endswith(".gguf") or "q4_k_m" in name or "q4_k_s" in name:
                    model["profile_score"] += 45
                if any(token in name for token in ("schnell", "turbo", "lightning", "dmd2", "hyper")):
                    model["profile_score"] += 28
                model["profile_score"] += min(25, max(0, (9000 - (model.get("size_mb") or 0))) / 350)
                if qwen_fused_lightning_model(name):
                    model["profile_score"] -= 12
                if "fp8" in name and (model.get("size_mb") or 0) > 14000:
                    model["profile_score"] -= 35
            elif speed_preference == "Speed":
                # Slightly favor smaller/quantized files for speed
                model["profile_score"] += min(20, max(0, (5000 - (model.get("size_mb") or 0))) / 250)
                if any(token in name for token in ("schnell", "turbo", "lightning", "dmd2", "hyper")):
                    model["profile_score"] += 35
                if any(token in name for token in ("dev", "pro", "full_f16", "bf16")) and "schnell" not in name:
                    model["profile_score"] -= 20
            elif speed_preference == "Quality":
                name = (model.get("name") or "").lower()
                if any(token in name for token in ("dev", "juggernaut", "realvis", "epicrealism", "base")):
                    model["profile_score"] += 20
                if any(token in name for token in ("schnell", "turbo", "lightning", "hyper")):
                    model["profile_score"] -= 15
                
            candidates.append(model)
            
    if not candidates:
        return None
        
    # Sort and return best
    candidates = sorted(candidates, key=lambda item: (item["profile_score"], -item.get("estimated_vram_gb") if item.get("estimated_vram_gb") is not None else 0), reverse=True)
    return candidates[0]


def get_fallback_model(failed_model_name, capabilities, vram_profile="16gb", speed_preference="Quality"):
    """Find a fallback model if the requested one is missing or has missing dependencies."""
    failed_model = resolve_generation_model(failed_model_name)
    exclude = set()
    if failed_model:
        exclude.add(failed_model.get("family"))
    return route_best_model(capabilities, vram_profile, speed_preference, exclude_families=exclude)


def model_fallback_actions(model, capabilities, vram_profile="16gb", speed_preference="Quality"):
    """Return structured agent/UI actions for missing companions or unusable model routes."""
    actions = []
    missing = check_model_dependencies(model)
    if missing:
        actions.append(
            {
                "action": "download_model_companions",
                "model": model.get("name") or model.get("engine_name"),
                "family": model.get("family"),
                "missing": missing,
                "hint": "Download or place these companion files, then retry the same selected model.",
                "requires_approval": True,
            }
        )
    fallback = get_fallback_model(
        model.get("name") or model.get("engine_name"),
        capabilities,
        vram_profile,
        speed_preference,
    )
    if fallback:
        actions.append(
            {
                "action": "switch_model",
                "model": fallback.get("engine_name") or fallback.get("name"),
                "name": fallback.get("name"),
                "family": fallback.get("family"),
                "category": fallback.get("category"),
                "estimated_vram_gb": fallback.get("estimated_vram_gb"),
                "effective_vram_profile": fallback.get("effective_vram_profile"),
                "reason": "Local fallback model is installed and ready for this request.",
            }
        )
    return actions


import random

def find_font_for_style(style="default", custom_path=None, random_choice=False):
    resolved = resolve_font_identifier(custom_path)
    if resolved and os.path.exists(resolved):
        return resolved

    fonts = list_system_fonts()
    by_alias = {font["alias"]: font["path"] for font in fonts}
    
    # Collect all available fonts for the requested style
    available_for_style = []
    for alias in FONT_STYLE_ALIASES.get(style, []):
        if alias in by_alias:
            available_for_style.append(by_alias[alias])
            
    if available_for_style:
        if random_choice:
            return random.choice(available_for_style)
        return available_for_style[0]

    # Fallback to any likely Arabic font
    arabic_fonts = [font["path"] for font in fonts if font["likely_arabic"]]
    if arabic_fonts:
        if random_choice:
            return random.choice(arabic_fonts)
        return arabic_fonts[0]
        
    if fonts:
        if random_choice:
            return random.choice(fonts)["path"]
        return fonts[0]["path"]
        
    raise FileNotFoundError("No usable system font found.")


def print_model_inventory(as_json=False, limit=None):
    inventory = list_model_inventory()
    if as_json:
        print(json.dumps(inventory, ensure_ascii=False, indent=2))
        return

    print(f"Models root: {inventory['models_root']}")
    for category, items in inventory["categories"].items():
        shown = items[:limit] if limit else items
        print(f"\n[{category}] {len(items)} file(s)")
        for item in shown:
            print(f"  {item['name']}  ({item['size_mb']} MB)")
        if limit and len(items) > limit:
            print(f"  ... {len(items) - limit} more")

    print(f"\n[presets] {len(inventory['presets'])}")
    for item in inventory["presets"]:
        print(f"  {item}")

    print(f"\n[styles] {len(inventory['styles'])}")
    for item in inventory["styles"][:limit or len(inventory["styles"])]:
        print(f"  {item}")
    if limit and len(inventory["styles"]) > limit:
        print(f"  ... {len(inventory['styles']) - limit} more")


def print_font_inventory(as_json=False, font_filter=None, limit=None):
    fonts = list_system_fonts(font_filter=font_filter)
    if as_json:
        print(json.dumps(fonts, ensure_ascii=False, indent=2))
        return

    print(f"System fonts: {len(fonts)}")
    shown = fonts[:limit] if limit else fonts
    for font in shown:
        marker = " Arabic-ready" if font["likely_arabic"] else ""
        print(f"  {font['alias']} -> {font['path']}{marker}")
    if limit and len(fonts) > limit:
        print(f"  ... {len(fonts) - limit} more")


def add_inventory_arguments(parser):
    parser.add_argument("--list-models", action="store_true",
                        help="List local DreamForge checkpoints, LoRAs, VAEs, ControlNets, presets, and styles")
    parser.add_argument("--list-fonts", action="store_true",
                        help="List installed system fonts usable with --font")
    parser.add_argument("--list-inventory", action="store_true",
                        help="List both local models/styles and system fonts")
    parser.add_argument("--list-styles", action="store_true",
                        help="List available DreamForge styles only")
    parser.add_argument("--font-filter", default=None,
                        help="Filter --list-fonts output by alias, filename, or path")
    parser.add_argument("--inventory-json", action="store_true",
                        help="Print inventory as JSON")
    parser.add_argument("--inventory-limit", type=int, default=None,
                        help="Limit displayed inventory items per section")
    parser.add_argument("--organize", action="store_true",
                        help="Plan automatic model organization by architecture (dry-run)")
    parser.add_argument("--organize-apply", action="store_true",
                        help="Execute the organization plan (move files into canonical folders)")
    parser.add_argument("--organize-include-low-confidence", action="store_true",
                        help="Include low-confidence (filename-only) verdicts when planning moves")
    parser.add_argument("--recommend-models", action="store_true",
                        help="Rank local generation models for a VRAM profile")
    parser.add_argument("--check-model-deps", metavar="MODEL",
                        help="Check companion files required by a model name or path")
    parser.add_argument("--classify-models", action="store_true",
                        help="Classify every file under the models directory by architecture/role")
    parser.add_argument("--model-health", action="store_true",
                        help="Scan installed models for corruption, missing companions, or incomplete downloads")
    parser.add_argument("--download-model", metavar="URL", default=None,
                        help="Download a model file from HuggingFace, CivitAI, or direct URL")
    parser.add_argument("--download-category", default="checkpoints",
                        help="Destination category folder for --download-model (default: checkpoints)")
    parser.add_argument("--install-starter-pack", action="store_true",
                        help="Download curated starter pack models (SDXL base, VAE, FaceID stack, Upscaler)")
    parser.add_argument("--profile", default="16gb",
                        help="VRAM profile for --recommend-models (16gb, 8gb, 5gb, mps_24gb, mps_16gb, mps_8gb, mps_4gb, auto)")


def _inventory_wants_json(args) -> bool:
    return bool(getattr(args, "inventory_json", False) or getattr(args, "json", False))


def handle_inventory_arguments(args):
    if getattr(args, "model_health", False):
        from dreamforge_model_health import check_model_health

        report = check_model_health()
        if _inventory_wants_json(args):
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"Model Health Status: {report['status'].upper()}")
            print(f"Families detected: {', '.join(report['families_detected']) or 'None'}")
            if report.get("corrupt_files"):
                print(f"\nCorrupt files ({len(report['corrupt_files'])}):")
                for item in report["corrupt_files"]:
                    print(f"  ! {item['name']} ({item['reason']})")
            if report.get("incomplete_downloads"):
                print(f"\nIncomplete downloads ({len(report['incomplete_downloads'])}):")
                for item in report["incomplete_downloads"]:
                    print(f"  . {item['name']} ({item['size_mb']} MB)")
            if report.get("missing_companions"):
                print(f"\nMissing Companion Stack Assets ({len(report['missing_companions'])}):")
                for item in report["missing_companions"]:
                    print(f"  ? [{item['family']}] {item['recommendation']}")
        return True

    if getattr(args, "download_model", None):
        from dreamforge_model_downloader import download_model

        url = args.download_model
        cat = getattr(args, "download_category", "checkpoints")
        print(f"Downloading model from {url} to category '{cat}'...")
        res = download_model(url, category=cat, progress_callback=lambda p: print(f"Progress: {p['percentage']}% ({p['speed_mbs']} MB/s)", end="\r"))
        print()
        if _inventory_wants_json(args):
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            if res.get("ok"):
                print(f"Successfully downloaded: {res['filename']} ({res['size_mb']} MB) to {res['path']}")
            else:
                print(f"Download failed: {res.get('error')}")
        return True

    if getattr(args, "install_starter_pack", False):
        from dreamforge_model_downloader import download_model

        STARTER_PACK = [
            ("https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/resolve/main/sd_xl_base_1.0.safetensors", "checkpoints"),
            ("https://huggingface.co/stabilityai/sdxl-vae/resolve/main/sdxl_vae.safetensors", "vae"),
            ("https://huggingface.co/h94/IP-Adapter-FaceID/resolve/main/ip-adapter-faceid_sdxl.bin", "ipadapter"),
            ("https://huggingface.co/h94/IP-Adapter-FaceID/resolve/main/ip-adapter-faceid_sdxl_lora.safetensors", "loras"),
            ("https://huggingface.co/lokitus/4x-UltraSharp/resolve/main/4x-UltraSharp.pth", "upscale_models"),
        ]
        print(f"Starting download of DreamForge Starter Pack ({len(STARTER_PACK)} files)...")
        results = []
        for url, cat in STARTER_PACK:
            print(f"Downloading [{cat}] {url.split('/')[-1]}...")
            res = download_model(url, category=cat)
            results.append(res)
            print(f" -> {'OK' if res.get('ok') else 'FAILED'}")
        if _inventory_wants_json(args):
            print(json.dumps({"status": "success", "results": results}, ensure_ascii=False, indent=2))
        return True
    if getattr(args, "recommend_models", False):
        profile = getattr(args, "profile", None) or getattr(args, "vram_profile", "16gb") or "16gb"
        models = recommended_generation_models(profile=profile)
        payload = {
            "status": "success",
            "profile": profile,
            "models": models,
        }
        if _inventory_wants_json(args):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"Recommended models for {profile}:")
            for item in models[: getattr(args, "inventory_limit", None) or len(models)]:
                print(
                    f"  {item.get('name')}  "
                    f"[{item.get('family')}]  "
                    f"{item.get('size_mb', 0):.0f} MB"
                )
        return True

    if getattr(args, "check_model_deps", None):
        model = resolve_generation_model(args.check_model_deps)
        if not model:
            payload = {
                "status": "error",
                "message": f"Model not found: {args.check_model_deps}",
            }
        else:
            missing = check_model_dependencies(model)
            payload = {
                "status": "success",
                "model": model,
                "ready": len(missing) == 0,
                "missing_dependencies": missing,
                "setup_warnings": model_setup_warnings(model),
            }
        if _inventory_wants_json(args):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            if payload.get("status") != "success":
                print(payload.get("message", "Model not found"))
            else:
                model_name = payload["model"].get("name", args.check_model_deps)
                if payload["ready"]:
                    print(f"{model_name}: ready")
                else:
                    print(f"{model_name}: missing {len(payload['missing_dependencies'])} companion file(s)")
                    for dep in payload["missing_dependencies"]:
                        print(f"  - {dep.get('relative') or dep.get('label') or dep}")
                for warning in payload.get("setup_warnings") or []:
                    print(f"  note: {warning}")
        return True

    if getattr(args, "classify_models", False):
        payload = {
            "status": "success",
            **_classify_models_payload(
                include_low_confidence=bool(getattr(args, "organize_include_low_confidence", False)),
            ),
        }
        if _inventory_wants_json(args):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            totals = payload.get("totals", {})
            print(f"Models root: {payload.get('models_root', MODELS_ROOT)}")
            print(f"Files: {totals.get('files', 0)}")
            for family, count in sorted((totals.get("families") or {}).items()):
                print(f"  {family}: {count}")
        return True

    if getattr(args, "organize", False) or getattr(args, "organize_apply", False):
        payload = _organize_payload(
            apply=bool(args.organize_apply),
            include_low_confidence=bool(getattr(args, "organize_include_low_confidence", False)),
        )
        if _inventory_wants_json(args):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            _print_organize_summary(payload)
        return True

    if not (args.list_models or args.list_fonts or args.list_inventory or args.list_styles):
        return False

    if _inventory_wants_json(args):
        payload = {}
        if args.list_models or args.list_inventory:
            payload["models"] = list_model_inventory()
        if args.list_fonts or args.list_inventory:
            payload["fonts"] = list_system_fonts(font_filter=args.font_filter)
        if args.list_styles:
            from dreamforge_cli_inventory import _list_style_recipe_ids

            payload["styles"] = _list_style_recipe_ids()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return True

    if args.list_styles:
        from dreamforge_cli_inventory import _list_style_recipe_ids

        for style in _list_style_recipe_ids()[: args.inventory_limit or None]:
            print(style)
        return True

    if args.list_models or args.list_inventory:
        print_model_inventory(as_json=False, limit=args.inventory_limit)
    if args.list_fonts or args.list_inventory:
        if args.list_models or args.list_inventory:
            print()
        print_font_inventory(as_json=False, font_filter=args.font_filter, limit=args.inventory_limit)
    return True


def _classify_models_payload(include_low_confidence: bool = False):
    """Return a dict-friendly classifier verdict for every model under MODELS_ROOT."""
    from modules.model_classifier import classify_directory  # local import (no GPU)

    classifications = classify_directory(MODELS_ROOT)
    items = [c.as_dict() for c in classifications]
    families: dict[str, int] = {}
    roles: dict[str, int] = {}
    for item in items:
        families[item["family"]] = families.get(item["family"], 0) + 1
        roles[item["role"]] = roles.get(item["role"], 0) + 1
    return {
        "models_root": str(MODELS_ROOT),
        "totals": {"files": len(items), "families": families, "roles": roles},
        "files": items,
    }


def _organize_payload(apply: bool, include_low_confidence: bool) -> dict:
    """Build (and optionally apply) the auto-organization plan."""
    from modules.model_organizer import organize_models  # local import (no GPU)

    return organize_models(
        MODELS_ROOT,
        apply=apply,
        include_low_confidence=include_low_confidence,
    )


def _print_organize_summary(payload: dict) -> None:
    summary = payload.get("summary", {})
    print(f"Models root: {payload.get('models_root', MODELS_ROOT)}")
    print(
        f"Plan: {summary.get('to_move', 0)} to move / "
        f"{summary.get('skipped', 0)} already canonical / "
        f"{summary.get('ambiguous', 0)} ambiguous / "
        f"{summary.get('total', 0)} total"
    )
    if not payload.get("actions"):
        print("(no model files found)")
        return
    for action in payload["actions"]:
        if not action["will_move"]:
            continue
        classification = action["classification"]
        print(
            f"  MOVE {classification['family']:<16} "
            f"{classification['role']:<16} "
            f"{action['source']}\n"
            f"       -> {action['destination']}  "
            f"({classification['confidence']})"
        )
        for sidecar in action.get("sidecars", []):
            print(f"       + sidecar {sidecar['source']} -> {sidecar['destination']}")
    if payload.get("ambiguous"):
        print(f"\nAmbiguous ({len(payload['ambiguous'])}): need manual review")
        for entry in payload["ambiguous"]:
            print(
                f"  ? {entry['family']:<16} {entry['role']:<16} "
                f"{entry['path']} ({entry['confidence']})"
            )
    if payload.get("errors"):
        print("\nErrors:")
        for err in payload["errors"]:
            print(f"  ! {err}")
    if payload.get("applied"):
        result = payload.get("result", {})
        print(
            f"\nApplied: moved={len(result.get('moved', []))} "
            f"failed={len(result.get('failed', []))} "
            f"skipped={len(result.get('skipped', []))}"
        )
        for failure in result.get("failed", []):
            print(f"  FAIL {failure['source']} -> {failure['destination']}: {failure['error']}")


def main():
    parser = argparse.ArgumentParser(description="Inspect local DreamForge models, styles, and fonts.")
    add_inventory_arguments(parser)
    args = parser.parse_args()
    if not handle_inventory_arguments(args):
        parser.print_help()


if __name__ == "__main__":
    main()
