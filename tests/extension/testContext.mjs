/** Deterministic filesystem-only allocation and inheritance for Node test entrypoints. */
import * as fs from "node:fs";
import * as path from "node:path";

export const RUN_ID_PATTERN = /^\d{8}T\d{12}Z$/;
export const SUBJECT_PATTERN = /^[a-z]+(?:_[a-z]+){0,3}$/;
export const TEST_RUN_ID_ENV = "KAIZEN_TEST_RUN_ID";
export const TEST_TEMP_ROOT_ENV = "KAIZEN_TEST_TEMP_ROOT";

const WINDOWS_DEVICE_NAMES = new Set([
  "con", "prn", "aux", "nul",
  ...["com", "lpt"].flatMap((prefix) => Array.from({ length: 9 }, (_, index) => `${prefix}${index + 1}`)),
]);
const MAX_COLLISION_MICROSECONDS = 999_999n;

function pad(value, width) {
  return String(value).padStart(width, "0");
}

export function formatRunId(epochMicroseconds) {
  if (typeof epochMicroseconds !== "bigint") throw new TypeError("epoch microseconds must be a bigint");
  let milliseconds = epochMicroseconds / 1000n;
  if (epochMicroseconds < 0n && epochMicroseconds % 1000n !== 0n) milliseconds -= 1n;
  const micros = ((epochMicroseconds % 1_000_000n) + 1_000_000n) % 1_000_000n;
  const instant = new Date(Number(milliseconds));
  if (!Number.isFinite(instant.getTime())) throw new RangeError("run-id instant is outside the Date range");
  const year = instant.getUTCFullYear();
  if (year < 1 || year > 9999) throw new RangeError("run-id year must be between 0001 and 9999");
  return [
    pad(year, 4),
    pad(instant.getUTCMonth() + 1, 2),
    pad(instant.getUTCDate(), 2),
    "T",
    pad(instant.getUTCHours(), 2),
    pad(instant.getUTCMinutes(), 2),
    pad(instant.getUTCSeconds(), 2),
    pad(micros, 6),
    "Z",
  ].join("");
}

export function parseRunId(value) {
  if (typeof value !== "string" || !RUN_ID_PATTERN.test(value)) {
    throw new Error("run ID must match yyyyMMddTHHmmssffffffZ exactly");
  }
  const year = Number(value.slice(0, 4));
  const month = Number(value.slice(4, 6));
  const day = Number(value.slice(6, 8));
  const hour = Number(value.slice(9, 11));
  const minute = Number(value.slice(11, 13));
  const second = Number(value.slice(13, 15));
  const microsecond = Number(value.slice(15, 21));
  if (year < 1 || year > 9999 || month < 1 || month > 12 || hour > 23 || minute > 59 || second > 59) {
    throw new Error("run ID must contain a valid Gregorian UTC timestamp");
  }
  const instant = new Date(0);
  instant.setUTCFullYear(year, month - 1, day);
  instant.setUTCHours(hour, minute, second, Math.floor(microsecond / 1000));
  if (
    instant.getUTCFullYear() !== year || instant.getUTCMonth() !== month - 1 || instant.getUTCDate() !== day ||
    instant.getUTCHours() !== hour || instant.getUTCMinutes() !== minute || instant.getUTCSeconds() !== second
  ) {
    throw new Error("run ID must contain a valid Gregorian UTC timestamp");
  }
  const epochMicroseconds = BigInt(instant.getTime()) * 1000n + BigInt(microsecond % 1000);
  if (formatRunId(epochMicroseconds) !== value) throw new Error("run ID did not round-trip exactly");
  return epochMicroseconds;
}

export function validateSubject(subject) {
  if (typeof subject !== "string" || subject.length > 32 || !SUBJECT_PATTERN.test(subject)) {
    throw new Error("work subject must be 1-4 lowercase ASCII words joined by single underscores and at most 32 characters");
  }
  if (WINDOWS_DEVICE_NAMES.has(subject)) throw new Error("work subject must not be a Windows device name");
  return subject;
}

function normalize(candidate) {
  return process.platform === "win32" ? path.resolve(candidate).toLowerCase() : path.resolve(candidate);
}

function samePath(left, right) {
  return normalize(left) === normalize(right);
}

function isDescendant(parent, child) {
  const relative = path.relative(parent, child);
  return relative !== "" && relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
}

function assertPhysicalDirectory(candidate, label) {
  const details = fs.lstatSync(candidate);
  if (!details.isDirectory() || details.isSymbolicLink()) {
    throw new Error(`${label} must be a physical directory: ${candidate}`);
  }
  if (!samePath(fs.realpathSync.native(candidate), candidate)) {
    throw new Error(`${label} must not traverse a link or junction: ${candidate}`);
  }
}

function rejectSystemDrive(candidate) {
  if (process.platform !== "win32") return;
  const systemDrive = (process.env.SystemDrive || "C:").replace(/[\\/]+$/, "").toLowerCase();
  const candidateDrive = path.parse(candidate).root.replace(/[\\/]+$/, "").toLowerCase();
  if (candidateDrive.startsWith("\\\\")) throw new Error(`test root must not use UNC storage: ${candidate}`);
  if (candidateDrive === systemDrive) throw new Error(`test root must not use the Windows system drive: ${candidate}`);
}

function workRoot(repoRoot) {
  const root = path.resolve(repoRoot, "AI", "work");
  assertPhysicalDirectory(root, "AI/work root");
  return root;
}

export function allocateRunDirectory(repoRoot, nowMicroseconds = BigInt(Date.now()) * 1000n) {
  const root = workRoot(repoRoot);
  rejectSystemDrive(root);
  for (let offset = 0n; offset <= MAX_COLLISION_MICROSECONDS; offset += 1n) {
    const runId = formatRunId(nowMicroseconds + offset);
    const candidate = path.join(root, runId);
    try {
      fs.mkdirSync(candidate);
    } catch (error) {
      if (error && error.code === "EEXIST") continue;
      throw error;
    }
    assertPhysicalDirectory(candidate, "allocated run root");
    return { runId, root: candidate, outer: true };
  }
  throw new Error("no free run ID remained in the bounded one-second logical allocation window");
}

export function resolveTestContext(repoRoot, environment = process.env, nowMicroseconds = undefined) {
  const base = workRoot(repoRoot);
  rejectSystemDrive(base);
  const runId = environment[TEST_RUN_ID_ENV];
  const configuredRoot = environment[TEST_TEMP_ROOT_ENV];
  if ((runId === undefined) !== (configuredRoot === undefined)) {
    throw new Error(`${TEST_RUN_ID_ENV} and ${TEST_TEMP_ROOT_ENV} must be supplied together`);
  }
  if (runId === undefined && configuredRoot === undefined) {
    return allocateRunDirectory(repoRoot, nowMicroseconds);
  }
  if (!runId || !configuredRoot) throw new Error("inherited test context values must not be empty");
  parseRunId(runId);
  if (!path.isAbsolute(configuredRoot)) throw new Error(`${TEST_TEMP_ROOT_ENV} must be absolute`);
  const candidate = path.resolve(configuredRoot);
  rejectSystemDrive(candidate);
  if (path.basename(candidate) !== runId) throw new Error(`${TEST_TEMP_ROOT_ENV} leaf must exactly equal ${TEST_RUN_ID_ENV}`);
  if (!samePath(candidate, path.join(base, runId)) || !isDescendant(base, candidate)) {
    throw new Error(`inherited test root escaped AI/work: ${candidate}`);
  }
  assertPhysicalDirectory(candidate, "inherited test root");
  return { runId, root: candidate, outer: false };
}

export function testChildEnvironment(context, base = process.env) {
  const at = (name) => path.join(context.root, name);
  const environment = {
    ...base,
    [TEST_RUN_ID_ENV]: context.runId,
    [TEST_TEMP_ROOT_ENV]: context.root,
    TEMP: context.root,
    TMP: context.root,
    TMPDIR: context.root,
    SQLITE_TMPDIR: at("sqlite"),
    PYTHONPYCACHEPREFIX: at("pycache"),
    PIP_CACHE_DIR: at("pip-cache"),
    UV_CACHE_DIR: at("uv-cache"),
    NPM_CONFIG_CACHE: at("npm-cache"),
    NPM_CONFIG_LOGS_DIR: at("npm-logs"),
    NODE_COMPILE_CACHE: at("node-compile-cache"),
    XDG_CACHE_HOME: at("cache"),
    CARGO_TARGET_DIR: at("cargo-target"),
    DOTNET_CLI_HOME: at("dotnet-home"),
    NUGET_PACKAGES: at("nuget-packages"),
    KAIZEN_TEST_FIXTURE_ROOT: at("fixtures"),
    KAIZEN_TEST_SOCKET_ROOT: at("sockets"),
    KAIZEN_TEST_DATABASE_ROOT: at("databases"),
    KAIZEN_TEST_JOURNAL_ROOT: at("journals"),
    KAIZEN_TEST_INSTALLER_ROOT: at("installers"),
    KAIZEN_TEST_BENCHMARK_ROOT: at("benchmarks"),
    KAIZEN_TEST_LOG_ROOT: at("logs"),
  };
  for (const name of [
    "SQLITE_TMPDIR", "PYTHONPYCACHEPREFIX", "PIP_CACHE_DIR", "UV_CACHE_DIR",
    "NPM_CONFIG_CACHE", "NPM_CONFIG_LOGS_DIR", "NODE_COMPILE_CACHE", "XDG_CACHE_HOME",
    "CARGO_TARGET_DIR", "DOTNET_CLI_HOME", "NUGET_PACKAGES", "KAIZEN_TEST_FIXTURE_ROOT",
    "KAIZEN_TEST_SOCKET_ROOT", "KAIZEN_TEST_DATABASE_ROOT", "KAIZEN_TEST_JOURNAL_ROOT",
    "KAIZEN_TEST_INSTALLER_ROOT", "KAIZEN_TEST_BENCHMARK_ROOT", "KAIZEN_TEST_LOG_ROOT",
  ]) {
    const directory = environment[name];
    if (!isDescendant(context.root, directory)) {
      throw new Error(`routed test directory escaped its run root: ${name}=${directory}`);
    }
    try {
      fs.mkdirSync(directory);
    } catch (error) {
      if (!error || error.code !== "EEXIST") throw error;
      assertPhysicalDirectory(directory, `routed test directory ${name}`);
    }
  }
  return environment;
}

export function cleanupTestContext(context) {
  if (!context.outer) throw new Error("nested test runners must not remove the inherited run root");
  parseRunId(context.runId);
  if (path.basename(context.root) !== context.runId) throw new Error("test cleanup target leaf no longer matches its run ID");
  if (!fs.existsSync(context.root)) throw new Error(`outer test run root disappeared before cleanup: ${context.root}`);
  assertPhysicalDirectory(context.root, "test cleanup target");
  fs.rmSync(context.root, { recursive: true, force: false, maxRetries: 0 });
  if (fs.existsSync(context.root)) throw new Error(`test cleanup left the run root behind: ${context.root}`);
}
