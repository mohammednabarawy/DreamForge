import type { ReferenceRole } from "./referenceRole";
import { inferReferenceRole, isReferenceRole } from "./referenceRole";
import type { GenerationSettings } from "./tauri-api";
import type { StudioMode } from "./model-selection";

export type ReferenceSlot = {
  path: string;
  role: ReferenceRole;
  weight?: number;
  stop_at?: number;
  structure_type?: string;
  character_id?: string;
  character_region?: "auto" | "left" | "center" | "right";
  face_index?: number;
};

export const MAX_REFERENCE_SLOTS = 10;
export const DEFAULT_SLOT_WEIGHT = 0.75;
export const DEFAULT_SLOT_STOP_AT = 1.0;

export type ReferenceSlotMixIssue = {
  code: string;
  message: string;
};

function clamp(value: number, min: number, max: number, fallback: number): number {
  if (!Number.isFinite(value)) return fallback;
  return Math.max(min, Math.min(max, value));
}

export function normalizeReferenceSlot(raw: Partial<ReferenceSlot>): ReferenceSlot | null {
  const path = (raw.path ?? "").trim();
  if (!path) return null;
  const role = (raw.role ?? "image_prompt") as ReferenceRole;
  const faceIndex = Number(raw.face_index);
  return {
    path,
    role,
    weight: clamp(raw.weight ?? DEFAULT_SLOT_WEIGHT, 0, 2, DEFAULT_SLOT_WEIGHT),
    stop_at: clamp(raw.stop_at ?? DEFAULT_SLOT_STOP_AT, 0, 1, DEFAULT_SLOT_STOP_AT),
    structure_type: raw.structure_type?.trim() || undefined,
    character_id: raw.character_id?.trim().slice(0, 40) || undefined,
    character_region: raw.character_id
      ? (["auto", "left", "center", "right"].includes(raw.character_region ?? "auto")
          ? raw.character_region ?? "auto"
          : "auto")
      : undefined,
    face_index: Number.isInteger(faceIndex) && faceIndex >= 0 ? faceIndex : undefined,
  };
}

export function legacySlotFromSettings(
  settings: GenerationSettings,
  studioMode: StudioMode = "generate",
): ReferenceSlot | null {
  const role = inferReferenceRole(settings, studioMode);
  const path =
    settings.reference_image?.trim() ||
    settings.input_image?.trim() ||
    settings.upscale_image?.trim() ||
    "";
  if (!path || !role) return null;
  const slot: ReferenceSlot = {
    path,
    role,
    weight: settings.reference_weight ?? settings.edit_strength ?? DEFAULT_SLOT_WEIGHT,
    stop_at: settings.cn_stop ?? DEFAULT_SLOT_STOP_AT,
  };
  if (role === "structure") {
    slot.structure_type = settings.cn_type ?? "canny";
  }
  return slot;
}

export function coerceReferenceSlots(
  settings: GenerationSettings,
  studioMode: StudioMode = "generate",
  maxSlots: number = MAX_REFERENCE_SLOTS,
): ReferenceSlot[] {
  const raw = settings.references ?? [];
  const fromArray = raw
    .map((item) => normalizeReferenceSlot(item))
    .filter((item): item is ReferenceSlot => Boolean(item))
    .slice(0, maxSlots);
  if (fromArray.length) return fromArray;
  const legacy = legacySlotFromSettings(settings, studioMode);
  return legacy ? [legacy] : [];
}

export function syncLegacyFromPrimarySlot(
  settings: GenerationSettings,
  slots: ReferenceSlot[],
): Partial<GenerationSettings> {
  const primary = slots[0];
  if (!primary) {
    return {
      input_image: undefined,
      reference_image: undefined,
      reference_role: undefined,
      upscale_image: undefined,
    };
  }
  const patch: Partial<GenerationSettings> = {
    references: slots,
    reference_role: primary.role,
    reference_weight: primary.weight,
    cn_stop: primary.stop_at,
  };
  if (primary.role === "image_prompt") {
    patch.reference_image = primary.path;
    patch.input_image = undefined;
    patch.workflow_mode = "ipadapter";
  } else if (primary.role === "restyle") {
    patch.input_image = primary.path;
    patch.reference_image = primary.path;
    patch.edit_strength = primary.weight ?? settings.edit_strength;
    patch.workflow_mode = "generate";
  } else if (primary.role === "structure") {
    patch.reference_image = primary.path;
    patch.input_image = undefined;
    patch.cn_selection = "Custom...";
    patch.cn_type = primary.structure_type ?? "canny";
    patch.cn_strength = primary.weight ?? 1;
    patch.workflow_mode = "controlnet";
  } else if (primary.role === "upscale") {
    patch.upscale_image = primary.path;
    patch.input_image = undefined;
  } else if (primary.role === "inpaint") {
    patch.input_image = primary.path;
  } else {
    patch.input_image = primary.path;
    patch.reference_image = primary.path;
  }
  return patch;
}

export function normalizeReferenceSettings(
  settings: GenerationSettings,
  studioMode: StudioMode = "generate",
): GenerationSettings {
  const slots = coerceReferenceSlots(settings, studioMode);
  if (!slots.length) return settings;
  if (isReferenceRole(settings.reference_role) && slots[0].role !== settings.reference_role) {
    slots[0] = { ...slots[0], role: settings.reference_role };
  }
  return { ...settings, ...syncLegacyFromPrimarySlot(settings, slots) };
}

export function validateReferenceSlotMix(
  slots: ReferenceSlot[],
  maxSlots: number = MAX_REFERENCE_SLOTS,
): ReferenceSlotMixIssue | null {
  if (slots.length > maxSlots) {
    return {
      code: "too_many_slots",
      message: `At most ${maxSlots} reference slots are supported.`,
    };
  }
  const roles = slots.map((s) => s.role);
  const structure = roles.filter((r) => r === "structure").length;
  // restyle (img2img) and source_edit (Kontext/Qwen) are both single base
  // images. A base may combine with extra image-prompt references (img2img /
  // edit + IP-Adapter or Kontext reference latents is valid), but two base
  // images make no sense and base + ControlNet has no defined composition.
  const base = roles.filter((r) => r === "restyle" || r === "source_edit").length;
  if (base > 1) {
    return {
      code: "multi_base",
      message: "Only one source / base image is supported.",
    };
  }
  if (structure > 1) {
    return {
      code: "multi_structure",
      message: "Only one structure slot is supported.",
    };
  }
  if (base > 0 && structure > 0) {
    return {
      code: "base_structure_mixed",
      message: "Source / base cannot combine with a structure slot.",
    };
  }
  return null;
}

export function resolveReferenceComposition(slots: ReferenceSlot[]): {
  mode: string;
  ipadapterSlots?: ReferenceSlot[];
  structureSlot?: ReferenceSlot;
} {
  const ipa = slots.filter((s) => s.role === "image_prompt");
  const structure = slots.filter((s) => s.role === "structure");
  const base = slots.filter(
    (s) => s.role === "restyle" || s.role === "source_edit",
  );
  // A restyle/source base keeps the workflow on img2img/Kontext/edit; any extra
  // image-prompt slots ride along as reference latents handled per-model.
  if (base.length) {
    return ipa.length
      ? { mode: "base_reference", ipadapterSlots: ipa }
      : { mode: base[0].role };
  }
  if (ipa.length && structure.length) {
    return {
      mode: "ipadapter_controlnet",
      ipadapterSlots: ipa,
      structureSlot: structure[0],
    };
  }
  if (ipa.length > 1) return { mode: "ipadapter_multi", ipadapterSlots: ipa };
  if (ipa.length === 1) return { mode: "ipadapter", ipadapterSlots: ipa };
  if (structure.length) return { mode: "controlnet", structureSlot: structure[0] };
  return { mode: slots[0]?.role ?? "none" };
}

export function patchPrimaryReferenceSlot(
  settings: GenerationSettings,
  slot: ReferenceSlot,
  studioMode: StudioMode = "generate",
): Partial<GenerationSettings> {
  const slots = [...coerceReferenceSlots(settings, studioMode)];
  if (slots.length) slots[0] = slot;
  else slots.push(slot);
  return syncLegacyFromPrimarySlot(settings, slots);
}

/**
 * Resolve role conflicts in favour of the user's latest pick instead of
 * rejecting it. A plain `restyle` (img2img) base cannot combine with a
 * `structure` slot, but an `image_prompt` base can (IP-Adapter + ControlNet
 * hybrid), so promote restyle → image_prompt whenever a structure slot is
 * present. This lets "face + structure" compose correctly.
 */
export function reconcileSlotRoles(slots: ReferenceSlot[]): ReferenceSlot[] {
  if (!slots.some((s) => s.role === "structure")) return slots;
  return slots.map((s) =>
    s.role === "restyle" ? { ...s, role: "image_prompt" as ReferenceRole } : s,
  );
}

export function appendReferenceSlot(
  settings: GenerationSettings,
  slot: ReferenceSlot,
  studioMode: StudioMode = "generate",
  maxSlots: number = MAX_REFERENCE_SLOTS,
): Partial<GenerationSettings> | null {
  const slots = [...coerceReferenceSlots(settings, studioMode, maxSlots)];
  if (slots.length >= maxSlots) return null;
  if (slots.some((item) => item.path === slot.path)) return null;
  slots.push(slot);
  const reconciled = reconcileSlotRoles(slots);
  const issue = validateReferenceSlotMix(reconciled, maxSlots);
  if (issue) return null;
  return syncLegacyFromPrimarySlot(settings, reconciled);
}

export function updateReferenceSlotAt(
  settings: GenerationSettings,
  index: number,
  patch: Partial<ReferenceSlot>,
  studioMode: StudioMode = "generate",
  maxSlots: number = MAX_REFERENCE_SLOTS,
): Partial<GenerationSettings> | null {
  const slots = [...coerceReferenceSlots(settings, studioMode, maxSlots)];
  if (index < 0 || index >= slots.length) return null;
  const merged = normalizeReferenceSlot({ ...slots[index], ...patch });
  if (!merged) return null;
  slots[index] = merged;
  const reconciled = reconcileSlotRoles(slots);
  const issue = validateReferenceSlotMix(reconciled, maxSlots);
  if (issue) return null;
  return syncLegacyFromPrimarySlot(settings, reconciled);
}

export function removeReferenceSlotAt(
  settings: GenerationSettings,
  index: number,
  studioMode: StudioMode = "generate",
  maxSlots: number = MAX_REFERENCE_SLOTS,
): Partial<GenerationSettings> {
  const slots = [...coerceReferenceSlots(settings, studioMode, maxSlots)];
  slots.splice(index, 1);
  if (!slots.length) {
    return {
      references: undefined,
      input_image: undefined,
      reference_image: undefined,
      reference_role: undefined,
      upscale_image: undefined,
      reference_images: undefined,
    };
  }
  return syncLegacyFromPrimarySlot(settings, slots);
}

export function moveReferenceSlot(
  settings: GenerationSettings,
  index: number,
  direction: -1 | 1,
  studioMode: StudioMode = "generate",
  maxSlots: number = MAX_REFERENCE_SLOTS,
): Partial<GenerationSettings> | null {
  const slots = [...coerceReferenceSlots(settings, studioMode, maxSlots)];
  const target = index + direction;
  if (index < 1 || target < 1 || target >= slots.length) return null;
  [slots[index], slots[target]] = [slots[target], slots[index]];
  return syncLegacyFromPrimarySlot(settings, slots);
}

export function applyReferencesAtSubmit(
  settings: GenerationSettings,
  studioMode: StudioMode = "generate",
  modelFamily = "",
): GenerationSettings {
  const normalized = normalizeReferenceSettings(settings, studioMode);
  const slots = coerceReferenceSlots(normalized, studioMode);
  if (studioMode === "generate" && modelFamily === "qwen_image_2.1" &&
      (slots[0]?.role === "image_prompt" || slots[0]?.role === "restyle")) {
    // Qwen's T2I graph has no image inputs. Reference-guided generation must
    // use its multi-image edit encoder, even though the user stays in Create.
    return {
      ...normalized,
      references: slots,
      reference_role: slots[0].role,
      reference_image: slots[0].path,
      input_image: slots[0].path,
      workflow_mode: "edit",
      edit_type: "qwen_edit",
      cn_selection: "None",
      cn_type: "None",
    };
  }
  const composition = resolveReferenceComposition(slots);
  if (composition.mode === "ipadapter_controlnet") {
    return {
      ...normalized,
      workflow_mode: "ipadapter_controlnet",
      cn_selection: "Custom...",
      cn_type: composition.structureSlot?.structure_type ?? normalized.cn_type ?? "canny",
      cn_strength: composition.structureSlot?.weight ?? normalized.cn_strength ?? 1,
      cn_stop: composition.structureSlot?.stop_at ?? normalized.cn_stop ?? DEFAULT_SLOT_STOP_AT,
    };
  }
  if (composition.mode === "ipadapter_multi") {
    return { ...normalized, workflow_mode: "ipadapter" };
  }
  return normalized;
}

export function slotSupportsWeightControls(role: ReferenceRole): boolean {
  return role === "image_prompt" || role === "structure";
}

export function slotSupportsStopAt(role: ReferenceRole): boolean {
  return role === "image_prompt" || role === "structure";
}
