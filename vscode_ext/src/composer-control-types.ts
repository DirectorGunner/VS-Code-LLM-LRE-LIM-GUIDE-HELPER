/** Shared contracts for the host-owned composer control surface. */

import type {
  AuthMode,
  CapabilityModelView,
  ComposerChoiceView,
  ComposerRuntimePlatform,
  ComposerRuntimeRunState,
  EngineCapabilityView,
  LocalPlatformCapabilityView,
  LocalRuntimeActivity,
  PermissionMode,
  ProfileSelection,
  ProviderTargetView,
} from "./webviewProtocol";

export const COMPOSER_SHORT_LIST_LIMIT = 7 as const;
export const COMPOSER_PROFILE_OTHER_LIMIT = 5 as const;
export const COMPOSER_MRU_LIMIT = 50;
export const COMPOSER_PROFILE_NAME_LIMIT = 48;

export type ComposerProfileAuthMode = Extract<AuthMode, "subscription" | "api-key">;

export interface ComposerMruState {
  services: string[];
  modelsByService: Record<string, string[]>;
}

export interface ComposerNamedProfile {
  id: string;
  serviceValue: string;
  name: string;
  authMode: ComposerProfileAuthMode;
  createdAt?: number;
  updatedAt?: number;
  lastUsedAt?: number;
}

export interface ComposerPersistedState {
  version: 1;
  mru: ComposerMruState;
  profiles: ComposerNamedProfile[];
  selectedProfileByService: Record<string, string>;
}

export interface ComposerChartInput {
  capabilities: readonly EngineCapabilityView[];
  providerTargets: readonly ProviderTargetView[];
  selectedEngine: string;
  selectedProviderTargetId?: string;
  selectedProfile: ProfileSelection;
  selectorsLocked: boolean;
  localRuntimeStates?: Partial<Record<ComposerRuntimePlatform, ComposerRuntimeRunState>>;
  localRuntimeActivity?: LocalRuntimeActivity;
  state?: Partial<ComposerPersistedState>;
}

export interface ComposerSelectionResolution {
  engine: string;
  targetId?: string;
  profile: ProfileSelection;
  serviceValue: string;
  modelValue?: string;
  namedProfileId?: string;
}

export interface ComposerProfileCreationTarget {
  serviceValue: string;
  serviceLabel: string;
  authModes: ComposerProfileAuthMode[];
}

export interface ServiceChoice extends ComposerChoiceView {
  engineId: string;
  targetId?: string;
  platform?: LocalPlatformCapabilityView;
  drivable: boolean;
  availabilityState: string;
  availabilityCode?: string;
  availabilityMessage?: string;
  models: CapabilityModelView[];
  defaultModel?: string;
  defaultReasoningEffort?: string;
  authModes: AuthMode[];
  permissionModes: PermissionMode[];
  maxTurns?: { min: number; default: number; max: number };
  providerDefaultPreflight: boolean;
  local: boolean;
}
