import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { test } from "node:test";

import { InterpreterUnavailableError, resolvePython } from "../../extension/src/kaizenCli";
import { assertAmbientTempIsPinned, makeSocketTestRepoRoot, makeTestTempDir, testTempRoot } from "./tempRoot";

test("test runner pins ambient temp variables to its guarded D-workspace root", () => {
  assertAmbientTempIsPinned();
  const root = testTempRoot();
  const child = makeTestTempDir("temp-root-proof-");
  assert.equal(path.dirname(child), root);
  fs.rmSync(child, { recursive: true, force: true });
});

test("POSIX daemon fixtures keep real control sockets beneath AI/work and within the portable UDS limit", { skip: process.platform === "win32" }, () => {
  const socketRoot = makeSocketTestRepoRoot();
  const repoRoot = path.resolve(process.cwd(), "..");
  const workRoot = path.join(repoRoot, "AI", "work");
  const socketPath = path.join(socketRoot, "AI", "work", "orchestration", "runtime", "control.sock");
  assert.ok(path.relative(workRoot, socketRoot) && !path.relative(workRoot, socketRoot).startsWith(".."));
  assert.ok(Buffer.byteLength(socketPath, "utf-8") <= 103, socketPath);
});

test("test entrypoint routes npm and every child beneath guarded AI/work scratch", () => {
  const extensionRoot = path.resolve(process.cwd());
  const repoRoot = path.resolve(extensionRoot, "..");
  const runner = fs.readFileSync(path.join(repoRoot, "tests", "extension", "run-tests.mjs"), "utf-8");
  const npmrc = fs.readFileSync(path.join(extensionRoot, ".npmrc"), "utf-8");
  // Deliberate source-level tamper guard: update these wiring assertions when refactoring the runner.
  assert.match(runner, /if \(!isDescendant\(WORK_ROOT, candidate\)\)/);
  assert.match(runner, /KAIZEN_TEST_TEMP_ROOT: runRoot/);
  assert.match(runner, /TEMP: runRoot[\s\S]*TMP: runRoot[\s\S]*TMPDIR: runRoot/);
  assert.match(runner, /PYTHONPYCACHEPREFIX: path\.join\(runRoot, "pycache"\)/);
  assert.match(runner, /NODE_COMPILE_CACHE: path\.join\(runRoot, "node-compile-cache"\)/);
  assert.match(runner, /const compiledRoot = path\.join\(runRoot, "compiled"\)/);
  assert.match(runner, /sharedPython\(\{ repoRoot: REPO_ROOT, env \}\)/);
  assert.match(npmrc, /cache=\.\.\/AI\/work\/test-temp\/npm-cache/);
  assert.match(npmrc, /logs-dir=\.\.\/AI\/work\/test-temp\/npm-logs/);
});

test("unset Python selectors discover the shared sibling venv without a nonexistent fs API", () => {
  const extensionRoot = path.resolve(process.cwd());
  const repoRoot = path.resolve(extensionRoot, "..");
  const selector = require(path.join(repoRoot, "tests", "extension", "pythonSelection.cjs")) as {
    sharedPython(options: { env: NodeJS.ProcessEnv; platform: NodeJS.Platform; repoRoot: string }): string;
  };
  const selected = selector.sharedPython({ env: {}, platform: process.platform, repoRoot });
  const expected =
    process.platform === "win32"
      ? path.join(path.dirname(repoRoot), "Python", "venvs", "kaizen", "Scripts", "python.exe")
      : path.join(path.dirname(repoRoot), "Python", "venvs", "kaizen", "bin", "python");
  if (fs.existsSync(expected) && fs.statSync(expected).isFile()) {
    assert.equal(path.resolve(selected), path.resolve(expected));
  } else {
    assert.equal(selected, process.platform === "win32" ? "python.exe" : "python3");
  }
});

test("Python selector precedence and DEVROOT override are explicit", () => {
  const extensionRoot = path.resolve(process.cwd());
  const repoRoot = path.resolve(extensionRoot, "..");
  const selector = require(path.join(repoRoot, "tests", "extension", "pythonSelection.cjs")) as {
    sharedPython(options: { env: NodeJS.ProcessEnv; platform: NodeJS.Platform; repoRoot: string }): string;
  };
  assert.equal(selector.sharedPython({ env: { KAIZEN_PYTHON: "  kaizen-override  ", PYTHON: "python-override" }, platform: process.platform, repoRoot }), "kaizen-override");
  assert.equal(selector.sharedPython({ env: { PYTHON: "  python-override  " }, platform: process.platform, repoRoot }), "python-override");

  const devRoot = makeTestTempDir("python-devroot-");
  const candidate = process.platform === "win32"
    ? path.join(devRoot, "Python", "venvs", "kaizen", "Scripts", "python.exe")
    : path.join(devRoot, "Python", "venvs", "kaizen", "bin", "python");
  fs.mkdirSync(path.dirname(candidate), { recursive: true });
  fs.writeFileSync(candidate, "fixture");
  assert.equal(selector.sharedPython({ env: { DEVROOT: `${devRoot}${path.sep}` }, platform: process.platform, repoRoot: `${repoRoot}${path.sep}` }), candidate);
  fs.rmSync(devRoot, { recursive: true, force: true });
});

test("extension Python resolution finds the repo-parent shared venv without DEVROOT", () => {
  const devRoot = makeTestTempDir("extension-python-parent-");
  const repoRoot = path.join(devRoot, "agent-kaizen");
  const candidate = process.platform === "win32"
    ? path.join(devRoot, "Python", "venvs", "kaizen", "Scripts", "python.exe")
    : path.join(devRoot, "Python", "venvs", "kaizen", "bin", "python");
  fs.mkdirSync(repoRoot, { recursive: true });
  fs.mkdirSync(path.dirname(candidate), { recursive: true });
  fs.writeFileSync(candidate, "fixture");
  const prior = process.env.DEVROOT;
  try {
    delete process.env.DEVROOT;
    assert.equal(resolvePython(repoRoot, ""), candidate);
    const invalidDevRoot = path.join(devRoot, "invalid-devroot");
    const invalidCandidate = process.platform === "win32"
      ? path.join(invalidDevRoot, "Python", "venvs", "kaizen", "Scripts", "python.exe")
      : path.join(invalidDevRoot, "Python", "venvs", "kaizen", "bin", "python");
    fs.mkdirSync(invalidCandidate, { recursive: true });
    process.env.DEVROOT = invalidDevRoot;
    assert.equal(resolvePython(repoRoot, ""), candidate);
    assert.equal(resolvePython(repoRoot, "  configured-python  "), "configured-python");
  } finally {
    if (prior === undefined) delete process.env.DEVROOT;
    else process.env.DEVROOT = prior;
    fs.rmSync(devRoot, { recursive: true, force: true });
  }
});

test("an absent managed environment refuses instead of returning an ambient PATH interpreter", () => {
  // UIX-092: "an empty setting MUST resolve only the canonical managed environment rather than an
  // ambient one found on an inherited search path." This resolver used to return "python.exe"/"python3".
  const devRoot = makeTestTempDir("extension-python-absent-");
  const repoRoot = path.join(devRoot, "agent-kaizen");
  fs.mkdirSync(repoRoot, { recursive: true });
  const prior = process.env.DEVROOT;
  try {
    delete process.env.DEVROOT;
    assert.throws(() => resolvePython(repoRoot, ""), (error: unknown) => {
      assert.ok(error instanceof InterpreterUnavailableError, "an absent managed environment is a typed refusal");
      const message = (error as InterpreterUnavailableError).message;
      assert.equal((error as InterpreterUnavailableError).code, "DENIED_INTERPRETER_UNAVAILABLE");
      assert.doesNotMatch(message, /(^|[^\w.])python3?(\.exe)?\s*$/);
      assert.match(message, /kaizen\.pythonPath/);
      assert.match(message, /venvs/);
      return true;
    });
  } finally {
    if (prior === undefined) delete process.env.DEVROOT;
    else process.env.DEVROOT = prior;
    fs.rmSync(devRoot, { recursive: true, force: true });
  }
});
