"""Model capability registry for DreamForge AI OS.

This registry defines the fundamental capabilities of different model families,
allowing the router to select the right model for the requested operation.
"""

from typing import Dict, List, Set, Any

class ModelCapabilities:
    TEXT_TO_IMAGE = "text_to_image"
    IMAGE_TO_IMAGE = "image_to_image"
    INPAINT = "inpaint"
    FLUX_FILL_INPAINT = "flux_fill_inpaint"
    KONTEXT_EDIT = "kontext_edit"
    QWEN_SEMANTIC_EDIT = "qwen_semantic_edit"
    CONTROLNET_COMPATIBLE = "controlnet_compatible"
    IPADAPTER_COMPATIBLE = "ipadapter_compatible"
    HIRES_FIX_COMPATIBLE = "hires_fix_compatible"
    UPSCALE = "upscale"

# Map model families to their supported capabilities
FAMILY_CAPABILITIES: Dict[str, Set[str]] = {
    "sdxl": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
        ModelCapabilities.INPAINT,
        ModelCapabilities.CONTROLNET_COMPATIBLE,
        ModelCapabilities.IPADAPTER_COMPATIBLE,
        ModelCapabilities.HIRES_FIX_COMPATIBLE,
    },
    "sd15": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
        ModelCapabilities.INPAINT,
        ModelCapabilities.CONTROLNET_COMPATIBLE,
        ModelCapabilities.IPADAPTER_COMPATIBLE,
        ModelCapabilities.HIRES_FIX_COMPATIBLE,
    },
    "sd3": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
    },
    "flux": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
        ModelCapabilities.HIRES_FIX_COMPATIBLE,
        ModelCapabilities.CONTROLNET_COMPATIBLE,  # via Xlabs/Union
    },
    "flux_kontext": {
        ModelCapabilities.KONTEXT_EDIT,
        ModelCapabilities.IMAGE_TO_IMAGE,
    },
    "flux_fill": {
        ModelCapabilities.INPAINT,
        ModelCapabilities.FLUX_FILL_INPAINT,
        ModelCapabilities.IMAGE_TO_IMAGE,
    },
    "qwen_image": {
        ModelCapabilities.TEXT_TO_IMAGE,
    },
    "qwen_image_edit": {
        ModelCapabilities.QWEN_SEMANTIC_EDIT,
        ModelCapabilities.KONTEXT_EDIT,
        ModelCapabilities.IMAGE_TO_IMAGE,
    },
    "qwen_image_2.1": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.QWEN_SEMANTIC_EDIT,
        ModelCapabilities.KONTEXT_EDIT,
        ModelCapabilities.IMAGE_TO_IMAGE,
        ModelCapabilities.INPAINT,
    },
    "hidream": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
    },
    "hidream_o1": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
    },
    "krea2": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
    },
    "flux2": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
    },
    "z_image": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
    },
    "kandinsky5": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
    },
    "ideogram4": {
        ModelCapabilities.TEXT_TO_IMAGE,
        # IMAGE_TO_IMAGE / INPAINT: planned via dreamforge_prompt.ideogram4_workflows
    },
    "minimax_h3_image": {
        ModelCapabilities.TEXT_TO_IMAGE,
        ModelCapabilities.IMAGE_TO_IMAGE,
        ModelCapabilities.KONTEXT_EDIT,
        ModelCapabilities.QWEN_SEMANTIC_EDIT,
    },
}

def get_family_capabilities(family: str) -> Set[str]:
    """Return the set of capabilities for a given model family."""
    if not family:
        return set()
    return set(FAMILY_CAPABILITIES.get(family.lower(), set()))

def supports_capability(family: str, capability: str) -> bool:
    """Check if a model family supports a specific capability."""
    return capability in get_family_capabilities(family)

def get_families_for_capability(capability: str) -> List[str]:
    """Return all families that support the requested capability."""
    return [fam for fam, caps in FAMILY_CAPABILITIES.items() if capability in caps]


def _model_hint_blob(model: dict | None) -> str:
    if not isinstance(model, dict):
        return ""
    parts = (
        model.get("family"),
        model.get("engine_name"),
        model.get("name"),
        model.get("relative_path"),
        model.get("caption"),
    )
    return " ".join(str(part) for part in parts if part).lower()


def model_capabilities_for_model(
    model: dict | None,
    family: str | None = None,
) -> Set[str]:
    """Return registry capabilities, including current filename-based edit hints."""
    fam = (family or (model or {}).get("family") or "").lower()
    caps = get_family_capabilities(fam)
    blob = _model_hint_blob(model)

    if any(
        hint in blob
        for hint in (
            "flux-kontext",
            "flux_kontext",
            "flux1-kontext",
            "flux1-dev-kontext",
            "flux.1-kontext",
            "kontext-dev",
            "flux.1 kontext",
        )
    ):
        caps.update({ModelCapabilities.KONTEXT_EDIT, ModelCapabilities.IMAGE_TO_IMAGE})
    if any(
        hint in blob
        for hint in (
            "flux1-fill",
            "flux-fill",
            "flux.1-fill",
            "flux fill",
        )
    ):
        caps.update(
            {
                ModelCapabilities.INPAINT,
                ModelCapabilities.FLUX_FILL_INPAINT,
                ModelCapabilities.IMAGE_TO_IMAGE,
            }
        )
    if "qwen" in blob and ("edit" in blob or "2.1" in blob):
        caps.update(
            {
                ModelCapabilities.QWEN_SEMANTIC_EDIT,
                ModelCapabilities.KONTEXT_EDIT,
                ModelCapabilities.IMAGE_TO_IMAGE,
            }
        )
        if fam == "qwen_image_2.1" or "2.1" in blob or "2_1" in blob:
            caps.update({ModelCapabilities.TEXT_TO_IMAGE, ModelCapabilities.INPAINT})
    return caps


def explain_model_capability_match(
    params: dict,
    model: dict | None,
    family: str | None = None,
) -> dict[str, Any]:
    """Explain whether the selected model satisfies the route capability request."""
    required = required_capabilities_for_request(params)
    supported = model_capabilities_for_model(model, family)
    missing = sorted(required - supported)
    return {
        "schema_version": "1.0",
        "required": sorted(required),
        "supported": sorted(supported),
        "missing": missing,
        "compatible": not missing,
        "family": family or (model or {}).get("family"),
    }

def required_capabilities_for_request(params: dict) -> Set[str]:
    """Analyze the request parameters to determine required model capabilities."""
    caps = set()
    mode = str(params.get("workflow_mode") or "").lower()
    edit_type = params.get("edit_type")
    has_input = bool(params.get("input_image") or params.get("inpaint_mask_path"))
    has_upscale = bool(params.get("upscale_image"))
    
    if mode in ("upscale",) or has_upscale:
        caps.add(ModelCapabilities.UPSCALE)
    elif mode in ("inpaint",) or edit_type == "inpaint" or params.get("inpaint_mask_path"):
        # Native SDXL/SD1.5 inpaint and Flux Fill both satisfy masked-region edits.
        caps.add(ModelCapabilities.INPAINT)
    elif mode in ("edit", "face_detail") or has_input:
        if edit_type == "kontext":
            caps.add(ModelCapabilities.KONTEXT_EDIT)
        elif edit_type == "qwen_edit":
            caps.add(ModelCapabilities.QWEN_SEMANTIC_EDIT)
        else:
            caps.add(ModelCapabilities.IMAGE_TO_IMAGE)
    elif mode in ("hires", "area_composition", "composite", "composition"):
        caps.add(ModelCapabilities.TEXT_TO_IMAGE)
    else:
        caps.add(ModelCapabilities.TEXT_TO_IMAGE)

    if mode in ("hires", "hires_fix", "two_pass"):
        caps.add(ModelCapabilities.HIRES_FIX_COMPATIBLE)
    if mode in ("ipadapter", "reference", "reference_ipadapter"):
        caps.add(ModelCapabilities.IPADAPTER_COMPATIBLE)
            
    # Hires fix / controlnet requirements
    cn_type = params.get("cn_type")
    if cn_type and cn_type not in ("None", "none", "", None):
        if cn_type == "upscale":
            # If using controlnet for upscale
            pass
        elif cn_type != "inpaint":
            caps.add(ModelCapabilities.CONTROLNET_COMPATIBLE)
            
    return caps
