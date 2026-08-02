/** Validate the outer runner's deterministic test context and allocate only contained components. */
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";

let root: string | undefined;
const MAX_POSIX_SOCKET_PATH_BYTES = 103;
const RUN_ID_PATTERN = /^\d{8}T\d{12}Z$/;

function samePath(left: string, right: string): boolean {
  const normalize = process.platform === "win32"
    ? (value: string) => path.resolve(value).toLowerCase()
    : (value: string) => path.resolve(value);
  return normalize(left) === normalize(right);
}

function rejectSystemDrive(candidate: string): void {
  if (process.platform !== "win32") return;
  const systemDrive = (process.env.SystemDrive || "C:").replace(/[\\/]+$/, "").toLowerCase();
  const candidateDrive = path.parse(candidate).root.replace(/[\\/]+$/, "").toLowerCase();
  if (candidateDrive.startsWith("\\\\")) throw new Error(`extension tests must not use UNC storage: ${candidate}`);
  if (candidateDrive === systemDrive) {
    throw new Error(`extension tests must not use the Windows system drive: ${candidate}`);
  }
}

function assertPlainDirectory(candidate: string): void {
  const stat = fs.lstatSync(candidate);
  if (!stat.isDirectory() || stat.isSymbolicLink()) {
    throw new Error(`extension test temp root must be a physical directory: ${candidate}`);
  }
  if (!samePath(fs.realpathSync.native(candidate), candidate)) {
    throw new Error(`extension test temp root must not traverse a link or junction: ${candidate}`);
  }
}

function isDescendant(parent: string, child: string): boolean {
  const relative = path.relative(parent, child);
  return relative !== "" && relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
}

function validateRunId(value: string): void {
  if (!RUN_ID_PATTERN.test(value)) throw new Error("KAIZEN_TEST_RUN_ID has an invalid structural grammar");
  const year = Number(value.slice(0, 4));
  const month = Number(value.slice(4, 6));
  const day = Number(value.slice(6, 8));
  const hour = Number(value.slice(9, 11));
  const minute = Number(value.slice(11, 13));
  const second = Number(value.slice(13, 15));
  const microsecond = Number(value.slice(15, 21));
  const instant = new Date(0);
  instant.setUTCFullYear(year, month - 1, day);
  instant.setUTCHours(hour, minute, second, Math.floor(microsecond / 1000));
  if (
    year < 1 || year > 9999 || month < 1 || month > 12 || hour > 23 || minute > 59 || second > 59 ||
    instant.getUTCFullYear() !== year || instant.getUTCMonth() !== month - 1 || instant.getUTCDate() !== day ||
    instant.getUTCHours() !== hour || instant.getUTCMinutes() !== minute || instant.getUTCSeconds() !== second
  ) {
    throw new Error("KAIZEN_TEST_RUN_ID is not a valid Gregorian UTC timestamp");
  }
}

/** Validate and memoize the complete context exported by the outer test runner; create nothing. */
export function testTempRoot(): string {
  if (root) return root;
  const extensionRoot = path.resolve(process.cwd());
  const repoRoot = path.resolve(extensionRoot, "..");
  const workRoot = path.join(repoRoot, "AI", "work");
  const runId = process.env.KAIZEN_TEST_RUN_ID;
  const configured = process.env.KAIZEN_TEST_TEMP_ROOT;
  if (!runId || !configured) {
    throw new Error("KAIZEN_TEST_RUN_ID and KAIZEN_TEST_TEMP_ROOT must be supplied together by the outer runner");
  }
  validateRunId(runId);
  if (!path.isAbsolute(configured)) throw new Error("KAIZEN_TEST_TEMP_ROOT must be absolute");
  const candidate = path.resolve(configured);
  rejectSystemDrive(candidate);
  if (path.basename(candidate) !== runId) throw new Error("KAIZEN_TEST_TEMP_ROOT leaf must equal KAIZEN_TEST_RUN_ID");
  if (!samePath(candidate, path.join(workRoot, runId)) || !isDescendant(workRoot, candidate)) {
    throw new Error(`extension test temp root escaped AI/work: ${candidate}`);
  }
  assertPlainDirectory(candidate);
  root = candidate;
  return root;
}

/** Allocate a deterministic numbered component with exclusive mkdir; never pre-delete or randomize. */
export function makeTestTempDir(prefix: string): string {
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(prefix) || prefix === "..") {
    throw new Error(`invalid test temp prefix: ${prefix}`);
  }
  for (let sequence = 1; sequence <= 1_000_000; sequence += 1) {
    const candidate = path.join(testTempRoot(), `${prefix}${String(sequence).padStart(6, "0")}`);
    try {
      fs.mkdirSync(candidate);
    } catch (error) {
      if (error && typeof error === "object" && "code" in error && error.code === "EEXIST") continue;
      throw error;
    }
    assertPlainDirectory(candidate);
    return candidate;
  }
  throw new Error("extension test component sequence space is exhausted");
}

/** Create a contained repository fixture and enforce the portable POSIX socket-path bound. */
export function makeSocketTestRepoRoot(): string {
  const candidate = makeTestTempDir("socket-");
  const socketPath = path.join(candidate, "AI", "runtime", "orchestration", "runtime", "control.sock");
  if (process.platform !== "win32" && Buffer.byteLength(socketPath, "utf-8") > MAX_POSIX_SOCKET_PATH_BYTES) {
    throw new Error(`socket fixture path exceeds the portable POSIX UDS limit: ${socketPath}`);
  }
  return candidate;
}

/** Require TEMP, TMP, TMPDIR, and os.tmpdir() to resolve to the inherited run root. */
export function assertAmbientTempIsPinned(): void {
  const expected = testTempRoot();
  for (const key of ["TEMP", "TMP", "TMPDIR"] as const) {
    const value = process.env[key];
    if (!value || !samePath(value, expected)) throw new Error(`${key} is not pinned to the extension test temp root`);
  }
  if (!samePath(os.tmpdir(), expected)) throw new Error("os.tmpdir() is not pinned to the extension test temp root");
}
