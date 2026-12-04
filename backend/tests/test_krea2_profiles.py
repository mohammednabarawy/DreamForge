import hashlib
import io
from types import SimpleNamespace

import pytest

import dreamforge_krea2_profiles as kp

MODEL = {"family": "krea2", "name": "krea2_turbo_fp8_scaled.safetensors"}


@pytest.mark.parametrize("preset,steps", [(kp.RECOMMENDED, 8), (kp.HIGH_RESOLUTION, 8), (kp.FAST, 4), (kp.DRAFT, 2)])
def test_authoritative_sampling_and_single_matching_adapter(preset, steps):
    style = {"name": "krea2_darkbrush.safetensors", "weight": 0.8}
    edit = {"name": "krea2_identity_edit_v1_2.safetensors", "weight": 0.75}
    old = {"name": "krea2_turbo_2step_rank_64_lora_comfyui.safetensors", "weight": 0.4}
    out = kp.finalize_krea2_settings({"steps": 60, "cfg": 8, "width": 1024, "height": 1024,
                                    "comfy_loras": [style, edit, old]}, MODEL, SimpleNamespace(performance=preset))
    assert (out["steps"], out["cfg"], out["sampler_name"], out["scheduler"]) == (steps, 1, "euler", "simple")
    assert out["comfy_loras"][:2] == [style, edit]
    assert kp.finalize_krea2_settings(out, MODEL, SimpleNamespace(performance=preset)) == out
    assert len(out["comfy_loras"]) == (3 if preset in (kp.FAST, kp.DRAFT) else 2)
    if steps < 8:
        assert out["comfy_loras"][-1] == {"name": f"krea2_turbo_{steps}step_rank_64_lora_comfyui.safetensors", "weight": 1}


def test_high_resolution_preserves_ratio_after_generic_size_caps():
    out = kp.finalize_krea2_settings({"width": 896, "height": 1344}, MODEL,
                                   SimpleNamespace(performance=kp.HIGH_RESOLUTION), width=1024, height=1536)
    assert (out["width"], out["height"]) == (1360, 2048)


def test_manual_turbo_canvas_is_not_silently_capped_at_sdxl_size():
    from modules.model_ui_defaults import auto_generation_settings

    settings = auto_generation_settings(MODEL["name"], "krea2", vram_profile="16gb", width=2048, height=1536)
    assert (settings["width"], settings["height"]) == (2048, 1536)


def test_custom_and_unrelated_models_are_unchanged():
    settings = {"steps": 13, "cfg": 1.2, "comfy_loras": [{"name": "manual.safetensors", "weight": 0.5}]}
    assert kp.finalize_krea2_settings(settings, MODEL, SimpleNamespace(performance="Custom...")) is settings
    with pytest.raises(ValueError, match="Turbo checkpoint"):
        kp.finalize_krea2_settings(settings, {"family": "krea2", "name": "krea2_raw.safetensors"}, SimpleNamespace(performance=kp.FAST))
    with pytest.raises(ValueError, match="text-to-image"):
        kp.finalize_krea2_settings(settings, MODEL, SimpleNamespace(performance=kp.FAST, input_image="source.png"))


def test_only_selected_adapter_is_a_missing_approval_required_companion(tmp_path, monkeypatch):
    import dreamforge_cli_inventory as inventory

    monkeypatch.setattr(inventory, "_dependency_path", lambda relative: tmp_path / relative)
    monkeypatch.setattr(inventory, "MODEL_DEPENDENCIES", {})
    assert inventory.check_model_dependencies(MODEL, performance=kp.RECOMMENDED) == []
    assert inventory.check_model_dependencies(MODEL, performance=kp.HIGH_RESOLUTION) == []
    for preset, step in [(kp.FAST, 4), (kp.DRAFT, 2)]:
        rows = inventory.check_model_dependencies(MODEL, performance=preset)
        assert len(rows) == 1
        row = rows[0]
        assert row["id"] == f"lora_krea2_turbo_{step}step"
        assert row["download_tier"] == "B" and row["requires_approval"]
        assert row["min_bytes"] > 400 * 1024**2
        assert len(row["sha256"]) == 64 and row["url"].endswith("_comfyui.safetensors")
        # An incomplete copy must remain missing.
        path = tmp_path / row["relative"]
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"incomplete")
        assert len(inventory.check_model_dependencies(MODEL, performance=preset)) == 1


def test_companion_download_verifies_checksum_before_publishing(tmp_path, monkeypatch):
    import dreamforge_companion_download as download

    payload = b"test downloaded companion data"
    requests = []

    def response(request, **kwargs):
        requests.append(request.full_url)
        stream = io.BytesIO(payload)
        stream.headers = {"Content-Length": str(len(payload))}
        return stream

    monkeypatch.setattr(download.urllib.request, "urlopen", response)
    target = tmp_path / "adapter.safetensors"
    with pytest.raises(OSError, match="SHA-256"):
        download._download_file("https://example.test/adapter", target, min_bytes=1, sha256="0" * 64)
    assert not target.exists() and not target.with_suffix(".safetensors.partial").exists()
    download._download_file("https://example.test/adapter", target, min_bytes=1, sha256=hashlib.sha256(payload).hexdigest())
    assert target.read_bytes() == payload
    assert requests == ["https://example.test/adapter"] * 2


def test_model_profile_preserves_named_preset_and_legacy_eight_steps():
    from modules.model_ui_defaults import family_performance_settings, resolve_ui_profile

    assert family_performance_settings("krea2", MODEL["name"], "Quality")["custom_steps"] == 8
    profile = resolve_ui_profile(MODEL["name"], category="diffusion_models", current_performance=kp.FAST)
    assert profile["performance_selection"] == kp.FAST
    assert profile["custom_sampling"]["custom_steps"] == 4


def test_task_preparation_requests_approval_instead_of_downloading(tmp_path, monkeypatch):
    import dreamforge_cli_inventory as inventory
    import dreamforge_companion_download as download
    import dreamforge_workflow_planner as planner

    monkeypatch.setattr(inventory, "_dependency_path", lambda relative: tmp_path / relative)
    monkeypatch.setattr(inventory, "MODEL_DEPENDENCIES", {})
    monkeypatch.setattr(inventory, "resolve_generation_model", lambda name: MODEL)
    monkeypatch.setattr(inventory, "check_studio_resources", lambda *a, **kw: [])
    monkeypatch.setattr(planner, "required_custom_node_pack_ids", lambda **kw: [])
    monkeypatch.setattr(download, "download_missing_companions", lambda *a, **kw: pytest.fail("No download before approval"))
    result = download.ensure_creative_task_ready(model_name=MODEL["name"], studio_mode="generate", performance=kp.FAST)
    assert result["ready"] is False
    assert result["downloaded"] == 0 and result["missing_tier_a"] == []
    assert [item["id"] for item in result["missing_tier_b"]] == ["lora_krea2_turbo_4step"]
