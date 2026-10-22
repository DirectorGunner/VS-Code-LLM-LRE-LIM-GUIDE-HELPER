/** Kaizen root discovery and kaizen.masterProject selection over real fixture folders inside the runner's owned folder. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { createRequire } from "node:module";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const output = process.env.KAIZEN_RUNTIME_TEST_OUTPUT;
assert.ok(output, "KAIZEN_RUNTIME_TEST_OUTPUT must name the fresh TypeScript output");
const { checkMasterProject, clearMasterProject, resolveRootContext, resolveRuntimeDevroot, saveMasterProject } = require(path.join(output, "src/rootContext.js"));
const { machineScopedSetting } = require(path.join(output, "src/workspaceTrust.js"));

/** vscode.ConfigurationTarget.Global, the user scope the command writes. */
const USER_TARGET = 1;
const SETTING = "kaizen.masterProject";
const SENTINELS = ["kaizen.py", "kaizen_components/db_schema.py", "docs/KAIZEN_SYSTEM.md"];

const samePath = (left, right) => process.platform === "win32" ? left.toLowerCase() === right.toLowerCase() : left === right;
const inside = (parent, child) => {
  const relative = path.relative(parent, child);
  return relative === "" || (relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative));
};

// Fixtures live only in the runner's owned work/<stamp>_extension_test_run folder, which os.tmpdir() must name.
const repository = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const owned = fs.realpathSync.native(path.dirname(output));
assert.ok(samePath(path.dirname(owned), fs.realpathSync.native(path.join(repository, "work"))), "the owned folder must sit directly under work/");
const temporary = fs.realpathSync.native(os.tmpdir());
assert.ok(inside(owned, temporary), "os.tmpdir() must point inside the runner's owned folder");
const base = fs.mkdtempSync(path.join(temporary, "root-context-"));

/** Create a folder holding the three Kaizen sentinel files and return its canonical path. */
function kaizenFixture(folder) {
  for (const relative of SENTINELS) {
    const file = path.join(folder, ...relative.split("/"));
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, "# root-context fixture\n");
  }
  return fs.realpathSync.native(folder);
}

const devrootFolder = path.join(base, "devroot");
const external = path.join(devrootFolder, "external-project");
fs.mkdirSync(external, { recursive: true });
fs.writeFileSync(path.join(external, "README.md"), "# ordinary external project\n");
const kaizenA = kaizenFixture(path.join(devrootFolder, "kaizen-a"));
const kaizenB = kaizenFixture(path.join(devrootFolder, "kaizen-b"));
const kaizenVariable = kaizenFixture(path.join(devrootFolder, "kaizen-variable"));
const kaizenWorkspace = kaizenFixture(path.join(devrootFolder, "kaizen-workspace"));
const kaizenInvalidated = kaizenFixture(path.join(devrootFolder, "kaizen-invalidated"));
const kaizenOutside = kaizenFixture(path.join(base, "outside", "kaizen-outside"));
const notKaizen = path.join(devrootFolder, "not-kaizen");
fs.mkdirSync(notKaizen, { recursive: true });
fs.writeFileSync(path.join(notKaizen, "kaizen.py"), "# one sentinel only\n");
const devroot = resolveRuntimeDevroot(null, devrootFolder);
assert.ok(devroot && samePath(devroot, fs.realpathSync.native(devrootFolder)), "the fixture DEVROOT must resolve");
const externalRoot = path.resolve(external);

test("an ordinary external project with a valid KAIZEN takes the tool root from KAIZEN", () => {
  assert.deepEqual(resolveRootContext([external], kaizenVariable, undefined, devroot),
    { kaizenRoot: kaizenVariable, workspaceRoot: externalRoot, source: "kaizen-variable" });
});

test("KAIZEN unset or invalid with a valid selection takes the selection", () => {
  for (const kaizen of [undefined, "", "   ", notKaizen, path.join(base, "missing"), "relative-kaizen", kaizenOutside + "-absent"]) {
    assert.deepEqual(resolveRootContext([external], kaizen, kaizenA, devroot),
      { kaizenRoot: kaizenA, workspaceRoot: externalRoot, source: "selected" }, `KAIZEN=${kaizen}`);
  }
});

test("with neither KAIZEN nor a selection the root is unavailable and the reason names every candidate and the command", () => {
  for (const kaizen of [undefined, notKaizen]) {
    const context = resolveRootContext([external], kaizen, undefined, devroot);
    assert.equal(context.source, "unavailable");
    assert.equal(context.kaizenRoot, null);
    assert.equal(context.workspaceRoot, externalRoot);
    assert.ok(context.reason.includes(`the open workspace ${externalRoot} is not a Kaizen root`), context.reason);
    assert.ok(context.reason.includes(kaizen ? `KAIZEN (${kaizen}) is not a Kaizen root` : "KAIZEN is not set"), context.reason);
    assert.ok(context.reason.includes("the user setting kaizen.masterProject selects no master project"), context.reason);
    assert.ok(context.reason.includes("Kaizen: Select Master Project"), context.reason);
  }
});

test("an invalid selection is refused by the sentinel check", () => {
  for (const selected of [notKaizen, path.join(devrootFolder, "missing"), "relative-selection"]) {
    const refusal = `the selected master project ${selected} is not a Kaizen root`;
    assert.deepEqual(checkMasterProject(selected, devroot), { refusal });
    const context = resolveRootContext([external], undefined, selected, devroot);
    assert.equal(context.source, "unavailable");
    assert.equal(context.kaizenRoot, null);
    assert.ok(context.reason.includes(refusal), context.reason);
  }
});

test("a Kaizen root outside the runtime DEVROOT and any selection without a runtime DEVROOT are refused", () => {
  const outside = `the selected master project ${kaizenOutside} lies outside DEVROOT ${devroot}`;
  assert.deepEqual(checkMasterProject(kaizenOutside, devroot), { refusal: outside });
  const refused = resolveRootContext([external], undefined, kaizenOutside, devroot);
  assert.equal(refused.source, "unavailable");
  assert.ok(refused.reason.includes(outside), refused.reason);
  for (const unknown of [resolveRuntimeDevroot(null, undefined), resolveRuntimeDevroot(null, path.join(base, "missing-devroot"))]) {
    assert.equal(unknown, undefined);
    const refusal = `the selected master project ${kaizenA} is refused because DEVROOT is unknown`;
    assert.deepEqual(checkMasterProject(kaizenA, unknown), { refusal });
    const context = resolveRootContext([external], undefined, kaizenA, unknown);
    assert.equal(context.source, "unavailable");
    assert.ok(context.reason.includes(refusal), context.reason);
  }
});

test("a Kaizen workspace outranks KAIZEN and the selection, and KAIZEN outranks the selection", () => {
  assert.deepEqual(resolveRootContext([kaizenWorkspace], kaizenVariable, kaizenA, devroot),
    { kaizenRoot: kaizenWorkspace, workspaceRoot: path.resolve(kaizenWorkspace), source: "seeded" });
  const variable = resolveRootContext([external], kaizenVariable, kaizenA, devroot);
  assert.deepEqual(variable, { kaizenRoot: kaizenVariable, workspaceRoot: externalRoot, source: "kaizen-variable" });
  assert.notEqual(variable.kaizenRoot, kaizenA);
});

test("save, reload, change, clear, and a selection invalidated after its save round-trip through an isolated profile", async () => {
  const settingsFile = path.join(base, "profile", "User", "settings.json");
  const readUser = () => (fs.existsSync(settingsFile) ? JSON.parse(fs.readFileSync(settingsFile, "utf8")) : {});
  /** A fresh reader over the isolated profile's user settings, shaped like the kaizen configuration section. */
  const profileConfiguration = (workspaceValue) => ({
    inspect(section) {
      assert.equal(section, "masterProject");
      const user = readUser();
      return {
        key: SETTING,
        defaultValue: "",
        ...(Object.hasOwn(user, SETTING) ? { globalValue: user[SETTING] } : {}),
        ...(workspaceValue ? { workspaceValue, workspaceFolderValue: workspaceValue } : {}),
      };
    },
    async update(section, value, target) {
      assert.equal(section, "masterProject");
      assert.equal(target, USER_TARGET);
      const user = readUser();
      if (value === undefined) delete user[SETTING];
      else user[SETTING] = value;
      fs.mkdirSync(path.dirname(settingsFile), { recursive: true });
      fs.writeFileSync(settingsFile, `${JSON.stringify(user, null, 2)}\n`);
    },
  });
  const setting = () => {
    const configuration = profileConfiguration();
    return { writeUserValue: (value) => configuration.update("masterProject", value, USER_TARGET) };
  };
  /** A window reload: a fresh reader, the user-or-default read, then the activation's resolution. */
  const reload = (kaizen, workspaceValue) => {
    const selected = machineScopedSetting(profileConfiguration(workspaceValue).inspect("masterProject"));
    return resolveRootContext([external], kaizen, selected, devroot);
  };

  assert.deepEqual(await saveMasterProject(setting(), notKaizen, devroot), { refusal: `the selected master project ${notKaizen} is not a Kaizen root` });
  assert.deepEqual(await saveMasterProject(setting(), kaizenOutside, devroot), { refusal: `the selected master project ${kaizenOutside} lies outside DEVROOT ${devroot}` });
  assert.equal(fs.existsSync(settingsFile), false, "a refused selection writes nothing");

  assert.deepEqual(await saveMasterProject(setting(), kaizenA, devroot), { root: kaizenA });
  assert.deepEqual(readUser(), { [SETTING]: kaizenA });
  for (const kaizen of [undefined, notKaizen]) {
    assert.deepEqual(reload(kaizen), { kaizenRoot: kaizenA, workspaceRoot: externalRoot, source: "selected" });
  }
  assert.equal(reload(kaizenVariable).source, "kaizen-variable", "a valid KAIZEN keeps the saved selection a fallback");

  assert.deepEqual(await saveMasterProject(setting(), kaizenB, devroot), { root: kaizenB });
  assert.deepEqual(reload(undefined), { kaizenRoot: kaizenB, workspaceRoot: externalRoot, source: "selected" });

  await clearMasterProject(setting());
  assert.deepEqual(readUser(), {});
  assert.equal(profileConfiguration().inspect("masterProject").globalValue, undefined);
  assert.equal(reload(undefined).source, "unavailable");
  assert.equal(reload(undefined, kaizenA).source, "unavailable", "a workspace or folder value never selects the root");

  assert.deepEqual(await saveMasterProject(setting(), kaizenInvalidated, devroot), { root: kaizenInvalidated });
  assert.equal(reload(undefined).source, "selected");
  const sentinel = path.join(kaizenInvalidated, "docs", "KAIZEN_SYSTEM.md");
  fs.renameSync(sentinel, `${sentinel}.moved`);
  const invalidated = reload(undefined);
  assert.equal(invalidated.source, "unavailable");
  assert.equal(invalidated.kaizenRoot, null);
  assert.ok(invalidated.reason.includes(`the selected master project ${kaizenInvalidated} is not a Kaizen root`), invalidated.reason);
});
