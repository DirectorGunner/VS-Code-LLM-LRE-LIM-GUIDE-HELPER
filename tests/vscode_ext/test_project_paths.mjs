/** Project selection from the pointer export: a code folder and its Kaizen folder select one data root, the tool root
 * selects itself, the cache, transport and child working directory follow the selection, and nothing is created. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { createRequire } from "node:module";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const require = createRequire(import.meta.url);
const output = process.env.KAIZEN_RUNTIME_TEST_OUTPUT;
assert.ok(output);
const project = require(path.join(output, "src/projectPaths.js"));
const { SecureArtifactStore } = require(path.join(output, "src/artifactStore.js"));
const protocol = require(path.join(output, "src/protocol.js"));
const { daemonTerminalOptions } = require(path.join(output, "src/startDaemon.js"));
const { resolveRuntimeDevroot } = require(path.join(output, "src/rootContext.js"));

/** A scratch tool root whose runtime/projects.json names one project, and a scratch DEVROOT holding that project's
 * code folder and its Kaizen folder in PROJECTS. */
function fixture(t) {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), "project-paths-"));
  assert.ok(base.startsWith(path.dirname(output) + path.sep));
  t.after(() => fs.rmSync(base, { recursive: true }));
  const tool = path.join(base, "tool");
  const devroot = path.join(base, "dev");
  const source = path.join(devroot, "source");
  const data = path.join(devroot, "PROJECTS", "Kaizen_source");
  for (const folder of [path.join(tool, "runtime"), path.join(source, "src"), data]) fs.mkdirSync(folder, { recursive: true });
  fs.writeFileSync(path.join(tool, "runtime", "projects.json"), JSON.stringify({ projects: [{
    project_id: "prj_fixture", project: "source", data_root: "Kaizen_source", identity: "1:1",
    created_at: "2026-10-07T00:00:00Z", updated_at: "2026-10-07T00:00:00Z" }] }));
  return { base, tool, devroot, source, data, env: { DEVROOT: devroot } };
}

test("DEVROOT is required and never inferred from the installation parent", (t) => {
  const { tool, source } = fixture(t);
  assert.equal(resolveRuntimeDevroot(tool, undefined), undefined);
  assert.throws(() => project.configureProjectPaths(tool, source, {}), /DEVROOT/);
});

test("the code folder and its Kaizen folder each select the pointer's data root", async (t) => {
  const { tool, source, data, env } = fixture(t);
  fs.writeFileSync(path.join(source, "code.txt"), "owner source");
  const before = fs.readdirSync(source);
  for (const workspace of [data, path.join(source, "src"), source]) {
    assert.deepEqual(project.configureProjectPaths(tool, workspace, env), { tool, source, data });
  }
  const store = new SecureArtifactStore(source, "context");
  const value = await store.store(Buffer.from("selected text"), { origin: "selection" });
  assert.equal((await store.read(value.artifactRef, value.sha256, value.bytes)).toString(), "selected text");
  assert.ok(value.target.startsWith(data + path.sep));
  assert.equal(protocol.runtimeDir(tool), path.join(data, "runtime/orchestration/runtime"));
  assert.equal(protocol.pipeName(tool), `\\\\.\\pipe\\kaizen-${protocol.workspaceHash(data)}`);
  assert.equal(project.projectWorkingDirectory(tool), source);
  assert.equal(project.projectWorkingDirectory(data), data);
  const options = daemonTerminalOptions("fixture-python", tool, path.join(tool, "kaizen.py"), source);
  assert.equal(options.cwd, source);
  assert.deepEqual(options.env, {});
  assert.deepEqual(fs.readdirSync(source), before);
  assert.equal(fs.readFileSync(path.join(source, "code.txt"), "utf8"), "owner source");
});

test("two pointers carrying the code folder's name select the one whose identity is the folder's", (t) => {
  const { tool, devroot, source, data, env } = fixture(t);
  const renamed = path.join(devroot, "PROJECTS", "Kaizen_source_2");
  fs.mkdirSync(renamed);
  const info = fs.statSync(source, { bigint: true });
  // kaizen.py writes a volume wider than the 32 bits Node reports; its low 32 bits are Node's dev.
  const identity = `${(BigInt(1) << BigInt(40)) | (info.dev & BigInt(0xffffffff))}:${info.ino}`;
  const stamp = "2026-10-07T00:00:00Z";
  fs.writeFileSync(path.join(tool, "runtime", "projects.json"), JSON.stringify({ projects: [
    { project_id: "prj_older", project: "source", data_root: "Kaizen_source", identity: "1:1",
      created_at: stamp, updated_at: stamp },
    { project_id: "prj_renamed", project: "source", data_root: "Kaizen_source_2", identity,
      created_at: stamp, updated_at: stamp }] }));
  assert.deepEqual(project.configureProjectPaths(tool, source, env), { tool, source, data: renamed });
  assert.deepEqual(project.configureProjectPaths(tool, data, env), { tool, source, data });
});

test("a folder inside the tool root selects Kaizen, whose data root is the tool root", (t) => {
  const { tool, env } = fixture(t);
  for (const workspace of [tool, path.join(tool, "runtime")]) {
    assert.deepEqual(project.configureProjectPaths(tool, workspace, env), { tool, source: tool, data: tool });
  }
  assert.equal(project.projectWorkingDirectory(tool), tool);
  assert.equal(project.projectDataRoot(tool), tool);
});

test("a folder outside, a missing export, and an unregistered code folder are refused", (t) => {
  const { base, tool, devroot, source, env } = fixture(t);
  const outside = path.join(base, "elsewhere");
  const loose = path.join(devroot, "PROJECTS", "loose");
  const unregistered = path.join(devroot, "other");
  for (const folder of [outside, loose, unregistered]) fs.mkdirSync(folder);
  for (const workspace of [outside, devroot, loose]) {
    assert.throws(() => project.configureProjectPaths(tool, workspace, env), /must lie inside/);
  }
  assert.throws(() => project.configureProjectPaths(tool, unregistered, env), /manage projects initialize/);
  fs.rmSync(path.join(tool, "runtime", "projects.json"));
  assert.throws(() => project.configureProjectPaths(tool, source, env), /manage projects initialize/);
  assert.equal(project.projectWorkingDirectory(tool), tool);
});

test("the artifact store refuses a missing data root instead of making it", async (t) => {
  const { tool, source, data, env } = fixture(t);
  project.configureProjectPaths(tool, source, env);
  fs.rmSync(data, { recursive: true });
  const store = new SecureArtifactStore(source, "context");
  await assert.rejects(store.store(Buffer.from("text"), { origin: "selection" }), { code: "ENOENT" });
  assert.equal(fs.existsSync(data), false);
});
