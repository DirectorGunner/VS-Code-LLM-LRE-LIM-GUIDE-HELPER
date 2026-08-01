/** Secret-safe extension-host adapter for workspace-isolated encrypted composer Profile state. */

import { kaizenStdinCommand } from "./kaizenCli";
import type { ComposerPersistedState } from "./composerControlChart";

export type ComposerProfileStoreRunner = typeof kaizenStdinCommand;

export interface ComposerProfileConflictResolution {
  importedId: string;
  choice: "existing" | "imported";
  existingId?: string;
}

export class ComposerProfileStoreClient {
  constructor(
    private readonly kaizenRoot: string,
    private readonly workspaceRoot: string,
    private readonly python: () => string,
    private readonly run: ComposerProfileStoreRunner = kaizenStdinCommand,
  ) {}

  async load(): Promise<unknown> {
    const reply = await this.request({ action: "load" });
    return reply.state;
  }

  async save(state: ComposerPersistedState): Promise<void> {
    await this.request({ action: "save", state });
  }

  async exportBundle(destinationPath: string, passphrase: string, allowOverwrite: boolean): Promise<Record<string, unknown>> {
    return this.request({ action: "export", destinationPath, passphrase, allowOverwrite }, 120000);
  }

  async inspectBundle(sourcePath: string, passphrase: string): Promise<Record<string, unknown>> {
    return this.request({ action: "inspect-import", sourcePath, passphrase }, 120000);
  }

  async importBundle(
    sourcePath: string,
    passphrase: string,
    conflictResolutions: ComposerProfileConflictResolution[],
  ): Promise<Record<string, unknown>> {
    return this.request({ action: "import", sourcePath, passphrase, conflictPolicy: "resolve", conflictResolutions }, 120000);
  }

  private async request(request: Record<string, unknown>, timeoutMs = 30000): Promise<Record<string, unknown>> {
    const reply = await this.run(
      this.kaizenRoot,
      this.python(),
      "profile-store",
      request,
      timeoutMs,
      { KAIZEN_REPO_ROOT: this.workspaceRoot },
    );
    if (reply.status === "OK") return reply;
    const code = typeof reply.code === "string" ? reply.code : "DENIED_PROFILE_STATE_UNAVAILABLE";
    const action = typeof reply.required_action === "string" ? `: ${reply.required_action}` : "";
    throw new Error(`${code}${action}`);
  }
}
