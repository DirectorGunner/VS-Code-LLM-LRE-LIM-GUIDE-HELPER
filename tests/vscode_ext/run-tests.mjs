/** Compile both extension projects once and run existing behavior checks in an owned work root. */
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const extension = path.join(root, "vscode_ext");
const work = path.join(root, "work");
const compiler = path.join(extension, "node_modules/typescript/bin/tsc");
const testFiles = fs.readdirSync(path.dirname(fileURLToPath(import.meta.url)))
  .filter((name) => /^test_.+\.mjs$/.test(name)).sort()
  .map((name) => path.join(root, "tests/vscode_ext", name));

function allocate() {
  if (process.platform === "win32") {
    const drive = path.parse(work).root.replace(/[\\/]+$/, "").toLowerCase();
    const systemDrive = (process.env.SystemDrive || "C:").replace(/[\\/]+$/, "").toLowerCase();
    assert.ok(drive !== systemDrive && drive !== "c:", "test root must not use the Windows system drive or C:");
  }
  assert.equal(fs.realpathSync(root), root, "repository directory must be physical");
  fs.mkdirSync(work, { recursive: true });
  assert.equal(fs.realpathSync(work), work, "test work directory must be physical");
  const stamp = new Date().toISOString().slice(0, 16).replace(/\D/g, "");
  const candidate = path.join(work, `${stamp}_extension_test_run`);
  fs.mkdirSync(candidate);
  return candidate;
}

assert.ok(testFiles.length, "no extension behavior test files were found");
assert.ok(fs.statSync(compiler).isFile(), "installed extension TypeScript compiler is required");
const scratch = allocate();
const owner = fs.lstatSync(scratch);
const output = path.join(scratch, "compiled");
const environment = {
  ...process.env,
  KAIZEN_RUNTIME_TEST_OUTPUT: output,
  TEMP: scratch,
  TMP: scratch,
  TMPDIR: scratch,
  NODE_COMPILE_CACHE: path.join(scratch, "node-cache"),
};
let interrupted;
/** @type {import("node:child_process").ChildProcess | undefined} */
let currentChild;
let stopping;
let stopError;
let rejectPending;

function stopOwned(reason) {
  interrupted = reason;
  if (stopping) return stopping;
  const child = currentChild;
  stopping = (async () => {
    if (!child?.pid) return;
    if (process.platform === "win32") {
      if (child.exitCode !== null || child.signalCode !== null) return;
      const killer = path.join(process.env.SystemRoot, "System32/taskkill.exe");
      const result = spawnSync(killer, ["/PID", String(child.pid), "/T", "/F"], {
        encoding: "utf8", shell: false, windowsHide: true, timeout: 30_000,
      });
      if (result.error) throw result.error;
      if (result.status !== 0 && child.exitCode === null && child.signalCode === null) {
        throw new Error(`owned child cleanup failed: ${result.stderr || result.stdout}`);
      }
    } else {
      const signalGroup = (signal) => {
        try { process.kill(-child.pid, signal); } catch (error) { if (error.code !== "ESRCH") throw error; }
      };
      signalGroup("SIGTERM");
      await new Promise((resolve) => setTimeout(resolve, 1000));
      signalGroup("SIGKILL");
    }
  })();
  return stopping;
}

function requestStop(reason) {
  stopOwned(reason).catch((error) => {
    stopError = error;
    rejectPending?.(error);
  });
}

const interruptInt = () => requestStop("SIGINT");
const interruptTerm = () => requestStop("SIGTERM");
process.on("SIGINT", interruptInt);
process.on("SIGTERM", interruptTerm);

async function run(label, arguments_) {
  if (interrupted) throw new Error(`extension checks interrupted by ${interrupted}`);
  console.log(label);
  const child = spawn(process.execPath, arguments_, {
    cwd: root, env: environment, stdio: "inherit", shell: false, windowsHide: true,
    detached: process.platform !== "win32",
  });
  currentChild = child;
  const timer = setTimeout(() => requestStop(`${label} timeout`), 120_000);
  try {
    const result = await new Promise((resolve, reject) => {
      rejectPending = reject;
      child.once("error", reject);
      child.once("close", (status, signal) => {
        currentChild = undefined;
        resolve({ status, signal });
      });
    });
    if (stopping) await stopping;
    if (stopError) throw stopError;
    if (interrupted) throw new Error(`extension checks interrupted: ${interrupted}`);
    if (result.signal) throw new Error(`${label} ended by ${result.signal}`);
    assert.notEqual(result.status, null, `${label} did not produce an exit status`);
    return result.status;
  } finally {
    clearTimeout(timer);
    rejectPending = undefined;
  }
}

function assertChildReaped() {
  const child = currentChild;
  if (child?.pid) {
    child.unref();
    throw new Error(`owned child PID ${child.pid} has not been reaped; retain ${scratch}`);
  }
}

console.log(`extension test root ${scratch}`);
try {
  let status = await run("Compile extension host", [compiler, "--project", path.join(extension, "tsconfig.json"),
    "--outDir", output, "--sourceMap", "false", "--noEmitOnError"]);
  if (status === 0) status = await run("Check extension webview", [compiler, "--project",
    path.join(extension, "src/webview/tsconfig.json"), "--noEmit"]);
  if (status === 0) status = await run("Run extension behavior checks", ["--test", "--test-timeout=30000", ...testFiles]);
  process.exitCode = interrupted ? 1 : status;
} catch (error) {
  console.error(error.stack ?? String(error));
  process.exitCode = 1;
} finally {
  try {
    assertChildReaped();
    const current = fs.lstatSync(scratch);
    assert.ok(current.isDirectory() && !current.isSymbolicLink(), "owned test root changed type");
    assert.equal(fs.realpathSync(scratch), scratch, "owned test root changed location");
    assert.equal(path.dirname(scratch), work, "owned test root escaped work/");
    assert.equal(current.dev, owner.dev, "owned test root changed device");
    assert.equal(current.ino, owner.ino, "owned test root changed identity");
    fs.rmSync(scratch, { recursive: true });
    assert.equal(fs.existsSync(scratch), false, "owned test root remains after cleanup");
    console.log(`extension test cleanup verified ${scratch}`);
  } catch (error) {
    console.error(`Extension test cleanup failed: ${error.stack ?? String(error)}`);
    process.exitCode = process.exitCode || 1;
  }
  process.removeListener("SIGINT", interruptInt);
  process.removeListener("SIGTERM", interruptTerm);
}
