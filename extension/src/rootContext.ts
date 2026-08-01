/** Deterministic separation of the governed workspace from the Kaizen toolkit root. */

import { randomUUID } from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";

export const MASTER_CONFIG_RELATIVE = path.join("agent-kaizen-setup", "kaizen-extension.json");
const ROOT_SENTINELS = ["kaizen.py", path.join("kaizen_components", "db_schema.py"), "Kaizen_System.md"] as const;

export type RootContextSource = "seeded" | "configured-master" | "unavailable";

export interface RootContext {
  kaizenRoot: string | null;
  workspaceRoot: string | null;
  source: RootContextSource;
  configurationPath: string | null;
  reason?: string;
}

export interface RootFileSystem {
  exists(candidate: string): boolean;
  isDirectory(candidate: string): boolean;
  isFile(candidate: string): boolean;
  readText(candidate: string): string;
  realPath(candidate: string): string;
}

export interface MasterConfigurationWriteTarget {
  configurationPath: string;
  setupDirectory: string;
}

const NODE_FILE_SYSTEM: RootFileSystem = {
  exists: (candidate) => fs.existsSync(candidate),
  isDirectory: (candidate) => {
    try { return fs.statSync(candidate).isDirectory(); } catch { return false; }
  },
  isFile: (candidate) => {
    try { return fs.statSync(candidate).isFile(); } catch { return false; }
  },
  readText: (candidate) => fs.readFileSync(candidate, "utf-8"),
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

/** Resolve a physical DEVROOT from the inherited value, then the validated Kaizen root's parent. */
export function resolveRuntimeDevroot(
  kaizenRoot: string | null,
  inheritedDevroot: string | undefined,
  files: RootFileSystem = NODE_FILE_SYSTEM,
): string | undefined {
  const inherited = inheritedDevroot?.trim();
  const rootParent = kaizenRoot ? path.dirname(path.resolve(kaizenRoot)) : undefined;
  for (const candidate of [inherited, rootParent]) {
    if (!candidate) continue;
    const resolved = stablePhysicalPath(candidate, "directory", files);
    if (resolved) return resolved;
  }
  return undefined;
}

/** Resolve a seeded root first, then the exact DEVROOT-local master descriptor, otherwise fail unavailable. */
export function resolveRootContext(
  workspaceRoots: readonly string[],
  devroot: string | undefined,
  activeWorkspaceRoot?: string,
  files: RootFileSystem = NODE_FILE_SYSTEM,
): RootContext {
  const workspaceRoot = selectWorkspaceRoot(workspaceRoots, activeWorkspaceRoot);
  const seeded = workspaceRoot ? canonicalKaizenRoot(workspaceRoot, files) : undefined;
  const configuredDevroot = devroot?.trim();
  const configurationPath = configuredDevroot ? path.join(path.resolve(configuredDevroot), MASTER_CONFIG_RELATIVE) : null;
  if (seeded) return { kaizenRoot: seeded, workspaceRoot, source: "seeded", configurationPath };
  if (!configurationPath || !configuredDevroot) {
    return { kaizenRoot: null, workspaceRoot, source: "unavailable", configurationPath, reason: "DEVROOT is unavailable; run the Agent Kaizen installer or select a master project." };
  }
  const canonicalDevroot = stablePhysicalPath(configuredDevroot, "directory", files);
  const configuredText = canonicalDevroot ? readContainedText(configurationPath, canonicalDevroot, files) : undefined;
  let parsed: unknown;
  try {
    if (configuredText === undefined) throw new Error("configuration unavailable");
    parsed = JSON.parse(configuredText);
  } catch {
    return { kaizenRoot: null, workspaceRoot, source: "unavailable", configurationPath, reason: "No valid Kaizen master configuration is available; select a master project." };
  }
  const configured = parseMasterConfiguration(parsed, configuredDevroot);
  const canonicalConfigured = configured ? canonicalKaizenRoot(configured, files) : undefined;
  const finalDevroot = stablePhysicalPath(configuredDevroot, "directory", files);
  if (!canonicalConfigured || !canonicalDevroot || !finalDevroot || !samePath(canonicalDevroot, finalDevroot) || !isWithin(canonicalDevroot, canonicalConfigured, false)) {
    return { kaizenRoot: null, workspaceRoot, source: "unavailable", configurationPath, reason: "The configured Kaizen master project is missing or invalid; select it again." };
  }
  return { kaizenRoot: canonicalConfigured, workspaceRoot, source: "configured-master", configurationPath };
}

/** Parse only the version-1 flat descriptor and expand only its leading DEVROOT token. */
export function parseMasterConfiguration(value: unknown, devroot: string): string | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const row = value as Record<string, unknown>;
  if (row.version !== 1 || typeof row.masterProject !== "string") return undefined;
  if (Object.keys(row).sort().join("\0") !== "masterProject\0version") return undefined;
  const portable = row.masterProject.replace(/\\/g, "/");
  if (!portable.startsWith("$DEVROOT/") || portable.length <= "$DEVROOT/".length) return undefined;
  const tail = portable.slice("$DEVROOT/".length);
  if (tail.split("/").some((part) => !part || part === "." || part === "..")) return undefined;
  const base = path.resolve(devroot);
  const candidate = path.resolve(base, ...tail.split("/"));
  return isWithin(base, candidate, false) ? candidate : undefined;
}

/** Serialize an exact portable descriptor only for a physical strict descendant of DEVROOT. */
export function serializeMasterConfiguration(
  masterProject: string,
  devroot: string,
  files: RootFileSystem = NODE_FILE_SYSTEM,
): string {
  const base = path.resolve(devroot);
  const candidate = path.resolve(masterProject);
  if (!isWithin(base, candidate, false)) throw new Error("DENIED_MASTER_PROJECT_OUTSIDE_DEVROOT");
  const physicalBase = stablePhysicalPath(base, "directory", files);
  const physicalCandidate = stablePhysicalPath(candidate, "directory", files);
  if (!physicalBase || !physicalCandidate || !isWithin(physicalBase, physicalCandidate, false)) {
    throw new Error("DENIED_MASTER_PROJECT_OUTSIDE_DEVROOT");
  }
  const relative = path.relative(base, candidate).split(path.sep).join("/");
  if (!relative || relative.split("/").some((part) => !part || part === "." || part === "..")) {
    throw new Error("DENIED_MASTER_PROJECT_INVALID");
  }
  return `${JSON.stringify({ version: 1, masterProject: `$DEVROOT/${relative}` })}\n`;
}

/** Resolve the exact flat-config destination to a stable physical directory inside canonical DEVROOT. */
export function resolveMasterConfigurationWriteTarget(
  configurationPath: string,
  devroot: string,
  files: RootFileSystem = NODE_FILE_SYSTEM,
): MasterConfigurationWriteTarget {
  const lexicalDevroot = path.resolve(devroot);
  const expected = path.join(lexicalDevroot, MASTER_CONFIG_RELATIVE);
  if (!samePath(configurationPath, expected)) throw new Error("DENIED_MASTER_CONFIGURATION_PATH");
  const physicalDevroot = stablePhysicalPath(lexicalDevroot, "directory", files);
  if (!physicalDevroot) throw new Error("DENIED_MASTER_CONFIGURATION_PATH");
  const lexicalSetup = path.dirname(expected);
  const nearest = nearestExistingAncestor(lexicalSetup, files);
  const physicalNearest = nearest ? stablePhysicalPath(nearest, "directory", files) : undefined;
  if (!physicalNearest || !isWithin(physicalDevroot, physicalNearest, true)) {
    throw new Error("DENIED_MASTER_CONFIGURATION_PATH");
  }
  let physicalSetup: string;
  if (files.exists(lexicalSetup)) {
    const existingSetup = stablePhysicalPath(lexicalSetup, "directory", files);
    if (!existingSetup || !isWithin(physicalDevroot, existingSetup, false)) {
      throw new Error("DENIED_MASTER_CONFIGURATION_PATH");
    }
    physicalSetup = existingSetup;
  } else {
    physicalSetup = path.join(physicalDevroot, path.basename(lexicalSetup));
  }
  if (!isWithin(physicalDevroot, physicalSetup, false)) throw new Error("DENIED_MASTER_CONFIGURATION_PATH");
  const physicalConfiguration = path.join(physicalSetup, path.basename(expected));
  if (files.exists(expected)) {
    const existingConfiguration = stablePhysicalPath(expected, "file", files);
    if (!existingConfiguration || !samePath(existingConfiguration, physicalConfiguration)) {
      throw new Error("DENIED_MASTER_CONFIGURATION_PATH");
    }
  }
  return { configurationPath: physicalConfiguration, setupDirectory: physicalSetup };
}

/** Write the confirmed flat descriptor through a verified physical handle and atomic sibling rename. */
export function writeMasterConfiguration(configurationPath: string, serialized: string, devroot: string): void {
  const initial = resolveMasterConfigurationWriteTarget(configurationPath, devroot);
  fs.mkdirSync(initial.setupDirectory, { recursive: true });
  const target = resolveMasterConfigurationWriteTarget(configurationPath, devroot);
  const temporary = path.join(target.setupDirectory, `.kaizen-extension.${randomUUID()}.tmp`);
  let descriptor: number | undefined;
  try {
    descriptor = fs.openSync(temporary, "wx", 0o600);
    const physicalTemporary = stablePhysicalPath(temporary, "file", NODE_FILE_SYSTEM);
    const openedTarget = resolveMasterConfigurationWriteTarget(configurationPath, devroot);
    if (!physicalTemporary || !samePath(physicalTemporary, temporary) ||
        !samePath(path.dirname(physicalTemporary), openedTarget.setupDirectory) ||
        !samePath(target.setupDirectory, openedTarget.setupDirectory)) {
      throw new Error("DENIED_MASTER_CONFIGURATION_PATH");
    }
    fs.writeFileSync(descriptor, serialized, { encoding: "utf-8" });
    fs.fsyncSync(descriptor);
    fs.closeSync(descriptor);
    descriptor = undefined;
    const renameTarget = resolveMasterConfigurationWriteTarget(configurationPath, devroot);
    const readyTemporary = stablePhysicalPath(temporary, "file", NODE_FILE_SYSTEM);
    if (!readyTemporary || !samePath(readyTemporary, temporary) || !samePath(renameTarget.setupDirectory, target.setupDirectory)) {
      throw new Error("DENIED_MASTER_CONFIGURATION_PATH");
    }
    fs.renameSync(temporary, renameTarget.configurationPath);
    const written = resolveMasterConfigurationWriteTarget(configurationPath, devroot);
    if (!samePath(written.configurationPath, renameTarget.configurationPath)) throw new Error("DENIED_MASTER_CONFIGURATION_PATH");
  } finally {
    if (descriptor !== undefined) fs.closeSync(descriptor);
    if (fs.existsSync(temporary)) {
      const physicalTemporary = stablePhysicalPath(temporary, "file", NODE_FILE_SYSTEM);
      if (physicalTemporary && samePath(physicalTemporary, temporary) && samePath(path.dirname(physicalTemporary), target.setupDirectory)) {
        fs.unlinkSync(temporary);
      }
    }
  }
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

/** Read one stable plain file only when its physical target remains inside the supplied root. */
function readContainedText(candidate: string, physicalRoot: string, files: RootFileSystem): string | undefined {
  try {
    const before = stablePhysicalPath(candidate, "file", files);
    if (!before || !isWithin(physicalRoot, before, false)) return undefined;
    const text = files.readText(candidate);
    const after = stablePhysicalPath(candidate, "file", files);
    return after && samePath(before, after) && isWithin(physicalRoot, after, false) ? text : undefined;
  } catch {
    return undefined;
  }
}

/** Walk only to the first existing ancestor; callers separately validate its physical identity. */
function nearestExistingAncestor(candidate: string, files: RootFileSystem): string | undefined {
  let current = path.resolve(candidate);
  while (!files.exists(current)) {
    const parent = path.dirname(current);
    if (parent === current) return undefined;
    current = parent;
  }
  return current;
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
