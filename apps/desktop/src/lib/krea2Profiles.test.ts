import { describe, expect, it } from "vitest";
import { computeGenerateReadiness } from "./generationReadiness";
import { isKrea2Turbo, KREA_DRAFT, KREA_FAST, KREA_HIGH_RESOLUTION, KREA_PRESETS,
  KREA_RECOMMENDED, krea2Performance, krea2PresetIssue, krea2PresetPatch, krea2AspectPatch } from "./krea2Profiles";

describe("Krea Turbo presets", () => {
  it("recognizes repacks while keeping RAW and other models separate", () => {
    expect(isKrea2Turbo("../diffusion_models/krea2_turbo_fp8_scaled.safetensors")).toBe(true);
    expect(isKrea2Turbo("Krea-2-Turbo-GGUF.gguf")).toBe(true);
    expect(isKrea2Turbo("krea2_raw.safetensors")).toBe(false);
    expect(isKrea2Turbo("flux_turbo.safetensors")).toBe(false);
  });
  it("migrates old labels without losing named choices or Custom", () => {
    for (const old of [undefined, "Lightning", "Speed", "Quality"]) expect(krea2Performance(old)).toBe(KREA_RECOMMENDED);
    expect(krea2Performance(KREA_FAST)).toBe(KREA_FAST);
    expect(krea2Performance("Custom...")).toBe("Custom...");
  });
  it("keeps all presets selectable without requiring installed adapters", () => {
    expect(Object.keys(KREA_PRESETS)).toEqual([KREA_RECOMMENDED, KREA_HIGH_RESOLUTION, KREA_FAST, KREA_DRAFT]);
    expect(krea2PresetPatch({}, KREA_FAST)).toMatchObject({ performance: KREA_FAST, steps: 4, cfg_scale: 1, sampler: "euler", scheduler: "simple" });
    expect(krea2PresetPatch({}, KREA_DRAFT).steps).toBe(2);
    expect(krea2PresetPatch({}, KREA_RECOMMENDED).steps).toBe(8);
    // Required adapters come through companion preparation, not a silent LoRA toggle.
    expect(krea2PresetPatch({}, KREA_FAST).lora).toBeUndefined();
  });
  it("scales the current aspect ratio to a 2048px long edge and clears stale dimensions", () => {
    expect(krea2PresetPatch({ aspect_ratio: "1024x1536" }, KREA_HIGH_RESOLUTION)).toMatchObject({ aspect_ratio: "1360x2048", width: undefined, height: undefined });
    expect(krea2PresetPatch({ width: 1536, height: 1024 }, KREA_HIGH_RESOLUTION).aspect_ratio).toBe("2048x1360");
    expect(krea2PresetPatch({}, KREA_HIGH_RESOLUTION).aspect_ratio).toBe("2048x2048");
  });
  it("preserves manual sampling and rejects unvalidated accelerated edit routes", () => {
    expect(krea2PresetPatch({ steps: 13 }, "Custom...")).toEqual({ performance: "Custom..." });
    expect(krea2PresetIssue({ performance: KREA_FAST }, "generate")).toBeNull();
    expect(krea2PresetIssue({ performance: KREA_FAST, input_image: "source.png" }, "generate")).toContain("text-to-image");
    expect(krea2PresetIssue({ performance: KREA_DRAFT }, "edit")).toContain("text-to-image");
    expect(krea2PresetIssue({ performance: KREA_RECOMMENDED, input_image: "source.png" }, "edit")).toBeNull();
  });
  it("exposes the existing missing-component download action for a fast preset", () => {
    const model = "../diffusion_models/krea2_turbo_fp8_scaled.safetensors";
    const readiness = computeGenerateReadiness({ workerReady: true, generating: false, studioMode: "generate",
      engineState: "ready", engineLabel: "Ready", model, prompt: "A teapot", modelDependenciesReady: false,
      missingCompanionCount: 1, settings: { model, performance: KREA_FAST } });
    expect(readiness).toMatchObject({ ok: false, missingCompanions: true, companionBlockedOnly: true });
  });
  it("honors an explicit canvas change after High Resolution without hidden resizing", () => {
    expect(krea2AspectPatch({ performance: KREA_HIGH_RESOLUTION, width: 2048, height: 2048 }, "1024x1024"))
      .toEqual({ aspect_ratio: "1024x1024", width: undefined, height: undefined, performance: KREA_RECOMMENDED });
    expect(krea2AspectPatch({ performance: KREA_FAST }, "1536x1024").performance).toBeUndefined();
  });
});
