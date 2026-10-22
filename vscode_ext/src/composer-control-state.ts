/** Bounded persistence and named-profile state for composer controls. */

import {
  COMPOSER_MRU_LIMIT,
  COMPOSER_PROFILE_NAME_LIMIT,
  type ComposerMruState,
  type ComposerNamedProfile,
  type ComposerPersistedState,
  type ComposerProfileAuthMode,
} from "./composer-control-types";

const EMPTY_STATE: ComposerPersistedState = {
  version: 1,
  mru: { services: [], modelsByService: {} },
  profiles: [],
  selectedProfileByService: {},
};

/** Remove controls, invisible directionality, repeated whitespace, and excess code points from a display-only name. */
export function sanitizeComposerProfileName(value: unknown): string {
  if (typeof value !== "string") return "";
  const visible = value.normalize("NFKC")
    .replace(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u206f]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return Array.from(visible).slice(0, COMPOSER_PROFILE_NAME_LIMIT).join("");
}

/** Sanitize persisted composer metadata without admitting unknown shapes, invalid auth, or unbounded arrays. */
export function normalizeComposerState(value: unknown): ComposerPersistedState {
  if (!value || typeof value !== "object" || Array.isArray(value)) return cloneState(EMPTY_STATE);
  const source = value as Record<string, unknown>;
  const mru = normalizeComposerMru(source.mru);
  const profiles = Array.isArray(source.profiles)
    ? source.profiles.flatMap((candidate): ComposerNamedProfile[] => {
      if (!candidate || typeof candidate !== "object" || Array.isArray(candidate)) return [];
      const row = candidate as Record<string, unknown>;
      const id = cleanId(row.id);
      const serviceValue = cleanId(row.serviceValue);
      const name = sanitizeComposerProfileName(row.name);
      const authMode = profileAuthMode(row.authMode);
      const createdAt = cleanTimestamp(row.createdAt);
      const updatedAt = cleanTimestamp(row.updatedAt);
      const lastUsedAt = cleanTimestamp(row.lastUsedAt);
      return id && serviceValue && name && authMode ? [{
        id, serviceValue, name, authMode,
        ...(createdAt !== undefined ? { createdAt } : {}),
        ...(updatedAt !== undefined ? { updatedAt } : {}),
        ...(lastUsedAt !== undefined ? { lastUsedAt } : {}),
      }] : [];
    }).filter((profile, index, all) => all.findIndex((entry) => entry.id === profile.id) === index).slice(0, COMPOSER_MRU_LIMIT)
    : [];
  const selectedProfileByService: Record<string, string> = {};
  if (source.selectedProfileByService && typeof source.selectedProfileByService === "object" && !Array.isArray(source.selectedProfileByService)) {
    for (const [serviceValue, profileId] of Object.entries(source.selectedProfileByService as Record<string, unknown>).slice(0, COMPOSER_MRU_LIMIT)) {
      const cleanService = cleanId(serviceValue);
      const cleanProfile = cleanId(profileId);
      if (cleanService && cleanProfile && profiles.some((profile) => profile.id === cleanProfile && profile.serviceValue === cleanService)) {
        selectedProfileByService[cleanService] = cleanProfile;
      }
    }
  }
  return { version: 1, mru, profiles, selectedProfileByService };
}

/** Sanitize one candidate, reject service-local duplicate names, and select the accepted profile. */
export function addComposerNamedProfile(
  state: ComposerPersistedState,
  candidate: ComposerNamedProfile,
): { state: ComposerPersistedState; profile?: ComposerNamedProfile; error?: "invalid" | "duplicate" } {
  const current = normalizeComposerState(state);
  const id = cleanId(candidate.id);
  const serviceValue = cleanId(candidate.serviceValue);
  const name = sanitizeComposerProfileName(candidate.name);
  const authMode = profileAuthMode(candidate.authMode);
  if (!id || !serviceValue || !name || !authMode) return { state: current, error: "invalid" };
  const duplicate = current.profiles.some((profile) =>
    profile.serviceValue === serviceValue && profile.name.localeCompare(name, undefined, { sensitivity: "accent" }) === 0);
  if (duplicate) return { state: current, error: "duplicate" };
  const now = Date.now();
  const createdAt = cleanTimestamp(candidate.createdAt) ?? now;
  const updatedAt = cleanTimestamp(candidate.updatedAt) ?? createdAt;
  const lastUsedAt = cleanTimestamp(candidate.lastUsedAt) ?? now;
  const profile: ComposerNamedProfile = { id, serviceValue, name, authMode, createdAt, updatedAt, lastUsedAt };
  return {
    profile,
    state: {
      ...current,
      profiles: [...current.profiles, profile].slice(-COMPOSER_MRU_LIMIT),
      selectedProfileByService: { ...current.selectedProfileByService, [serviceValue]: id },
    },
  };
}

/** Record the exact selection in bounded MRU metadata and retain one selected named profile per service. */
export function rememberComposerState(
  state: ComposerPersistedState,
  serviceValue: string | undefined,
  modelValue: string | undefined,
  namedProfileId?: string,
): ComposerPersistedState {
  const current = normalizeComposerState(state);
  const mru = rememberComposerSelection(current.mru, serviceValue, modelValue);
  const selectedProfileByService = { ...current.selectedProfileByService };
  let profiles = current.profiles;
  if (serviceValue && namedProfileId && current.profiles.some((profile) => profile.id === namedProfileId && profile.serviceValue === serviceValue)) {
    selectedProfileByService[serviceValue] = namedProfileId;
    const usedAt = Date.now();
    profiles = current.profiles.map((profile) => profile.id === namedProfileId ? { ...profile, lastUsedAt: usedAt } : profile);
  }
  return { ...current, mru, profiles, selectedProfileByService };
}

/** Sanitize bounded MRU metadata alone for focused tests and migrations. */
export function normalizeComposerMru(value: unknown): ComposerMruState {
  if (!value || typeof value !== "object" || Array.isArray(value)) return { services: [], modelsByService: {} };
  const source = value as Record<string, unknown>;
  const services = cleanIds(source.services);
  const modelsByService: Record<string, string[]> = {};
  if (source.modelsByService && typeof source.modelsByService === "object" && !Array.isArray(source.modelsByService)) {
    for (const [service, models] of Object.entries(source.modelsByService as Record<string, unknown>).slice(0, COMPOSER_MRU_LIMIT)) {
      if (!cleanId(service)) continue;
      modelsByService[service] = cleanIds(models);
    }
  }
  return { services, modelsByService };
}

/** Move one exact selection to the front while retaining bounded recency for later short-list projections. */
export function rememberComposerSelection(
  state: ComposerMruState,
  serviceValue: string | undefined,
  modelValue: string | undefined,
): ComposerMruState {
  const services = serviceValue ? moveFirst(state.services, serviceValue) : [...state.services];
  const modelsByService = Object.fromEntries(Object.entries(state.modelsByService).map(([key, values]) => [key, [...values]]));
  if (serviceValue && modelValue) modelsByService[serviceValue] = moveFirst(modelsByService[serviceValue] ?? [], modelValue);
  return { services, modelsByService };
}

export function profileAuthMode(value: unknown): ComposerProfileAuthMode | undefined {
  return value === "subscription" || value === "api-key" ? value : undefined;
}

/** Newest-used Profiles lead the five-entry secondary list; stable names break timestamp ties. */
export function compareProfileRecency(left: ComposerNamedProfile, right: ComposerNamedProfile): number {
  return (right.lastUsedAt ?? 0) - (left.lastUsedAt ?? 0)
    || (right.updatedAt ?? 0) - (left.updatedAt ?? 0)
    || (right.createdAt ?? 0) - (left.createdAt ?? 0)
    || left.name.localeCompare(right.name)
    || left.id.localeCompare(right.id);
}

/** Accept only finite positive epoch-millisecond values within the JavaScript Date range. */
function cleanTimestamp(value: unknown): number | undefined {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0 && value <= 8_640_000_000_000_000
    ? value
    : undefined;
}

function cloneState(value: ComposerPersistedState): ComposerPersistedState {
  return {
    version: 1,
    mru: { services: [...value.mru.services], modelsByService: Object.fromEntries(Object.entries(value.mru.modelsByService).map(([key, models]) => [key, [...models]])) },
    profiles: value.profiles.map((profile) => ({ ...profile })),
    selectedProfileByService: { ...value.selectedProfileByService },
  };
}

function cleanId(value: unknown): string | undefined { return typeof value === "string" && value.length > 0 && value.length <= 512 && value === value.trim() ? value : undefined; }

function cleanIds(value: unknown): string[] { return Array.isArray(value) ? unique(value.flatMap((entry) => cleanId(entry) ?? [])).slice(0, COMPOSER_MRU_LIMIT) : []; }

export function unique(values: readonly string[]): string[] { return [...new Set(values)]; }

function moveFirst(values: readonly string[], value: string): string[] { return [value, ...values.filter((entry) => entry !== value)].slice(0, COMPOSER_MRU_LIMIT); }
