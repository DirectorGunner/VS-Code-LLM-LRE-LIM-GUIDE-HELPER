/** Selected project paths shared by extension runtime, cache, and child-process callers. */
import * as fs from "node:fs";
import * as path from "node:path";

export const PROJECT_PATH_TEXT = {
  devroot: "DEVROOT must be configured by Agent Kaizen setup before using the extension.",
  physical: "The configured project roots must be physical absolute directories.",
  outside: "The selected workspace must lie inside the Kaizen installation, a project folder in DEVROOT, or a Kaizen folder in DEVROOT/PROJECTS.",
  unregistered: "The selected project has no Kaizen folder; run kaizen.py manage projects initialize from inside the project folder.",
};

/** The DEVROOT folder holding every project's Kaizen folder, the prefix each Kaizen folder's name starts with, and
 * the pointer export kaizen.py rewrites under the tool root after every change to its project registry. */
const PROJECTS = "PROJECTS";
const PREFIX = "Kaizen_";
const EXPORT = path.join("runtime", "projects.json");

export interface ProjectPaths {
  readonly tool: string;
  readonly source: string;
  readonly data: string;
}

interface Pointer {
  readonly project: string;
  readonly data_root: string;
  readonly identity?: string;
}

let selected: ProjectPaths | undefined;

function normalized(value: string): string {
  const resolved = path.resolve(value);
  return process.platform === "win32" ? resolved.toLowerCase() : resolved;
}

function sameName(first: string, second: string): boolean {
  return process.platform === "win32" ? first.toLowerCase() === second.toLowerCase() : first === second;
}

function inside(root: string, candidate: string): boolean {
  const relative = path.relative(root, candidate);
  return relative === "" || (relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative));
}

function physical(value: string): string {
  if (!path.isAbsolute(value)) throw new Error(PROJECT_PATH_TEXT.physical);
  const resolved = path.resolve(value);
  if (!fs.statSync(resolved).isDirectory() || normalized(fs.realpathSync.native(resolved)) !== normalized(resolved)) {
    throw new Error(PROJECT_PATH_TEXT.physical);
  }
  return resolved;
}

/** The export's pointers; a missing or unreadable export is refused like an unregistered project. */
function pointers(tool: string): Pointer[] {
  let rows: unknown;
  try {
    rows = (JSON.parse(fs.readFileSync(path.join(tool, EXPORT), "utf8")) as { projects?: unknown }).projects;
  } catch {
    throw new Error(PROJECT_PATH_TEXT.unregistered);
  }
  if (!Array.isArray(rows)) throw new Error(PROJECT_PATH_TEXT.unregistered);
  return rows.filter((row): row is Pointer => {
    const candidate = row as Partial<Pointer> | null;
    return typeof candidate?.project === "string" && typeof candidate?.data_root === "string";
  });
}

/** Whether a pointer's identity, "<volume>:<file index>" or "<volume>:b<creation time in ns>" as kaizen.py writes it,
 * is the folder's. Node reports the low 32 bits of the volume serial Python reports, so only those are compared. */
function sameIdentity(identity: string | undefined, folder: string): boolean {
  const [volume, index] = (identity ?? "").split(":");
  if (!/^\d+$/.test(volume ?? "") || !index) return false;
  const info = fs.statSync(folder, { bigint: true });
  const low = BigInt(0xffffffff);
  if ((BigInt(volume) & low) !== (info.dev & low)) return false;
  return index.startsWith("b") ? index.slice(1) === String(info.birthtimeNs) : index === String(info.ino);
}

/** Select the workspace's project as kaizen.py selects it from the folder it runs in, without creating a folder or
 * modifying the host's environment: inside the tool root, Kaizen itself; inside DEVROOT/PROJECTS/Kaizen_<name>, the
 * pointer naming that Kaizen folder; inside DEVROOT/<name>, the pointer whose project is <name>, the one whose identity
 * is the folder's when two carry that name, as after a folder is renamed onto the name of a project whose code folder
 * is gone. Renames and identity changes are kaizen.py's to follow, and the export is current after any kaizen.py
 * command. */
export function configureProjectPaths(tool: string, source: string, environment: NodeJS.ProcessEnv = process.env): ProjectPaths {
  selected = undefined;
  if (!environment.DEVROOT?.trim()) throw new Error(PROJECT_PATH_TEXT.devroot);
  const devroot = physical(environment.DEVROOT.trim());
  const installation = physical(tool);
  const workspace = physical(source);
  let context: ProjectPaths;
  if (inside(installation, workspace)) {
    context = { tool: installation, source: installation, data: installation };
  } else {
    if (!inside(devroot, workspace) || normalized(workspace) === normalized(devroot)) {
      throw new Error(PROJECT_PATH_TEXT.outside);
    }
    const [first, second] = path.relative(devroot, workspace).split(path.sep);
    const kaizenFolder = sameName(first, PROJECTS);
    if (kaizenFolder && !second?.startsWith(PREFIX)) throw new Error(PROJECT_PATH_TEXT.outside);
    const named = pointers(installation).filter((row) => (kaizenFolder ? sameName(row.data_root, second)
      : sameName(row.project, first)));
    const pointer = named.length > 1
      ? named.find((row) => sameIdentity(row.identity, path.join(devroot, first))) ?? named[0] : named[0];
    if (!pointer) throw new Error(PROJECT_PATH_TEXT.unregistered);
    context = { tool: installation, source: path.join(devroot, pointer.project),
      data: path.join(devroot, PROJECTS, pointer.data_root) };
  }
  selected = context;
  return context;
}

/** Route a toolkit/source root to this window's selected data plane; explicit data roots stay unchanged. */
export function projectDataRoot(root: string): string {
  const current = selected;
  return current && [current.tool, current.source].some((value) => normalized(value) === normalized(root))
    ? current.data : root;
}

/** The folder a kaizen.py child starts in: for the tool root, the selected project's folder, from which kaizen.py
 * selects that project; any other root is its own. */
export function projectWorkingDirectory(root: string): string {
  const current = selected;
  return current && normalized(root) === normalized(current.tool) ? current.source : root;
}

export function isProjectCachePath(source: string, candidate: string): boolean {
  return inside(path.join(projectDataRoot(source), "runtime/orchestration/ui-cache"), candidate);
}
