"""Krea 2 Turbo presets and their on-demand step-distillation companions."""
from __future__ import annotations

import math
from pathlib import Path

RECOMMENDED = "Krea Turbo"
HIGH_RESOLUTION = "Krea High Resolution"
FAST = "Krea Fast"
DRAFT = "Krea Draft"
PRESETS = {RECOMMENDED: 8, HIGH_RESOLUTION: 8, FAST: 4, DRAFT: 2}

# Published ComfyUI-format adapters; keep unrelated style/Edit LoRAs untouched.
_ADAPTERS = {
    FAST: ("4", "d4d6c8e9edb60587f9f6531b89995e668d5982dc", 438141176,
           "27a3d1644fa1a8c137b8549591e50acc4746f8e9bc736fccff80e506a8ee8ac7"),
    DRAFT: ("2", "d4e6de8e4dd91b35c447315e7b4d4d59cb9371f0", 438142480,
            "96751c921337cc7108e4aff475d68d611326607213389b9dae8b949966f411cd"),
}


def is_krea2_turbo(model_name: str) -> bool:
    name = str(model_name or "").lower().replace("-", "").replace("_", "")
    return "krea2" in name and "turbo" in name


def preset_sampling(performance: str) -> dict:
    return {"custom_steps": PRESETS.get(performance, 8), "cfg": 1.0,
            "sampler_name": "euler", "scheduler": "simple", "clip_skip": 1}


def preset_companion(model_name: str, performance: str | None) -> dict | None:
    if not is_krea2_turbo(model_name) or performance not in _ADAPTERS:
        return None
    steps, revision, size, digest = _ADAPTERS[performance]
    filename = f"krea2_turbo_{steps}step_rank_64_lora_comfyui.safetensors"
    repo = f"lvladikov/Krea2-Turbo-Distill-{steps}step-LoRA"
    return {"id": f"lora_krea2_turbo_{steps}step", "relative": f"loras/{filename}",
            "url": f"https://huggingface.co/{repo}/resolve/{revision}/{filename}",
            "size_bytes": size, "min_bytes": size, "sha256": digest, "requires_approval": True,
            "note": f"Required {steps}-step distillation LoRA for the {performance} preset."}


def _is_step_adapter(name: str) -> bool:
    base = Path(str(name).replace("\\", "/")).name.lower()
    return any(base == f"krea2_turbo_{n}step_rank_64_lora_comfyui.safetensors" for n in (2, 3, 4))


def finalize_krea2_settings(settings: dict, model: dict, job, *, width=None, height=None) -> dict:
    """Authoritative sampling/LoRA contract shared by generation and dry runs."""
    perf = getattr(job, "performance", None)
    if perf not in PRESETS:
        return settings  # Custom and all other model families keep their controls.
    name = str(model.get("name") or model.get("engine_name") or "")
    if model.get("family") != "krea2" or not is_krea2_turbo(name):
        raise ValueError("Krea Turbo presets require a Krea 2 Turbo checkpoint. Select a preset for the current model.")
    has_image = any(getattr(job, key, None) for key in (
        "input_image", "reference_image", "reference_images", "references", "inpaint_mask_path", "upscale_image",
    ))
    if perf in _ADAPTERS and (has_image or getattr(job, "studio_mode", "generate") not in (None, "", "generate")):
        raise ValueError("Fast/Draft presets are for text-to-image. Select Turbo — Recommended or Custom for image edits and references.")
    out = dict(settings)
    sampling = preset_sampling(perf)
    out.update(steps=sampling["custom_steps"], cfg=1.0, sampler_name="euler", scheduler="simple",
               clip_skip=1, performance_selection=perf)
    if perf == HIGH_RESOLUTION:
        w = int(width or getattr(job, "width", None) or out.get("width") or 1024)
        h = int(height or getattr(job, "height", None) or out.get("height") or 1024)
        if w <= 0 or h <= 0:
            raise ValueError("Image dimensions must be positive.")
        scale = 2048 / max(w, h)
        out.update(width=max(16, math.floor(w * scale / 16 + 0.5) * 16),
                   height=max(16, math.floor(h * scale / 16 + 0.5) * 16))
    loras = [entry for entry in out.get("comfy_loras", []) if not _is_step_adapter(entry.get("name", ""))]
    requirement = preset_companion(name, perf)
    if requirement:
        loras.append({"name": Path(requirement["relative"]).name, "weight": 1.0})
    out["comfy_loras"] = loras
    return out
