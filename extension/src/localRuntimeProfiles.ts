import { createHash, randomUUID } from "node:crypto";
import { createReadStream } from "node:fs";
import * as fs from "node:fs/promises";
import * as path from "node:path";

export type LocalRuntimePlatform = "ollama" | "llama.cpp";

export interface LocalRuntimeProfile {
  schemaVersion: 1;
  platform: LocalRuntimePlatform;
  runtime: LocalRuntimePlatform;
  selectionId: string;
  fork: string;
  sourceRepository: string;
  version: string;
  tag: string;
  commit?: string;
  variant: string;
  runtimeDirectory: string;
  executable: string;
  sha256: string;
  protocol: "ollama-http" | "openai-compatible-http";
  baseUrl: string;
  installedAt: string;
  manifestPath: string;
}

export interface LocalRuntimeIssue {
  path: string;
  reason: string;
}

export interface LocalRuntimeCatalog {
  profiles: LocalRuntimeProfile[];
  active: Partial<Record<LocalRuntimePlatform, LocalRuntimeProfile>>;
  issues: LocalRuntimeIssue[];
}

export const LOCAL_RUNTIME_UI = {
  root: "Local runtimes",
  select: "Select installed local runtime",
  launch: "Start selected local runtime in visible terminal",
  selectedNextLaunch: "selected for next launch; not proof of a live server",
  restartNotice: "Selection saved for the next launch. If a local runtime or the Kaizen daemon is already running, stop and restart it before using this selection.",
  noProfiles: "No validated installed profiles",
  // UIX-021: Stop control wording (text-mapped, UIX-083) for a running visible runtime terminal.
  stop: "Stop this local runtime",
  stopRow: "Stop this runtime (terminates its visible terminal)",
  stopTooltip: (label: string): string => `Stop the running ${label} runtime by terminating its visible terminal and its process tree. Refreshes providers so the composer reflects the stopped runtime.`,
  running: "running",
  runningDescription: (label: string): string => `${label} runtime running in a visible terminal`,
  stopped: (count: number): string =>
    count > 0
      ? `Stopped the local runtime; its visible terminal and process tree were terminated.`
      : `No running local runtime terminal was found to stop.`,
} as const;

const MAX_MANIFEST_BYTES = 64 * 1024;
const MAX_ACTIVE_BYTES = 64 * 1024;
const MAX_EXECUTABLE_BYTES = 2 * 1024 * 1024 * 1024;
const MAX_DIRECTORIES = 512;
const MAX_PROFILES = 64;
const MAX_DEPTH = 6;
const SAFE_ID = /^[A-Za-z0-9._/-]+@[A-Za-z0-9._-]+\+[A-Za-z0-9._-]+$/;
const SAFE_COMPONENT = /^[A-Za-z0-9._/-]+$/;
const SHA256 = /^[a-f0-9]{64}$/;
const HASH_CACHE = new Map<string, { size: number; mtimeMs: number; ctimeMs: number; sha256: string }>();

const PLATFORM_ROOT: Record<LocalRuntimePlatform, string> = {
  ollama: "Ollama",
  "llama.cpp": "llama.cpp",
};

function samePath(left: string, right: string): boolean {
  const normalize = process.platform === "win32" ? (value: string) => path.resolve(value).toLowerCase() : (value: string) => path.resolve(value);
  return normalize(left) === normalize(right);
}

function isDescendant(parent: string, candidate: string): boolean {
  const relative = path.relative(parent, candidate);
  return relative !== "" && relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
}

function requiredString(value: unknown, field: string, maximum = 512): string {
  if (typeof value !== "string" || value.length === 0 || value.length > maximum || /[\u0000-\u001f\u007f]/.test(value)) {
    throw new Error(`${field} is invalid`);
  }
  return value;
}

async function physicalDirectory(candidate: string, label: string): Promise<string> {
  const stat = await fs.lstat(candidate);
  if (!stat.isDirectory() || stat.isSymbolicLink()) throw new Error(`${label} is not a physical directory`);
  const physical = await fs.realpath(candidate);
  if (!samePath(physical, candidate)) throw new Error(`${label} traverses a link or junction`);
  return physical;
}

async function sha256File(filePath: string): Promise<string> {
  return await new Promise<string>((resolve, reject) => {
    const hash = createHash("sha256");
    const stream = createReadStream(filePath);
    stream.on("error", reject);
    stream.on("data", (chunk) => hash.update(chunk));
    stream.on("end", () => resolve(hash.digest("hex")));
  });
}

async function cachedSha256File(filePath: string, stat: { size: number; mtimeMs: number; ctimeMs: number }): Promise<string> {
  const cached = HASH_CACHE.get(filePath);
  if (cached && cached.size === stat.size && cached.mtimeMs === stat.mtimeMs && cached.ctimeMs === stat.ctimeMs) return cached.sha256;
  const sha256 = await sha256File(filePath);
  if (HASH_CACHE.size >= 128) HASH_CACHE.delete(HASH_CACHE.keys().next().value as string);
  HASH_CACHE.set(filePath, { size: stat.size, mtimeMs: stat.mtimeMs, ctimeMs: stat.ctimeMs, sha256 });
  return sha256;
}

function validateBaseUrl(platform: LocalRuntimePlatform, raw: string): string {
  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    throw new Error("base_url is invalid");
  }
  if (parsed.protocol !== "http:" || parsed.hostname !== "127.0.0.1" || parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error("base_url must be unauthenticated loopback HTTP");
  }
  const port = Number(parsed.port);
  if (!Number.isInteger(port) || port < 1 || port > 65_535) throw new Error("base_url requires an explicit valid port");
  const pathname = parsed.pathname.replace(/\/$/, "") || "/";
  if (platform === "ollama" && pathname !== "/v1") throw new Error("Ollama base_url must end in /v1");
  if (platform === "llama.cpp" && pathname !== "/v1") throw new Error("llama.cpp base_url must end in /v1");
  return raw;
}

async function parseManifest(manifestPath: string, platform: LocalRuntimePlatform, physicalRuntimeRoot: string): Promise<LocalRuntimeProfile> {
  const manifestStat = await fs.lstat(manifestPath);
  if (!manifestStat.isFile() || manifestStat.isSymbolicLink() || manifestStat.size <= 1 || manifestStat.size > MAX_MANIFEST_BYTES) {
    throw new Error("manifest must be a bounded physical file");
  }
  const physicalManifest = await fs.realpath(manifestPath);
  if (!samePath(physicalManifest, manifestPath) || !isDescendant(physicalRuntimeRoot, physicalManifest)) throw new Error("manifest escaped the runtime root");
  const raw = JSON.parse(await fs.readFile(physicalManifest, "utf8")) as unknown;
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("manifest must be a JSON object");
  const value = raw as Record<string, unknown>;
  if (value.schema_version !== 1) throw new Error("schema_version must be 1");
  if (value.platform !== platform || value.runtime !== platform) throw new Error("runtime/platform mismatch");

  const selectionId = requiredString(value.selection_id, "selection_id", 256);
  const fork = requiredString(value.fork, "fork", 128);
  const version = requiredString(value.version, "version", 64);
  const tag = requiredString(value.tag, "tag", 64);
  const commit = value.commit === undefined || value.commit === null || value.commit === "" ? undefined : requiredString(value.commit, "commit", 128);
  const variant = requiredString(value.variant, "variant", 128);
  if (!SAFE_ID.test(selectionId) || !SAFE_COMPONENT.test(fork) || !SAFE_COMPONENT.test(version) || !SAFE_COMPONENT.test(tag) || !SAFE_COMPONENT.test(variant)) {
    throw new Error("profile identity contains unsupported characters");
  }
  const expectedId = `${fork}@${tag}+${variant}`;
  if (selectionId !== expectedId) throw new Error("selection_id does not match fork, tag, and variant");

  const runtimeDirectory = requiredString(value.runtime_directory, "runtime_directory", 1_024);
  if (!path.isAbsolute(runtimeDirectory)) throw new Error("runtime_directory must be absolute");
  const physicalRuntimeDirectory = await physicalDirectory(runtimeDirectory, "runtime_directory");
  if (!isDescendant(physicalRuntimeRoot, physicalRuntimeDirectory) || !samePath(path.dirname(physicalManifest), physicalRuntimeDirectory)) {
    throw new Error("runtime_directory does not own the manifest");
  }

  const executable = requiredString(value.executable ?? value.server_executable, "executable", 1_024);
  if (!path.isAbsolute(executable)) throw new Error("executable must be absolute");
  const executableStat = await fs.lstat(executable);
  if (!executableStat.isFile() || executableStat.isSymbolicLink() || executableStat.size <= 0 || executableStat.size > MAX_EXECUTABLE_BYTES) {
    throw new Error("executable must be a bounded physical file");
  }
  const physicalExecutable = await fs.realpath(executable);
  if (!samePath(physicalExecutable, executable) || !isDescendant(physicalRuntimeDirectory, physicalExecutable)) throw new Error("executable escaped runtime_directory");
  const sha256 = requiredString(value.sha256, "sha256", 64).toLowerCase();
  if (!SHA256.test(sha256) || await cachedSha256File(physicalExecutable, executableStat) !== sha256) throw new Error("executable SHA-256 mismatch");

  const protocol = requiredString(value.protocol, "protocol", 64);
  const expectedProtocol = platform === "ollama" ? "ollama-http" : "openai-compatible-http";
  if (protocol !== expectedProtocol) throw new Error("protocol does not match platform");
  const baseUrl = validateBaseUrl(platform, requiredString(value.base_url, "base_url", 256));
  const sourceRepository = requiredString(value.source_repository, "source_repository", 512);
  let source: URL;
  try {
    source = new URL(sourceRepository);
  } catch {
    throw new Error("source_repository is invalid");
  }
  if (source.protocol !== "https:" || source.username || source.password || source.search || source.hash) {
    throw new Error("source_repository must be credential-free HTTPS without query or fragment");
  }

  return {
    schemaVersion: 1,
    platform,
    runtime: platform,
    selectionId,
    fork,
    sourceRepository,
    version,
    tag,
    ...(commit ? { commit } : {}),
    variant,
    runtimeDirectory: physicalRuntimeDirectory,
    executable: physicalExecutable,
    sha256,
    protocol: expectedProtocol,
    baseUrl,
    installedAt: requiredString(value.installed_at, "installed_at", 64),
    manifestPath: physicalManifest,
  };
}

async function manifestPaths(runtimeRoot: string, issues: LocalRuntimeIssue[]): Promise<string[]> {
  const found: string[] = [];
  const pending: Array<{ directory: string; depth: number }> = [{ directory: runtimeRoot, depth: 0 }];
  let directories = 0;
  while (pending.length) {
    const current = pending.pop()!;
    directories += 1;
    if (directories > MAX_DIRECTORIES) {
      issues.push({ path: runtimeRoot, reason: `runtime catalog exceeds ${MAX_DIRECTORIES} directories` });
      break;
    }
    const entries = await fs.readdir(current.directory, { withFileTypes: true });
    const localManifest = entries.find((entry) => entry.isFile() && entry.name === "manifest.json");
    if (localManifest) {
      found.push(path.join(current.directory, localManifest.name));
      if (found.length >= MAX_PROFILES) return found;
      // A profile directory is a catalog leaf. Runtime binaries and libraries below it are not
      // catalog structure and must not turn normal installations into depth/entry diagnostics.
      continue;
    }
    for (const entry of entries) {
      const candidate = path.join(current.directory, entry.name);
      if (entry.isSymbolicLink()) {
        issues.push({ path: candidate, reason: "links and junctions are not catalog entries" });
        continue;
      }
      if (entry.isDirectory()) {
        if (current.depth >= MAX_DEPTH) {
          issues.push({ path: candidate, reason: `runtime catalog depth exceeds ${MAX_DEPTH}` });
          continue;
        }
        const physical = await fs.realpath(candidate);
        if (!samePath(physical, candidate) || !isDescendant(runtimeRoot, physical)) {
          issues.push({ path: candidate, reason: "directory escaped the physical runtime root" });
          continue;
        }
        pending.push({ directory: physical, depth: current.depth + 1 });
      }
    }
  }
  return found;
}

async function selectedId(platformRoot: string, platform: LocalRuntimePlatform, issues: LocalRuntimeIssue[]): Promise<string | undefined> {
  const activePath = path.join(platformRoot, "active.json");
  try {
    const stat = await fs.lstat(activePath);
    if (!stat.isFile() || stat.isSymbolicLink() || stat.size <= 1 || stat.size > MAX_ACTIVE_BYTES) throw new Error("active.json must be a bounded physical file");
    const physical = await fs.realpath(activePath);
    if (!samePath(physical, activePath) || !samePath(path.dirname(physical), platformRoot)) throw new Error("active.json escaped its platform root");
    const raw = JSON.parse(await fs.readFile(physical, "utf8")) as unknown;
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("active.json must be a JSON object");
    const value = raw as Record<string, unknown>;
    if (value.schema_version !== 1 || value.platform !== platform) throw new Error("active.json schema/platform mismatch");
    return requiredString(value.selection_id, "active selection_id", 256);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") issues.push({ path: activePath, reason: error instanceof Error ? error.message : String(error) });
    return undefined;
  }
}

/** Discover only hash-verified schema-v1 profiles beneath the two physical DEVROOT runtime roots. */
export async function discoverLocalRuntimeProfiles(devroot: string | undefined): Promise<LocalRuntimeCatalog> {
  const catalog: LocalRuntimeCatalog = { profiles: [], active: {}, issues: [] };
  if (!devroot || !path.isAbsolute(devroot)) return catalog;
  let physicalDevroot: string;
  try {
    physicalDevroot = await physicalDirectory(devroot, "DEVROOT");
  } catch (error) {
    catalog.issues.push({ path: devroot, reason: error instanceof Error ? error.message : String(error) });
    return catalog;
  }
  for (const platform of ["ollama", "llama.cpp"] as const) {
    const platformRoot = path.join(physicalDevroot, PLATFORM_ROOT[platform]);
    const runtimesRoot = path.join(platformRoot, "runtimes");
    try {
      const physicalPlatformRoot = await physicalDirectory(platformRoot, `${platform} root`);
      if (!isDescendant(physicalDevroot, physicalPlatformRoot)) throw new Error(`${platform} root escaped DEVROOT`);
      const physicalRuntimesRoot = await physicalDirectory(runtimesRoot, `${platform} runtimes root`);
      if (!isDescendant(physicalPlatformRoot, physicalRuntimesRoot)) throw new Error(`${platform} runtimes escaped its platform root`);
      const paths = await manifestPaths(physicalRuntimesRoot, catalog.issues);
      for (const manifestPath of paths) {
        try {
          catalog.profiles.push(await parseManifest(manifestPath, platform, physicalRuntimesRoot));
        } catch (error) {
          catalog.issues.push({ path: manifestPath, reason: error instanceof Error ? error.message : String(error) });
        }
      }
      const identityCounts = new Map<string, number>();
      for (const profile of catalog.profiles.filter((candidate) => candidate.platform === platform)) {
        identityCounts.set(profile.selectionId, (identityCounts.get(profile.selectionId) ?? 0) + 1);
      }
      const duplicateIds = new Set([...identityCounts].filter(([, count]) => count > 1).map(([selectionId]) => selectionId));
      if (duplicateIds.size) {
        for (const profile of catalog.profiles.filter((candidate) => candidate.platform === platform && duplicateIds.has(candidate.selectionId))) {
          catalog.issues.push({ path: profile.manifestPath, reason: "duplicate selection_id is ambiguous" });
        }
        catalog.profiles = catalog.profiles.filter((candidate) => candidate.platform !== platform || !duplicateIds.has(candidate.selectionId));
      }
      const activeId = await selectedId(physicalPlatformRoot, platform, catalog.issues);
      const selected = catalog.profiles.find((profile) => profile.platform === platform && profile.selectionId === activeId);
      if (activeId && !selected) catalog.issues.push({ path: path.join(physicalPlatformRoot, "active.json"), reason: "active selection is not a validated installed profile" });
      if (selected) catalog.active[platform] = selected;
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== "ENOENT") catalog.issues.push({ path: runtimesRoot, reason: error instanceof Error ? error.message : String(error) });
    }
  }
  catalog.profiles.sort((left, right) => left.platform.localeCompare(right.platform) || left.selectionId.localeCompare(right.selectionId));
  return catalog;
}

/** Atomically select an already installed, freshly revalidated profile without starting any process. */
export async function selectLocalRuntimeProfile(devroot: string, requested: LocalRuntimeProfile): Promise<LocalRuntimeCatalog> {
  const catalog = await discoverLocalRuntimeProfiles(devroot);
  const profile = catalog.profiles.find((candidate) => candidate.platform === requested.platform && candidate.selectionId === requested.selectionId && samePath(candidate.manifestPath, requested.manifestPath));
  if (!profile) throw new Error("The selected runtime profile is no longer a valid installed profile");
  const physicalDevroot = await physicalDirectory(devroot, "DEVROOT");
  const platformRoot = await physicalDirectory(path.join(physicalDevroot, PLATFORM_ROOT[profile.platform]), `${profile.platform} root`);
  if (!isDescendant(physicalDevroot, platformRoot)) throw new Error("The selected runtime platform root escaped DEVROOT");
  const activePath = path.join(platformRoot, "active.json");
  try {
    const activeStat = await fs.lstat(activePath);
    if (!activeStat.isFile() || activeStat.isSymbolicLink() || !samePath(await fs.realpath(activePath), activePath)) {
      throw new Error("active.json must be a physical file");
    }
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
  }
  const temporaryPath = path.join(platformRoot, `.active.json.${process.pid}.${randomUUID()}.tmp`);
  const pointer = {
    schema_version: 1,
    runtime: profile.runtime,
    platform: profile.platform,
    selection_id: profile.selectionId,
    fork: profile.fork,
    source_repository: profile.sourceRepository,
    version: profile.version,
    tag: profile.tag,
    ...(profile.commit ? { commit: profile.commit } : {}),
    variant: profile.variant,
    runtime_directory: profile.runtimeDirectory,
    executable: profile.executable,
    server_executable: profile.executable,
    sha256: profile.sha256,
    protocol: profile.protocol,
    base_url: profile.baseUrl,
    installed_at: profile.installedAt,
    selected_at: new Date().toISOString(),
    active: true,
    active_path: activePath,
    manifest_path: profile.manifestPath,
  };
  let handle: fs.FileHandle | undefined;
  try {
    handle = await fs.open(temporaryPath, "wx", 0o600);
    await handle.writeFile(`${JSON.stringify(pointer, null, 2)}\n`, "utf8");
    await handle.sync();
    await handle.close();
    handle = undefined;
    await fs.rename(temporaryPath, activePath);
  } finally {
    await handle?.close().catch(() => undefined);
    await fs.unlink(temporaryPath).catch(() => undefined);
  }
  return await discoverLocalRuntimeProfiles(devroot);
}

/** Selected loopback endpoints inherited by a subsequently launched visible daemon terminal. */
export function daemonEnvironment(catalog: LocalRuntimeCatalog): Record<string, string> {
  const environment: Record<string, string> = {};
  if (catalog.active.ollama) environment.KAIZEN_LLM_BASE_URL = catalog.active.ollama.baseUrl;
  if (catalog.active["llama.cpp"]) environment.KAIZEN_OPENAI_COMPAT_BASE_URL = catalog.active["llama.cpp"]!.baseUrl;
  return environment;
}

/** Concise selected profile identity for narrow tree descriptions. */
export function runtimeProfileDescription(profile: LocalRuntimeProfile): string {
  return `${profile.fork} · ${profile.version} · ${profile.variant}`;
}

/** Re-hash an executable immediately before a visible launch. */
export async function verifyRuntimeExecutable(profile: LocalRuntimeProfile): Promise<void> {
  const stat = await fs.lstat(profile.executable);
  if (!stat.isFile() || stat.isSymbolicLink() || await sha256File(profile.executable) !== profile.sha256) {
    throw new Error("The selected runtime executable failed SHA-256 verification");
  }
}

/** Accept one physical GGUF file only when it remains beneath the supplied physical DEVROOT. */
export async function validateDevrootGguf(devroot: string, candidate: string): Promise<string> {
  if (path.extname(candidate).toLowerCase() !== ".gguf") throw new Error("Select one .gguf model file");
  const physicalDevroot = await physicalDirectory(devroot, "DEVROOT");
  const stat = await fs.lstat(candidate);
  if (!stat.isFile() || stat.isSymbolicLink()) throw new Error("The model must be a physical file");
  const physical = await fs.realpath(candidate);
  if (!samePath(physical, candidate) || !isDescendant(physicalDevroot, physical)) throw new Error("The model must remain inside DEVROOT");
  return physical;
}
