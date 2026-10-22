/** Stable public facade for the host-owned composer control surface. */

export {
  COMPOSER_MRU_LIMIT,
  COMPOSER_PROFILE_NAME_LIMIT,
  COMPOSER_PROFILE_OTHER_LIMIT,
  COMPOSER_SHORT_LIST_LIMIT,
} from "./composer-control-types";
export type {
  ComposerChartInput,
  ComposerMruState,
  ComposerNamedProfile,
  ComposerPersistedState,
  ComposerProfileAuthMode,
  ComposerProfileCreationTarget,
  ComposerSelectionResolution,
} from "./composer-control-types";
export {
  addComposerNamedProfile,
  normalizeComposerMru,
  normalizeComposerState,
  rememberComposerSelection,
  rememberComposerState,
  sanitizeComposerProfileName,
} from "./composer-control-state";
export {
  buildComposerControlChart,
  composerFullChoices,
  composerProfileCreationTarget,
  composerSelectedServiceValue,
  resolveComposerSelection,
} from "./composer-control-projection";
