/** Capability catalog and immutable-at-run-start profile selection state. */

import { canonicalCapabilities, canonicalEngine, defaultProfile, normalizeProfile } from "./capabilityCatalog";
import type { ConversationProfile, EngineCapability, ProviderTargetCapability } from "./sessionClient";
import type { ProfileSelection } from "./webviewProtocol";

const DEFAULT_PROFILE: ConversationProfile = { permission_mode: "plan", auth_mode: "none" };

export interface CatalogUpdate {
  recovered: boolean;
  unavailableModel: boolean;
}

export interface ProfileChange {
  changed: boolean;
  unavailableModel: boolean;
}

/** Owns canonical capability rows, the pending profile selection, and durable-profile attestation state. */
export class ConversationProfileState {
  private entries: EngineCapability[] = [];
  private targets: ProviderTargetCapability[] = [];
  private targetId: string | undefined;
  private engine = "local_llm";
  private profile: ConversationProfile = { ...DEFAULT_PROFILE };
  private failed = false;
  private attested = false;

  /** Return the immutable-by-convention canonical capability catalog for lookup and renderer projection. */
  capabilities(): readonly EngineCapability[] { return this.entries; }

  /** Return producer-ordered direct provider surfaces without grouping by engine or vendor. */
  providerTargets(): readonly ProviderTargetCapability[] { return this.targets; }

  /** Return the host-confirmed direct surface identity, if the daemon advertised the additive catalog. */
  selectedProviderTargetId(): string | undefined { return this.targetId; }

  /** Return the selected direct provider surface. */
  selectedProviderTarget(): ProviderTargetCapability | undefined { return this.targets.find((target) => target.id === this.targetId); }

  /** Return the currently selected canonical engine identifier. */
  selectedEngine(): string { return this.engine; }

  /** Return a defensive copy of the pending or active conversation profile. */
  selectedProfile(): ConversationProfile { return { ...this.profile }; }

  /** Return the selected or explicitly named capability, if the daemon advertised it. */
  capability(engine = this.engine): EngineCapability | undefined { return this.entries.find((entry) => entry.id === engine); }

  /** True while any engine or local platform descriptor still advertises a 'discovering' placeholder. */
  discovering(): boolean {
    return this.entries.some((entry) =>
      entry.availability.state === "discovering" ||
      (entry.platforms ?? []).some((platform) => platform.availability.state === "discovering"),
    ) || this.targets.some((target) => target.availability.state === "discovering" || target.observation.state === "discovering");
  }

  /** Record capability discovery failure while retaining the last-good catalog and selection. */
  markDiscoveryFailed(): void { this.failed = true; }

  /** Return whether the last capability discovery attempt failed. */
  discoveryFailed(): boolean { return this.failed; }

  /** Replace the catalog, preserve valid prior selection, and report stale-model drift without mutating a locked profile. */
  updateCatalog(
    rawEngines: readonly EngineCapability[],
    selectorsLocked: boolean,
    rawTargets: readonly ProviderTargetCapability[] = [],
  ): CatalogUpdate {
    const recovered = this.failed;
    this.failed = false;
    const previousCapabilities = this.entries;
    const previousTargets = this.targets;
    const previousTargetId = this.targetId;
    const previousEngine = canonicalEngine(this.engine);
    const previousProfile = { ...this.profile };
    this.entries = canonicalCapabilities(rawEngines);
    this.targets = rawTargets.map((target) => ({
      ...target,
      availability: { ...target.availability },
      observation: { ...target.observation },
      models: target.models.map((model) => ({ ...model, reasoning_efforts: [...(model.reasoning_efforts ?? [])] })),
    }));
    if (selectorsLocked && previousTargetId && !this.targets.some((target) => target.id === previousTargetId)) {
      const prior = previousTargets.find((target) => target.id === previousTargetId);
      if (prior) {
        this.targets.push({
          ...prior,
          drivable: false,
          availability: { state: "unavailable", code: "DENIED_PROVIDER_TARGET_UNAVAILABLE", message: `${prior.label} is no longer advertised; use Detect Services or select another provider` },
          observation: { state: "unavailable", code: "DENIED_PROVIDER_TARGET_UNAVAILABLE", message: `${prior.label} is no longer advertised` },
        });
      }
    }
    if (selectorsLocked) this.retainUnavailableSelection(previousCapabilities, previousEngine, previousProfile);
    this.engine = previousEngine;
    const engineStillPresent = this.entries.some((entry) => entry.id === this.engine);
    if (!engineStillPresent && !selectorsLocked) this.engine = this.entries[0]?.id ?? "local_llm";
    let unavailableModel = false;
    if (!selectorsLocked) {
      const capability = this.capability();
      if (capability) {
        this.profile = engineStillPresent && previousCapabilities.length > 0 ? normalizeProfile(capability, previousProfile) : defaultProfile(capability);
        this.targetId = this.retainTargetId(previousTargetId);
        const target = this.selectedProviderTarget();
        if (target) this.profile = normalizeTargetProfile(capability, this.profile, target);
        unavailableModel = capability.id === "claude" && !!previousProfile.model && !(target?.models ?? capability.models).some((entry) => entry.id === previousProfile.model);
      }
    } else if (previousTargetId && this.targets.some((target) => target.id === previousTargetId)) {
      this.targetId = previousTargetId;
    }
    return { recovered, unavailableModel };
  }

  /** Keep a disappeared active/staged Provider visibly selected while making every attempted send fail closed. */
  private retainUnavailableSelection(previous: readonly EngineCapability[], engine: string, profile: ConversationProfile): void {
    const prior = previous.find((entry) => canonicalEngine(entry.id) === engine);
    if (!prior) return;
    const currentIndex = this.entries.findIndex((entry) => entry.id === engine);
    if (currentIndex < 0) {
      this.entries.push({
        ...prior,
        id: engine,
        drivable: false,
        availability: { state: "unavailable", code: "DENIED_ENGINE_UNAVAILABLE", message: `${prior.label} is no longer advertised; use Detect Services or select another provider` },
      });
      return;
    }
    if (engine !== "local_llm" || !profile.platform) return;
    const priorPlatform = prior.platforms?.find((entry) => entry.id === profile.platform);
    const current = this.entries[currentIndex];
    if (!priorPlatform || current.platforms?.some((entry) => entry.id === profile.platform)) return;
    this.entries[currentIndex] = {
      ...current,
      platforms: [...(current.platforms ?? []), {
        ...priorPlatform,
        availability: { state: "unavailable", code: "DENIED_PLATFORM_UNAVAILABLE", message: `${priorPlatform.label} is no longer advertised; use Detect Services or select another provider` },
      }],
    };
  }

  /** Select a canonical engine/profile pair and report exact-model catalog drift; malformed engines leave state unchanged. */
  change(engine: string, profile: ProfileSelection, targetId?: string): ProfileChange {
    const normalizedEngine = canonicalEngine(engine);
    const capability = this.capability(normalizedEngine);
    if (!capability) return { changed: false, unavailableModel: false };
    const target = targetId ? this.targets.find((entry) => entry.id === targetId) : undefined;
    if (targetId && (!target || canonicalEngine(target.engine_id) !== normalizedEngine)) return { changed: false, unavailableModel: false };
    this.engine = normalizedEngine;
    this.targetId = target?.id ?? this.resolveTargetId(this.targetId);
    this.profile = target ? normalizeTargetProfile(capability, profile, target) : normalizeProfile(capability, profile);
    return { changed: true, unavailableModel: capability.id === "claude" && !!this.profile.model && !(target?.models ?? capability.models).some((entry) => entry.id === this.profile.model) };
  }

  /** Reset provider defaults and require an explicit Service choice for the next conversation. */
  reset(engine: string): boolean {
    const capability = this.capability(engine);
    if (!capability) return false;
    this.profile = defaultProfile(capability);
    this.targetId = undefined;
    return true;
  }

  /** Apply authoritative driven metadata without recanonicalizing a profile already attested by the daemon. */
  applyDriven(engine?: string, profile?: ConversationProfile, targetId?: string): void {
    if (engine) this.engine = engine;
    if (profile) {
      const capability = this.capability();
      const legacyPlatform = capability?.id === "local_llm" && !profile.platform
        ? capability.platforms?.find((entry) => entry.id === capability.default_platform)?.id
        : undefined;
      this.profile = { ...profile, ...(legacyPlatform ? { platform: legacyPlatform } : {}) };
    }
    const exactTarget = targetId && this.targets.some((target) => target.id === targetId && canonicalEngine(target.engine_id) === canonicalEngine(this.engine))
      ? targetId
      : undefined;
    this.targetId = exactTarget ?? this.resolveTargetId(undefined);
  }

  /** Replace the selected profile with a daemon-effective normalized profile after start or replay verification. */
  applyEffective(capability: EngineCapability, profile: ConversationProfile): void {
    const target = this.selectedProviderTarget();
    this.profile = target && target.provider_default_preflight !== true
      ? normalizeTargetProfile(capability, profile, target)
      : normalizeProfile(capability, profile);
  }

  /** Clear durable profile attestation before a new start crosses the daemon boundary. */
  beginStart(): void { this.attested = false; }

  /** Mark the active profile as verified by durable daemon events. */
  attest(): void { this.attested = true; }

  /** Return whether durable events verified the active profile identity. */
  durableAttested(): boolean { return this.attested; }

  /** Preserve one exact target; otherwise select only an unambiguous engine/platform match. */
  private retainTargetId(preferred: string | undefined): string | undefined {
    return preferred && this.targets.some((target) => target.id === preferred && canonicalEngine(target.engine_id) === canonicalEngine(this.engine))
      ? preferred
      : undefined;
  }

  /** Preserve one exact target; otherwise infer only for explicit legacy/durable profile application. */
  private resolveTargetId(preferred: string | undefined): string | undefined {
    const retained = this.retainTargetId(preferred);
    if (retained) return retained;
    const platform = this.profile.platform;
    const matches = this.targets.filter((target) =>
      canonicalEngine(target.engine_id) === canonicalEngine(this.engine) &&
      (targetPlatform(target) === undefined || targetPlatform(target) === platform),
    );
    return matches.length === 1 ? matches[0].id : undefined;
  }
}

/** Restrict a profile to one direct target's exact catalog and existing local platform wire identity. */
function normalizeTargetProfile(
  capability: EngineCapability,
  profile: ProfileSelection,
  target: ProviderTargetCapability,
): ConversationProfile {
  const requested = typeof profile.model === "string" && target.models.some((model) => model.id === profile.model)
    ? profile.model
    : target.default_model;
  const platform = targetPlatform(target);
  return normalizeProfile(capability, {
    ...profile,
    ...(platform ? { platform } : {}),
    model: requested,
  }, target.models);
}

function targetPlatform(target: ProviderTargetCapability): "ollama" | "openai_compatible" | "transformers" | undefined {
  return target.id === "ollama" ? "ollama" : target.id === "llama_cpp" ? "openai_compatible" : target.id === "transformers" ? "transformers" : undefined;
}
