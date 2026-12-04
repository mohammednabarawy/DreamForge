import type { GenerationSettings } from "./tauri-api";
import { isCustomPerformance } from "./generationSettingsUi";

export const KREA_RECOMMENDED = "Krea Turbo";
export const KREA_HIGH_RESOLUTION = "Krea High Resolution";
export const KREA_FAST = "Krea Fast";
export const KREA_DRAFT = "Krea Draft";
export const KREA_PRESETS: Record<string, { label: string; steps: number; hint: string }> = {
  [KREA_RECOMMENDED]: { label: "Turbo — Recommended", steps: 8, hint: "Official 8-step Turbo sampling, CFG 1, Euler / Simple." },
  [KREA_HIGH_RESOLUTION]: { label: "Turbo — High Resolution", steps: 8, hint: "8 steps with a 2048px long edge. Uses more memory; keeps the canvas aspect ratio." },
  [KREA_FAST]: { label: "Fast — 4 Steps", steps: 4, hint: "Text-to-image with the 4-step LoRA. Missing adapter? Generate opens the component download prompt." },
  [KREA_DRAFT]: { label: "Draft — 2 Steps", steps: 2, hint: "Quick text-to-image previews with the 2-step LoRA. Missing adapter? Generate opens the component download prompt." },
};

export function isKrea2Turbo(model?: string): boolean {
  const name = (model ?? "").toLowerCase().replace(/[-_]/g, "");
  return name.includes("krea2") && name.includes("turbo");
}

export function krea2Performance(performance?: string): string {
  if (isCustomPerformance(performance)) return "Custom...";
  return performance && KREA_PRESETS[performance] ? performance : KREA_RECOMMENDED;
}

export function krea2PresetPatch(settings: GenerationSettings, performance: string): Partial<GenerationSettings> {
  const preset = KREA_PRESETS[performance];
  if (!preset) return { performance };
  const patch: Partial<GenerationSettings> = {
    performance, steps: preset.steps, cfg_scale: 1, sampler: "euler", scheduler: "simple", clip_skip: 1,
  };
  if (performance === KREA_HIGH_RESOLUTION) {
    const parts = (settings.aspect_ratio ?? "1024x1024").split(/[x×]/).map(Number);
    const width = settings.width || parts[0] || 1024;
    const height = settings.height || parts[1] || 1024;
    const scale = 2048 / Math.max(width, height);
    const w = Math.max(16, Math.round(width * scale / 16) * 16);
    const h = Math.max(16, Math.round(height * scale / 16) * 16);
    Object.assign(patch, { aspect_ratio: `${w}x${h}`, width: undefined, height: undefined });
  }
  return patch;
}

export function krea2PresetIssue(settings: GenerationSettings, studioMode: string): string | null {
  if (![KREA_FAST, KREA_DRAFT].includes(settings.performance ?? "")) return null;
  const hasImage = Boolean(settings.input_image || settings.reference_image || settings.reference_images?.length ||
    settings.references?.some(r => r.path?.trim()) || settings.inpaint_mask_path || settings.upscale_image);
  return studioMode !== "generate" || hasImage
    ? "Fast/Draft presets are for text-to-image. Choose Turbo — Recommended or Custom for edits and references."
    : null;
}

/** An explicit canvas choice replaces the bundled High Resolution size. */
export function krea2AspectPatch(settings: GenerationSettings, aspect: string): Partial<GenerationSettings> {
  return { aspect_ratio: aspect, width: undefined, height: undefined,
    ...(settings.performance === KREA_HIGH_RESOLUTION ? { performance: KREA_RECOMMENDED } : {}) };
}
