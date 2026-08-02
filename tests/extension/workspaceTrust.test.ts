/**
 * UIX-092 acceptance tests: one central executable trust gate, a machine-scoped interpreter setting,
 * and no ambient-`python` fallback. Every assertion here maps to a clause of the rule:
 *
 *  - "Workspace content MUST NOT select or start an executable"        -> machineScopedSetting
 *  - "the interpreter setting MUST be machine-scoped"                  -> machineScopedSetting + package.json
 *  - "an empty setting MUST resolve only the canonical managed environment" -> interpreter() / resolvePython
 *  - "Every executable action MUST pass one central trust gate"        -> assert() + the source inventory test
 *  - "an untrusted workspace MUST run no executable feature"           -> untrusted denial tests
 *  - "Revoking trust MUST block new executable actions and MUST NOT terminate ... on process id alone"
 *                                                                      -> revocation test + no-process.kill guard
 */
import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { test } from "node:test";

import { InterpreterUnavailableError } from "../../extension/src/kaizenCli";
import { DENIED_WORKSPACE_UNTRUSTED, ExecutableAuthority, ExecutableDenied, machineScopedSetting } from "../../extension/src/workspaceTrust";
import { makeTestTempDir } from "./tempRoot";

const extensionRoot = () => path.resolve(process.cwd());

/** Build a devroot holding the canonical managed environment and return both paths. */
function managedEnvironment(prefix: string): { devroot: string; kaizenRoot: string; interpreter: string } {
  const devroot = makeTestTempDir(prefix);
  const kaizenRoot = path.join(devroot, "agent-kaizen");
  const interpreter = process.platform === "win32"
    ? path.join(devroot, "Python", "venvs", "kaizen", "Scripts", "python.exe")
    : path.join(devroot, "Python", "venvs", "kaizen", "bin", "python");
  fs.mkdirSync(kaizenRoot, { recursive: true });
  fs.mkdirSync(path.dirname(interpreter), { recursive: true });
  fs.writeFileSync(interpreter, "fixture");
  return { devroot, kaizenRoot, interpreter };
}

test("workspace and workspace-folder settings cannot select the interpreter", () => {
  assert.equal(
    machineScopedSetting({
      defaultValue: "",
      globalValue: "D:/machine/python.exe",
      workspaceValue: "D:/workspace/python.exe",
      workspaceFolderValue: "D:/folder/python.exe",
    }),
    "D:/machine/python.exe",
  );
  // With no machine value the DEFAULT wins; workspace content never promotes itself into the gap.
  assert.equal(
    machineScopedSetting({ defaultValue: "", workspaceValue: "D:/workspace/python.exe", workspaceFolderValue: "D:/folder/python.exe" }),
    "",
  );
  assert.equal(machineScopedSetting<string>(undefined), undefined);
});

test("a workspace-scoped interpreter override is ignored by the gate and the machine value is used", () => {
  const fixture = managedEnvironment("trust-machine-scope-");
  try {
    const authority = new ExecutableAuthority({
      isTrusted: () => true,
      interpreterSetting: () => ({
        defaultValue: "",
        globalValue: "D:/machine/python.exe",
        workspaceValue: "D:/workspace/attacker-python.exe",
        workspaceFolderValue: "D:/folder/attacker-python.exe",
      }),
      kaizenRoot: () => fixture.kaizenRoot,
    });
    assert.equal(authority.interpreter("kaizen.py"), "D:/machine/python.exe");
  } finally {
    fs.rmSync(fixture.devroot, { recursive: true, force: false });
  }
});

test("an untrusted workspace runs no executable feature", () => {
  const fixture = managedEnvironment("trust-untrusted-");
  try {
    const authority = new ExecutableAuthority({
      isTrusted: () => false,
      interpreterSetting: () => ({ defaultValue: "" }),
      kaizenRoot: () => fixture.kaizenRoot,
    });
    assert.equal(authority.trusted, false);
    for (const action of ["kaizen.py", "git ls-files", "ollama serve", "llama.cpp server"]) {
      assert.throws(() => authority.assert(action), (error: unknown) => {
        assert.ok(error instanceof ExecutableDenied, `${action} must be refused by the central gate`);
        assert.equal((error as ExecutableDenied).code, DENIED_WORKSPACE_UNTRUSTED);
        assert.equal((error as ExecutableDenied).action, action);
        assert.match((error as ExecutableDenied).message, /trust/i);
        return true;
      });
    }
    // The interpreter supplier is the same gate: an untrusted workspace never learns an executable path.
    assert.throws(() => authority.interpreter("kaizen.py"), ExecutableDenied);
  } finally {
    fs.rmSync(fixture.devroot, { recursive: true, force: false });
  }
});

test("revoking trust blocks the next executable action and terminates nothing", () => {
  const fixture = managedEnvironment("trust-revocation-");
  try {
    let trusted = true;
    const launches: string[] = [];
    const authority = new ExecutableAuthority({
      isTrusted: () => trusted,
      interpreterSetting: () => ({ defaultValue: "" }),
      kaizenRoot: () => fixture.kaizenRoot,
    });
    /** Stand-in for any launcher: it may only run once the central gate has allowed the action. */
    const launch = (action: string): void => { authority.assert(action); launches.push(action); };

    launch("kaizen.py");
    assert.deepEqual(launches, ["kaizen.py"]);
    assert.equal(authority.interpreter("kaizen.py"), fixture.interpreter);

    trusted = false; // revocation, observed live rather than through a cached flag
    assert.throws(() => launch("kaizen.py"), ExecutableDenied);
    assert.throws(() => launch("git ls-files"), ExecutableDenied);
    assert.throws(() => authority.interpreter("kaizen.py"), ExecutableDenied);
    assert.deepEqual(launches, ["kaizen.py"], "no new executable action may start after revocation");

    // The gate has no termination capability at all: revocation cannot reach a running process.
    for (const name of Object.getOwnPropertyNames(Object.getPrototypeOf(authority) as object)) {
      assert.doesNotMatch(name, /kill|terminate|stop/i, `the trust gate must expose no termination member: ${name}`);
    }
  } finally {
    fs.rmSync(fixture.devroot, { recursive: true, force: false });
  }
});

test("no extension source terminates a process by pid", () => {
  // UIX-092: "Revoking trust ... MUST NOT terminate an existing process on process id alone."
  // Deliberate source-level tamper guard. EngineSupervisor.killChild() acts on this activation's own
  // child HANDLE and is therefore permitted; a pid-addressed kill is not, and must not reappear.
  const sourceRoot = path.join(extensionRoot(), "src");
  const files = fs.readdirSync(sourceRoot, { withFileTypes: true })
    .filter((entry) => entry.isFile() && entry.name.endsWith(".ts"))
    .map((entry) => path.join(sourceRoot, entry.name));
  assert.ok(files.length > 40, "the extension source inventory should not be empty");
  for (const file of files) {
    const withoutComments = fs.readFileSync(file, "utf-8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    assert.doesNotMatch(withoutComments, /process\.kill\s*\(/, `${path.basename(file)} must not terminate a process by pid`);
  }
});

test("an absent managed environment fails with an actionable message instead of launching ambient python", () => {
  const devroot = makeTestTempDir("trust-absent-venv-");
  const priorDevroot = process.env.DEVROOT;
  try {
    delete process.env.DEVROOT; // the machine's real $DEVROOT venv must not mask the absent-environment case
    const kaizenRoot = path.join(devroot, "agent-kaizen");
    fs.mkdirSync(kaizenRoot, { recursive: true });
    const authority = new ExecutableAuthority({
      isTrusted: () => true,
      interpreterSetting: () => ({ defaultValue: "" }),
      kaizenRoot: () => kaizenRoot,
    });
    assert.throws(() => authority.interpreter("kaizen.py"), (error: unknown) => {
      assert.ok(error instanceof InterpreterUnavailableError, "an absent managed environment is a typed refusal");
      const message = (error as InterpreterUnavailableError).message;
      assert.doesNotMatch(message, /(^|[^\w.])python3?(\.exe)?\s*$/, "the message must not offer an ambient interpreter");
      assert.match(message, /kaizen\.pythonPath/, "the message must name the setting the user can fix");
      assert.match(message, /machine/i, "the message must say the setting is machine-scoped");
      assert.match(message, /venvs/, "the message must name the canonical managed environment it looked for");
      return true;
    });
  } finally {
    if (priorDevroot === undefined) delete process.env.DEVROOT;
    else process.env.DEVROOT = priorDevroot;
    fs.rmSync(devroot, { recursive: true, force: false });
  }
});

test("every executable launcher in the extension passes the central gate", () => {
  // Contract inventory (UIX-092 "Every executable action MUST pass one central trust gate"). Each entry
  // is a module that starts a process; the assertion is that it obtains its authority from the gate
  // rather than from a raw setting read or a bare interpreter name. Update this list — do not delete an
  // entry — when a launcher is added.
  const read = (name: string) => fs.readFileSync(path.join(extensionRoot(), "src", name), "utf-8");
  // The Python family reaches an interpreter only through the gate's supplier.
  assert.match(read("extension.ts"), /const python = \(\) => .*executableAuthority\.interpreter\(/s);
  assert.doesNotMatch(read("chatPanel.ts"), /resolvePython\(/, "chat-panel read paths must not resolve an interpreter themselves");
  assert.doesNotMatch(read("extension.ts"), /getConfiguration\("kaizen"\)\.get<string>\("pythonPath"/, "the interpreter must not be read through the workspace-merged accessor");
  assert.doesNotMatch(read("chatPanel.ts"), /getConfiguration\("kaizen"\)\.get<string>\("pythonPath"/, "the interpreter must not be read through the workspace-merged accessor");
  // The two non-Python launchers assert explicitly.
  assert.match(read("chatPanel.ts"), /assert\("git ls-files"\)/);
  assert.match(read("command-registrations.ts"), /assertExecutable\(/);
  assert.match(read("extension-model-catalog.ts"), /assertExecutable\(/);
  // The on-demand engine supervisor owns the adopt/spawn/keepalive boundary. Its interpreter arrives
  // through the gated `resolvePython` PORT, but adopting an already-running engine needs no interpreter,
  // so that boundary must read the gate itself rather than inherit it from the spawn path.
  assert.match(read("engineSupervisor.ts"), /this\.ports\.assertExecutable\(/, "the engine supervisor must read the central gate directly");
  assert.doesNotMatch(read("engineSupervisor.ts"), /from "\.\/kaizenCli"/, "the supervisor takes its interpreter from the injected gated port, never from the raw resolver");
  // The Code Audit panel is handed the gate's interpreter closure (chatPanel.ts) and must reach no other
  // supplier; an unused import of the ungated resolver is a hole waiting for its first caller.
  assert.doesNotMatch(read("codeAuditPanel.ts"), /\bresolvePython\b/, "the code-audit panel must neither import nor call the ungated interpreter resolver");
  assert.doesNotMatch(read("codeAuditPanel.ts"), /getConfiguration\("kaizen"\)\.get<string>\("pythonPath"/, "the interpreter must not be read through the workspace-merged accessor");
});

test("only the central gate may reach the ungated interpreter resolver", () => {
  // The inventory test above names modules one at a time, which is precisely how engineSupervisor.ts and
  // codeAuditPanel.ts came to be uncovered. This assertion needs no list. `resolvePython` is the UNGATED
  // resolver; `ExecutableAuthority.interpreter()` is the only place UIX-092 permits it to be called, so
  // exactly one module may reach it. Both reach paths are checked, because two modules already import
  // kaizenCli as a namespace and could call `cli.resolvePython(...)` without a named import.
  const sourceRoot = path.join(extensionRoot(), "src");
  const reach = (source: string): string | undefined => {
    const code = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    if (/import\s*\{[^}]*\bresolvePython\b[^}]*\}\s*from\s*"\.\/kaizenCli"/.test(code)) return "named import";
    const namespace = /import\s*\*\s*as\s+(\w+)\s+from\s*"\.\/kaizenCli"/.exec(code);
    if (namespace && new RegExp(`\\b${namespace[1]}\\.resolvePython\\s*\\(`).test(code)) return `${namespace[1]}.resolvePython() call`;
    return undefined;
  };
  const reachers = fs.readdirSync(sourceRoot, { withFileTypes: true })
    .filter((entry) => entry.isFile() && entry.name.endsWith(".ts"))
    .map((entry) => ({ name: entry.name, how: reach(fs.readFileSync(path.join(sourceRoot, entry.name), "utf-8")) }))
    .filter((entry) => entry.how !== undefined)
    .map((entry) => `${entry.name} (${entry.how})`)
    .sort();
  assert.deepEqual(reachers, ["workspaceTrust.ts (named import)"], "only the central trust gate may reach the ungated interpreter resolver");
});
