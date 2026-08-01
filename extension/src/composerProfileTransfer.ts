/** Native Profile import/export workflow; passphrases never cross into webview or controller state. */

import * as path from "node:path";
import * as vscode from "vscode";

import {
  normalizeComposerState,
  type ComposerNamedProfile,
  type ComposerPersistedState,
} from "./composerControlChart";
import {
  ComposerProfileStoreClient,
  type ComposerProfileConflictResolution,
} from "./composerProfileStoreClient";

interface ProfileConflict {
  imported: ComposerNamedProfile;
  existing: ComposerNamedProfile[];
}

/** Build one workspace-bound native transfer handler for the ConversationController environment. */
export function composerProfileTransferHandler(
  client: ComposerProfileStoreClient,
  workspaceRoot: string,
): (state: ComposerPersistedState) => Promise<unknown | undefined> {
  return async (state) => {
    const operation = await vscode.window.showQuickPick([
      { label: "Import Profiles...", description: "Decrypt a portable bundle and choose every conflict", value: "import" as const },
      { label: "Export Profiles...", description: "Create a passphrase-encrypted portable bundle", value: "export" as const },
    ], {
      title: "Import or Export Profiles",
      placeHolder: "Choose a Profile transfer operation",
      ignoreFocusOut: true,
    });
    if (!operation) return undefined;
    return operation.value === "export"
      ? exportProfiles(client, workspaceRoot, state)
      : importProfiles(client, workspaceRoot);
  };
}

async function exportProfiles(
  client: ComposerProfileStoreClient,
  workspaceRoot: string,
  state: ComposerPersistedState,
): Promise<undefined> {
  const destination = await vscode.window.showSaveDialog({
    title: "Export encrypted Agent Kaizen Profiles",
    defaultUri: vscode.Uri.file(path.join(workspaceRoot, "agent-kaizen-profiles.akprofile")),
    filters: { "Agent Kaizen Profile bundle": ["akprofile"] },
    saveLabel: "Export Profiles",
  });
  if (!destination) return undefined;
  let passphrase = await promptPassphrase("Protect exported Profiles", "Enter a unique transfer passphrase");
  if (passphrase === undefined) return undefined;
  let confirmation = await promptPassphrase("Confirm transfer passphrase", "Re-enter the exact transfer passphrase");
  if (confirmation === undefined) {
    passphrase = "";
    return undefined;
  }
  if (passphrase !== confirmation) {
    passphrase = "";
    confirmation = "";
    await vscode.window.showErrorMessage("Profile export cancelled because the passphrases did not match.");
    return undefined;
  }
  try {
    await client.save(state);
    const reply = await client.exportBundle(destination.fsPath, passphrase, true);
    const count = safeCount(reply.profileCount);
    await vscode.window.showInformationMessage(`Exported ${count} encrypted Profile${count === 1 ? "" : "s"}. Keep the one-time passphrase separate from the bundle.`);
  } finally {
    passphrase = "";
    confirmation = "";
  }
  return undefined;
}

async function importProfiles(
  client: ComposerProfileStoreClient,
  workspaceRoot: string,
): Promise<unknown | undefined> {
  const selected = await vscode.window.showOpenDialog({
    title: "Import encrypted Agent Kaizen Profiles",
    defaultUri: vscode.Uri.file(workspaceRoot),
    filters: { "Agent Kaizen Profile bundle": ["akprofile"] },
    canSelectFiles: true,
    canSelectFolders: false,
    canSelectMany: false,
    openLabel: "Inspect Profiles",
  });
  const source = selected?.[0];
  if (!source) return undefined;
  let passphrase = await promptPassphrase("Unlock imported Profiles", "Enter the bundle's one-time transfer passphrase");
  if (passphrase === undefined) return undefined;
  try {
    const inspected = await client.inspectBundle(source.fsPath, passphrase);
    const conflicts = parseConflicts(inspected.conflicts);
    const resolutions: ComposerProfileConflictResolution[] = [];
    for (let index = 0; index < conflicts.length; index += 1) {
      const resolution = await resolveConflict(conflicts[index], index, conflicts.length);
      if (!resolution) return undefined;
      resolutions.push(resolution);
    }
    const imported = await client.importBundle(source.fsPath, passphrase, resolutions);
    const count = safeCount(imported.importedCount);
    const kept = safeCount(imported.skippedCount);
    await vscode.window.showInformationMessage(`Imported ${count} Profile${count === 1 ? "" : "s"}; kept ${kept} workspace Profile${kept === 1 ? "" : "s"}.`);
    return imported.state;
  } finally {
    passphrase = "";
  }
}

async function resolveConflict(
  conflict: ProfileConflict,
  index: number,
  total: number,
): Promise<ComposerProfileConflictResolution | undefined> {
  const candidates = [conflict.imported, ...conflict.existing];
  const choices = [
    {
      label: `Use imported: ${conflict.imported.name}`,
      description: recencyDescription(conflict.imported, candidates),
      detail: profileDetail(conflict.imported),
      resolution: { importedId: conflict.imported.id, choice: "imported" as const },
    },
    ...conflict.existing.map((profile) => ({
      label: `Keep workspace: ${profile.name}`,
      description: recencyDescription(profile, candidates),
      detail: profileDetail(profile),
      resolution: { importedId: conflict.imported.id, choice: "existing" as const, existingId: profile.id },
    })),
  ];
  const selected = await vscode.window.showQuickPick(choices, {
    title: `Resolve Profile conflict ${index + 1} of ${total}`,
    placeHolder: "Choose the one Profile record to keep; Escape cancels the entire import",
    matchOnDescription: true,
    matchOnDetail: true,
    ignoreFocusOut: true,
  });
  return selected?.resolution;
}

function parseConflicts(value: unknown): ProfileConflict[] {
  if (!Array.isArray(value) || value.length > 50) throw new Error("DENIED_PROFILE_BUNDLE_RESPONSE: invalid conflict metadata");
  const seen = new Set<string>();
  return value.map((candidate) => {
    if (!candidate || typeof candidate !== "object" || Array.isArray(candidate)) throw new Error("DENIED_PROFILE_BUNDLE_RESPONSE: invalid conflict metadata");
    const source = candidate as Record<string, unknown>;
    const imported = parseProfile(source.imported);
    if (seen.has(imported.id) || !Array.isArray(source.existing) || source.existing.length === 0 || source.existing.length > 50) {
      throw new Error("DENIED_PROFILE_BUNDLE_RESPONSE: invalid conflict metadata");
    }
    seen.add(imported.id);
    return { imported, existing: source.existing.map(parseProfile) };
  });
}

function parseProfile(value: unknown): ComposerNamedProfile {
  const profiles = normalizeComposerState({ profiles: [value] }).profiles;
  if (profiles.length !== 1) throw new Error("DENIED_PROFILE_BUNDLE_RESPONSE: invalid Profile metadata");
  return profiles[0];
}

function recencyDescription(profile: ComposerNamedProfile, candidates: ComposerNamedProfile[]): string {
  const updates = candidates.map((entry) => entry.updatedAt);
  if (profile.updatedAt === undefined) return "Update time unknown";
  const allKnown = updates.every((value) => value !== undefined);
  const newestAt = allKnown ? Math.max(...updates as number[]) : undefined;
  const newest = newestAt !== undefined && profile.updatedAt === newestAt;
  const tied = newest && updates.filter((value) => value === newestAt).length > 1;
  return `${newest ? tied ? "Tied newest; " : "Newest; " : ""}updated ${formatTimestamp(profile.updatedAt)}`;
}

function profileDetail(profile: ComposerNamedProfile): string {
  const authentication = profile.authMode === "api-key" ? "API key" : "Subscription";
  return [`Service ${profile.serviceValue}`, authentication, `created ${formatTimestamp(profile.createdAt)}`, `ID ${profile.id}`].join(" | ");
}

function formatTimestamp(value: number | undefined): string {
  return value === undefined ? "unknown" : new Date(value).toLocaleString();
}

async function promptPassphrase(title: string, prompt: string): Promise<string | undefined> {
  return vscode.window.showInputBox({
    title,
    prompt: `${prompt}. It is never stored or logged and must contain at least 12 characters.`,
    password: true,
    ignoreFocusOut: true,
    validateInput: (value) => validatePassphrase(value),
  });
}

function validatePassphrase(value: string): string | undefined {
  if (Array.from(value).length < 12) return "Use at least 12 characters";
  if (Buffer.byteLength(value, "utf8") > 4096) return "Use a shorter passphrase";
  return undefined;
}

function safeCount(value: unknown): number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : 0;
}
