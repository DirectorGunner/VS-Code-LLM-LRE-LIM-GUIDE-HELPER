/** Trusted process-first llama.cpp discovery; every OS observation stays in the shared Python gate. */

import { kaizenStdinCommand } from "./kaizenCli";
import type { LocalRuntimeProfile } from "./localRuntimeProfiles";
import { probeLocalRuntimeCatalog, type LocalRuntimeCatalogProbe } from "./localRuntimeTerminal";

type RuntimeRead = typeof kaizenStdinCommand;

export function processFirstRuntimeCatalog(
  repoRoot: string,
  python: () => string,
  read: RuntimeRead = kaizenStdinCommand,
): LocalRuntimeCatalogProbe {
  return async (profile: LocalRuntimeProfile, timeoutMs: number): Promise<boolean> => {
    if (profile.platform !== "llama.cpp") return probeLocalRuntimeCatalog(profile, timeoutMs);
    // Resolve the interpreter at each call: revoking workspace trust blocks the bridge immediately.
    const response = await read(repoRoot, python(), "runtime-availability", {
      selection_id: profile.selectionId,
      base_url: profile.baseUrl,
      executable_sha256: profile.sha256,
    }, Math.max(timeoutMs, 5_000));
    return response.status === "OK" && response.state === "ready" && response.selection_id === profile.selectionId;
  };
}
