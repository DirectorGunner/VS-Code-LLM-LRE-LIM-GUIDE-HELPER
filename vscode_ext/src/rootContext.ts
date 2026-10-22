/** Deterministic separation of the governed workspace from the Kaizen toolkit root. */

import * as fs from "node:fs";
import * as path from "node:path";

const ROOT_SENTINELS = ["kaizen.py", path.join("kaizen_components", "db_schema.py"), path.join("docs", "KAIZEN_SYSTEM.md")] as const;

/** The open Kaizen workspace, the KAIZEN variable, the kaizen.masterProject selection, or none of them. */
export type RootContextSource = "seeded" | "kaizen-variable" | "selected" | "unavailable";

export interface RootContext {
  kaizenRoot: string | null;
  workspaceRoot: string | null;
  source: RootContextSource;
  reason?: string;
}

export interface RootFileSystem {
  isDirectory(candidate: string): boolean;
  isFile(candidate: string): boolean;
  realPath(candidate: string): string;
}

/** A master-project selection's canonical Kaizen root, or the reason it is refused. */
export type MasterProjectCheck = { root: string } | { refusal: string };

/** The user value of kaizen.masterProject; the extension binds it to the VS Code configuration API. */
export interface MasterProjectSetting {
  /** Replace the user value; undefined removes it. */
  writeUserValue(value: string | undefined): PromiseLike<void>;
}

const NODE_FILE_SYSTEM: RootFileSystem = {
  isDirectory: (candidate) => {
    try { return fs.statSync(candidate).isDirectory(); } catch { return false; }
  },
  isFile: (candidate) => {
    try { return fs.statSync(candidate).isFile(); } catch { return false; }
  },
  realPath: (candidate) => fs.realpathSync.native(candidate),
};

/** Return the active workspace root when it belongs to the workspace, otherwise the first root. */
export function selectWorkspaceRoot(workspaceRoots: readonly string[], activeWorkspaceRoot?: string): string | null {
  const roots = workspaceRoots.map((root) => path.resolve(root));
  const active = activeWorkspaceRoot ? path.resolve(activeWorkspaceRoot) : undefined;
  return active && roots.some((root) => samePath(root, active)) ? active : roots[0] ?? null;
}

/** Require every portable toolkit sentinel to remain a file inside one stable physical root. */
export function isValidKaizenRoot(candidate: string, files: RootFileSystem = NODE_FILE_SYSTEM): boolean {
  return canonicalKaizenRoot(candidate, files) !== undefined;
}

/** Resolve the owner-configured physical DEVROOT without inventing an installation-parent fallback. */
export function resolveRuntimeDevroot(
  kaizenRoot: string | null,
  inheritedDevroot: string | undefined,
  files: RootFileSystem = NODE_FILE_SYSTEM,
): string | undefined {
  const inherited = inheritedDevroot?.trim();
  for (const candidate of [inherited]) {
    if (!candidate) continue;
    const resolved = stablePhysicalPath(candidate, "directory", files);
    if (resolved) return resolved;
  }
  return undefined;
}

/**
 * Take the open workspace when it is a Kaizen root, then the KAIZEN variable, then the kaizen.masterProject
 * selection inside the runtime DEVROOT. The first candidate that validates is the root; a lower one is never reported.
 */
export function resolveRootContext(
  workspaceRoots: readonly string[],
  kaizenVariable: string | undefined,
  selectedRoot: string | undefined,
  selectionDevroot: string | undefined,
  activeWorkspaceRoot?: string,
  files: RootFileSystem = NODE_FILE_SYSTEM,
): RootContext {
  const workspaceRoot = selectWorkspaceRoot(workspaceRoots, activeWorkspaceRoot);
  const seeded = workspaceRoot ? canonicalKaizenRoot(workspaceRoot, files) : undefined;
  if (seeded) return { kaizenRoot: seeded, workspaceRoot, source: "seeded" };
  const variable = kaizenVariable?.trim();
  const fromVariable = variable && path.isAbsolute(variable) ? canonicalKaizenRoot(variable, files) : undefined;
  if (fromVariable) return { kaizenRoot: fromVariable, workspaceRoot, source: "kaizen-variable" };
  const selection = checkMasterProject(selectedRoot, selectionDevroot, files);
  if ("root" in selection) return { kaizenRoot: selection.root, workspaceRoot, source: "selected" };
  const tried = [
    workspaceRoot ? `the open workspace ${workspaceRoot} is not a Kaizen root` : "no workspace folder is open",
    variable ? `KAIZEN (${variable}) is not a Kaizen root` : "KAIZEN is not set",
    selection.refusal,
  ];
  return {
    kaizenRoot: null,
    workspaceRoot,
    source: "unavailable",
    reason: `No Kaizen root found: ${tried.join("; ")}. Run "Kaizen: Select Master Project" to select the Agent Kaizen installation.`,
  };
}

/** Accept a selection only when it is an absolute Kaizen root whose physical path lies inside the runtime DEVROOT. */
export function checkMasterProject(
  selected: string | undefined,
  runtimeDevroot: string | undefined,
  files: RootFileSystem = NODE_FILE_SYSTEM,
): MasterProjectCheck {
  const value = selected?.trim();
  if (!value) return { refusal: "the user setting kaizen.masterProject selects no master project" };
  const devroot = runtimeDevroot ? stablePhysicalPath(runtimeDevroot, "directory", files) : undefined;
  if (!devroot) return { refusal: `the selected master project ${value} is refused because DEVROOT is unknown` };
  const root = path.isAbsolute(value) ? canonicalKaizenRoot(value, files) : undefined;
  if (!root) return { refusal: `the selected master project ${value} is not a Kaizen root` };
  if (!isWithin(devroot, root, false)) return { refusal: `the selected master project ${value} lies outside DEVROOT ${devroot}` };
  return { root };
}

/** Save a selection's canonical Kaizen root as the user value after the check every resolution repeats. */
export async function saveMasterProject(
  setting: MasterProjectSetting,
  candidate: string,
  runtimeDevroot: string | undefined,
  files: RootFileSystem = NODE_FILE_SYSTEM,
): Promise<MasterProjectCheck> {
  const check = checkMasterProject(candidate, runtimeDevroot, files);
  if ("root" in check) await setting.writeUserValue(check.root);
  return check;
}

/** Remove the user value of kaizen.masterProject and write nothing else. */
export async function clearMasterProject(setting: MasterProjectSetting): Promise<void> {
  await setting.writeUserValue(undefined);
}

/** Resolve and type-check one path twice so reparse or identity changes fail closed. */
function stablePhysicalPath(candidate: string, kind: "directory" | "file", files: RootFileSystem): string | undefined {
  try {
    const before = path.resolve(files.realPath(candidate));
    const valid = kind === "directory" ? files.isDirectory(candidate) : files.isFile(candidate);
    const after = path.resolve(files.realPath(candidate));
    return valid && samePath(before, after) ? before : undefined;
  } catch {
    return undefined;
  }
}

/** Return a canonical root only when every sentinel remains physically contained and stable. */
function canonicalKaizenRoot(candidate: string, files: RootFileSystem): string | undefined {
  const lexicalRoot = path.resolve(candidate);
  const physicalRoot = stablePhysicalPath(lexicalRoot, "directory", files);
  if (!physicalRoot) return undefined;
  for (const relative of ROOT_SENTINELS) {
    const lexicalSentinel = path.resolve(lexicalRoot, relative);
    if (!isWithin(lexicalRoot, lexicalSentinel, false)) return undefined;
    const physicalSentinel = stablePhysicalPath(lexicalSentinel, "file", files);
    if (!physicalSentinel || !isWithin(physicalRoot, physicalSentinel, false)) return undefined;
  }
  const finalRoot = stablePhysicalPath(lexicalRoot, "directory", files);
  return finalRoot && samePath(physicalRoot, finalRoot) ? physicalRoot : undefined;
}

/** Test physical or lexical containment with an explicit equality policy. */
function isWithin(parent: string, child: string, allowEqual: boolean): boolean {
  const relative = path.relative(parent, child);
  if (allowEqual && relative === "") return true;
  return relative !== "" && relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
}

/** Compare resolved paths using the host filesystem's Windows case contract. */
function samePath(left: string, right: string): boolean {
  const a = path.resolve(left);
  const b = path.resolve(right);
  return process.platform === "win32" ? a.toLowerCase() === b.toLowerCase() : a === b;
}
