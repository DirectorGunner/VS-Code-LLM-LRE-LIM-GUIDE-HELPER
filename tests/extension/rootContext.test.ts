import assert from "node:assert/strict";
import * as fs from "node:fs";
import test, { type TestContext } from "node:test";
import * as path from "node:path";

import {
  isValidKaizenRoot,
  parseMasterConfiguration,
  resolveMasterConfigurationWriteTarget,
  resolveRootContext,
  resolveRuntimeDevroot,
  serializeMasterConfiguration,
  writeMasterConfiguration,
} from "../../extension/src/rootContext";
import { extensionSource } from "./chatAssetsHelpers";
import { makeTestTempDir } from "./tempRoot";

class MemoryFiles {
  readonly entries = new Map<string, string>();
  exists(candidate: string): boolean { return this.isFile(candidate) || this.isDirectory(candidate); }
  isDirectory(candidate: string): boolean {
    const root = path.resolve(candidate);
    return [...this.entries].some(([entry]) => {
      const relative = path.relative(root, entry);
      return relative !== "" && relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
    });
  }
  isFile(candidate: string): boolean { return this.entries.has(path.resolve(candidate)); }
  readText(candidate: string): string {
    const value = this.entries.get(path.resolve(candidate));
    if (value === undefined) throw new Error("missing");
    return value;
  }
  realPath(candidate: string): string { return path.resolve(candidate); }
  seedRoot(root: string): void {
    for (const relative of ["kaizen.py", path.join("kaizen_components", "db_schema.py"), "Kaizen_System.md"]) {
      this.entries.set(path.resolve(root, relative), "ok");
    }
  }
}

/** Seed the exact root sentinels into one physical test directory. */
function seedPhysicalRoot(root: string): void {
  fs.mkdirSync(path.join(root, "kaizen_components"), { recursive: true });
  fs.writeFileSync(path.join(root, "kaizen.py"), "ok", "utf-8");
  fs.writeFileSync(path.join(root, "kaizen_components", "db_schema.py"), "ok", "utf-8");
  fs.writeFileSync(path.join(root, "Kaizen_System.md"), "ok", "utf-8");
}

/** Create a directory junction/symlink and skip only when the host forbids that primitive. */
function createDirectoryLink(t: TestContext, target: string, link: string): boolean {
  try {
    fs.symlinkSync(target, link, process.platform === "win32" ? "junction" : "dir");
    return true;
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    if (code === "EPERM" || code === "EACCES" || code === "ENOTSUP") {
      t.skip(`directory links unavailable: ${code}`);
      return false;
    }
    throw error;
  }
}

/** Create a file symlink and skip only when Windows policy forbids it. */
function createFileLink(t: TestContext, target: string, link: string): boolean {
  try {
    fs.symlinkSync(target, link, "file");
    return true;
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    if (code === "EPERM" || code === "EACCES" || code === "ENOTSUP") {
      t.skip(`file links unavailable: ${code}`);
      return false;
    }
    throw error;
  }
}

test("seeded workspace wins over configured master and keeps roots distinct", () => {
  const files = new MemoryFiles();
  const workspace = path.resolve("D:/projects/seeded");
  files.seedRoot(workspace);
  const context = resolveRootContext([workspace], "D:/dev", undefined, files);
  assert.deepEqual({ root: context.kaizenRoot, workspace: context.workspaceRoot, source: context.source }, {
    root: workspace, workspace, source: "seeded",
  });
});

test("runtime DEVROOT falls back to the validated Kaizen root parent when the process snapshot is missing", () => {
  const files = new MemoryFiles();
  const devroot = path.resolve("D:/dev");
  const root = path.join(devroot, "agent-kaizen");
  files.seedRoot(root);
  assert.equal(resolveRuntimeDevroot(root, undefined, files), devroot);
  assert.equal(resolveRuntimeDevroot(root, path.resolve("D:/missing"), files), devroot);
  assert.equal(resolveRuntimeDevroot(null, undefined, files), undefined);
});

test("renamed seeded clone is discovered from sentinels instead of its folder name", () => {
  const files = new MemoryFiles();
  const workspace = path.resolve("D:/projects/customer-toolkit-renamed");
  files.seedRoot(workspace);
  const before = [...files.entries];
  const context = resolveRootContext([workspace], "D:/dev", undefined, files);
  assert.equal(context.kaizenRoot, workspace);
  assert.equal(context.workspaceRoot, workspace);
  assert.equal(context.source, "seeded");
  assert.deepEqual([...files.entries], before);
});

test("non-seeded workspace uses only an exact contained configured master", () => {
  const files = new MemoryFiles();
  const devroot = path.resolve("D:/dev");
  const master = path.resolve(devroot, "agent-kaizen");
  const config = path.resolve(devroot, "agent-kaizen-setup", "kaizen-extension.json");
  files.seedRoot(master);
  files.entries.set(config, JSON.stringify({ version: 1, masterProject: "$DEVROOT/agent-kaizen" }));
  const context = resolveRootContext([path.resolve("D:/projects/plain")], devroot, undefined, files);
  assert.equal(context.kaizenRoot, master);
  assert.equal(context.source, "configured-master");
});

test("renamed configured master governs a non-seeded workspace without mutating it", () => {
  const files = new MemoryFiles();
  const devroot = path.resolve("D:/dev");
  const master = path.resolve(devroot, "kaizen-master-renamed");
  const workspace = path.resolve("D:/projects/plain-target");
  const config = path.resolve(devroot, "agent-kaizen-setup", "kaizen-extension.json");
  files.seedRoot(master);
  files.entries.set(config, JSON.stringify({ version: 1, masterProject: "$DEVROOT/kaizen-master-renamed" }));
  const before = [...files.entries];
  const context = resolveRootContext([workspace], devroot, undefined, files);
  assert.equal(context.kaizenRoot, master);
  assert.equal(context.workspaceRoot, workspace);
  assert.equal(context.source, "configured-master");
  assert.deepEqual([...files.entries], before);
});

test("multi-root resolution follows the active target instead of another seeded root", () => {
  const files = new MemoryFiles();
  const first = path.resolve("D:/projects/first-seeded");
  const active = path.resolve("D:/projects/active-seeded-renamed");
  files.seedRoot(first);
  files.seedRoot(active);
  const context = resolveRootContext([first, active], "D:/dev", active, files);
  assert.equal(context.kaizenRoot, active);
  assert.equal(context.workspaceRoot, active);
  assert.equal(context.source, "seeded");
});

test("unconfigured non-seeded workspace remains unavailable without automatic mutation", () => {
  const files = new MemoryFiles();
  const workspace = path.resolve("D:/projects/unrelated");
  const before = [...files.entries];
  const context = resolveRootContext([workspace], undefined, undefined, files);
  assert.equal(context.kaizenRoot, null);
  assert.equal(context.workspaceRoot, workspace);
  assert.equal(context.source, "unavailable");
  assert.match(context.reason ?? "", /DEVROOT is unavailable/);
  assert.deepEqual([...files.entries], before);
});

test("malformed, extra-key, escaping, and invalid roots fail unavailable", () => {
  const devroot = path.resolve("D:/dev");
  assert.equal(parseMasterConfiguration({ version: 1, masterProject: "$DEVROOT/../escape" }, devroot), undefined);
  assert.equal(parseMasterConfiguration({ version: 1, masterProject: "D:/dev/root" }, devroot), undefined);
  assert.equal(parseMasterConfiguration({ version: 1, masterProject: "$DEVROOT/root", extra: true }, devroot), undefined);
  const files = new MemoryFiles();
  files.entries.set(path.resolve(devroot, "agent-kaizen-setup", "kaizen-extension.json"), "{}");
  assert.equal(resolveRootContext([path.resolve("D:/plain")], devroot, undefined, files).source, "unavailable");
  assert.equal(isValidKaizenRoot(path.resolve("D:/missing"), files), false);
});

test("portable serialization round-trips without machine-specific path text", () => {
  const files = new MemoryFiles();
  const devroot = path.resolve("D:/dev");
  const master = path.resolve(devroot, "agent-kaizen");
  files.seedRoot(master);
  const text = serializeMasterConfiguration(master, devroot, files);
  assert.equal(text, `${JSON.stringify({ version: 1, masterProject: "$DEVROOT/agent-kaizen" })}\n`);
  assert.equal(parseMasterConfiguration(JSON.parse(text), devroot), master);
  assert.throws(() => serializeMasterConfiguration(path.resolve("E:/elsewhere"), devroot, files), /DENIED_MASTER_PROJECT_OUTSIDE_DEVROOT/);
});

test("a configured master whose physical identity changes volume is rejected", () => {
  class VolumeMappedFiles extends MemoryFiles {
    override realPath(candidate: string): string {
      const resolved = path.resolve(candidate);
      const lexicalMaster = path.resolve("D:/dev/agent-kaizen");
      const relative = path.relative(lexicalMaster, resolved);
      if (relative === "" || (relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative))) {
        return path.resolve("E:/physical-escape", relative);
      }
      return resolved;
    }
  }
  const files = new VolumeMappedFiles();
  const devroot = path.resolve("D:/dev");
  const master = path.join(devroot, "agent-kaizen");
  files.seedRoot(master);
  files.entries.set(path.join(devroot, "agent-kaizen-setup", "kaizen-extension.json"), JSON.stringify({ version: 1, masterProject: "$DEVROOT/agent-kaizen" }));
  assert.equal(resolveRootContext([path.resolve("D:/plain")], devroot, undefined, files).source, "unavailable");
});

test("a seeded sentinel that escapes through a real directory junction is rejected", (t) => {
  const fixture = makeTestTempDir("root-seeded-junction-");
  const workspace = path.join(fixture, "workspace");
  const outsideComponents = path.join(fixture, "outside-components");
  fs.mkdirSync(workspace, { recursive: true });
  fs.mkdirSync(outsideComponents, { recursive: true });
  fs.writeFileSync(path.join(workspace, "kaizen.py"), "ok", "utf-8");
  fs.writeFileSync(path.join(workspace, "Kaizen_System.md"), "ok", "utf-8");
  fs.writeFileSync(path.join(outsideComponents, "db_schema.py"), "ok", "utf-8");
  if (!createDirectoryLink(t, outsideComponents, path.join(workspace, "kaizen_components"))) return;
  assert.equal(isValidKaizenRoot(workspace), false);
  assert.equal(resolveRootContext([workspace], undefined).source, "unavailable");
});

test("a seeded sentinel that escapes through a real file symlink is rejected", (t) => {
  const fixture = makeTestTempDir("root-seeded-symlink-");
  const workspace = path.join(fixture, "workspace");
  const outsideMarker = path.join(fixture, "outside-marker.md");
  seedPhysicalRoot(workspace);
  fs.unlinkSync(path.join(workspace, "Kaizen_System.md"));
  fs.writeFileSync(outsideMarker, "ok", "utf-8");
  if (!createFileLink(t, outsideMarker, path.join(workspace, "Kaizen_System.md"))) return;
  assert.equal(isValidKaizenRoot(workspace), false);
});

test("a configured master that escapes canonical DEVROOT through a real junction is rejected", (t) => {
  const fixture = makeTestTempDir("root-master-junction-");
  const devroot = path.join(fixture, "devroot");
  const outsideMaster = path.join(fixture, "outside-master");
  const configuredMaster = path.join(devroot, "master");
  const setup = path.join(devroot, "agent-kaizen-setup");
  fs.mkdirSync(setup, { recursive: true });
  seedPhysicalRoot(outsideMaster);
  if (!createDirectoryLink(t, outsideMaster, configuredMaster)) return;
  fs.writeFileSync(path.join(setup, "kaizen-extension.json"), JSON.stringify({ version: 1, masterProject: "$DEVROOT/master" }), "utf-8");
  const context = resolveRootContext([path.join(fixture, "plain")], devroot);
  assert.equal(context.source, "unavailable");
  assert.match(context.reason ?? "", /configured Kaizen master project is missing or invalid/);
});

test("a master configuration read through an escaping setup junction is rejected", (t) => {
  const fixture = makeTestTempDir("root-config-read-junction-");
  const devroot = path.join(fixture, "devroot");
  const master = path.join(devroot, "master");
  const outsideSetup = path.join(fixture, "outside-setup");
  fs.mkdirSync(devroot, { recursive: true });
  fs.mkdirSync(outsideSetup, { recursive: true });
  seedPhysicalRoot(master);
  fs.writeFileSync(path.join(outsideSetup, "kaizen-extension.json"), JSON.stringify({ version: 1, masterProject: "$DEVROOT/master" }), "utf-8");
  if (!createDirectoryLink(t, outsideSetup, path.join(devroot, "agent-kaizen-setup"))) return;
  const context = resolveRootContext([path.join(fixture, "plain")], devroot);
  assert.equal(context.source, "unavailable");
  assert.match(context.reason ?? "", /No valid Kaizen master configuration/);
});

test("flat configuration writes resolve inside canonical DEVROOT and reject an escaping setup junction", (t) => {
  const fixture = makeTestTempDir("root-config-write-junction-");
  const devroot = path.join(fixture, "safe-devroot");
  const outsideSetup = path.join(fixture, "outside-setup");
  fs.mkdirSync(devroot, { recursive: true });
  fs.mkdirSync(outsideSetup, { recursive: true });
  const configuration = path.join(devroot, "agent-kaizen-setup", "kaizen-extension.json");
  const initial = resolveMasterConfigurationWriteTarget(configuration, devroot);
  assert.equal(initial.setupDirectory, path.join(fs.realpathSync.native(devroot), "agent-kaizen-setup"));
  writeMasterConfiguration(configuration, "first\n", devroot);
  const ready = resolveMasterConfigurationWriteTarget(configuration, devroot);
  assert.equal(ready.configurationPath, path.join(initial.setupDirectory, "kaizen-extension.json"));
  assert.equal(fs.readFileSync(ready.configurationPath, "utf-8"), "first\n");
  writeMasterConfiguration(configuration, "second\n", devroot);
  assert.equal(fs.readFileSync(ready.configurationPath, "utf-8"), "second\n");
  assert.deepEqual(fs.readdirSync(initial.setupDirectory), ["kaizen-extension.json"]);

  const escapedDevroot = path.join(fixture, "escaped-devroot");
  const escapedSetup = path.join(escapedDevroot, "agent-kaizen-setup");
  const escapedConfiguration = path.join(escapedSetup, "kaizen-extension.json");
  fs.mkdirSync(escapedDevroot, { recursive: true });
  if (!createDirectoryLink(t, outsideSetup, escapedSetup)) return;
  assert.throws(() => resolveMasterConfigurationWriteTarget(escapedConfiguration, escapedDevroot), /DENIED_MASTER_CONFIGURATION_PATH/);
  assert.throws(() => writeMasterConfiguration(escapedConfiguration, "denied\n", escapedDevroot), /DENIED_MASTER_CONFIGURATION_PATH/);
  assert.deepEqual(fs.readdirSync(outsideSetup), []);
});

test("physical identity changes during sentinel validation fail closed", () => {
  class RacingFiles extends MemoryFiles {
    private calls = 0;
    override realPath(candidate: string): string {
      const resolved = path.resolve(candidate);
      const sentinel = path.resolve("D:/projects/racing", "Kaizen_System.md");
      if (resolved !== sentinel) return resolved;
      this.calls += 1;
      return this.calls === 1 ? resolved : path.resolve("E:/race-winner/Kaizen_System.md");
    }
  }
  const files = new RacingFiles();
  const workspace = path.resolve("D:/projects/racing");
  files.seedRoot(workspace);
  assert.equal(isValidKaizenRoot(workspace, files), false);
  assert.equal(resolveRootContext([workspace], undefined, undefined, files).source, "unavailable");
});

test("master selection keeps modal confirmation ahead of the physical write", () => {
  const source = extensionSource();
  const start = source.indexOf('registerCommand("kaizen.selectMasterProject"');
  const end = source.indexOf('registerCommand("kaizen.approve"', start);
  const selection = source.slice(start, end);
  const confirmation = selection.indexOf("{ modal: true }");
  const accepted = selection.indexOf('if (choice !== "Select Master Project") return;');
  const write = selection.indexOf("writeMasterConfiguration(");
  assert.ok(start >= 0 && end > start && confirmation >= 0 && accepted > confirmation && write > accepted);
});

test("extension activation shares the resolved runtime DEVROOT across runtime and master commands", () => {
  const source = extensionSource();
  assert.match(source, /const runtimeDevroot = resolveRuntimeDevroot\(root, process\.env\.DEVROOT\);/);
  const start = source.indexOf('registerCommand("kaizen.selectMasterProject"');
  const end = source.indexOf('registerCommand("kaizen.approve"', start);
  const selection = source.slice(start, end);
  assert.match(selection, /const devroot = runtimeDevroot;/);
  assert.doesNotMatch(selection, /process\.env\.DEVROOT/);
});
