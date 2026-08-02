import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { spawnSync } from "node:child_process";
import test, { after } from "node:test";
import { fileURLToPath } from "node:url";

import { resolveClaudeWorkerNodeModules } from "./claudeWorkerTestContext.mjs";
import { cleanupTestContext, resolveTestContext } from "./extension/testContext.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, "..");
const context = resolveTestContext(REPO_ROOT);
const fixture = path.join(context.root, "claude-worker-override-validation");
fs.mkdirSync(fixture, { recursive: false });

after(() => {
  fs.rmSync(fixture, { recursive: true, force: false, maxRetries: 0 });
  if (context.outer) cleanupTestContext(context);
});

test("Claude worker node_modules override accepts one physical run-owned directory", () => {
  const nodeModules = path.join(fixture, "valid", "node_modules");
  fs.mkdirSync(nodeModules, { recursive: true });
  assert.equal(resolveClaudeWorkerNodeModules(context, nodeModules, "unused"), fs.realpathSync(nodeModules));
});

test("Claude worker node_modules override rejects relative, absent, and escaped directories", () => {
  assert.throws(
    () => resolveClaudeWorkerNodeModules(context, "relative/node_modules", "unused"),
    /must be an absolute path/,
  );
  assert.throws(
    () => resolveClaudeWorkerNodeModules(context, path.join(fixture, "absent"), "unused"),
    /is not an existing directory/,
  );
  assert.throws(
    () => resolveClaudeWorkerNodeModules(context, REPO_ROOT, "unused"),
    /must be beneath KAIZEN_TEST_TEMP_ROOT/,
  );
});

test("Claude worker node_modules override rejects a run-owned junction that physically escapes", () => {
  const escaped = path.join(fixture, "escaped_node_modules");
  try {
    fs.symlinkSync(REPO_ROOT, escaped, process.platform === "win32" ? "junction" : "dir");
  } catch (error) {
    if (error && typeof error === "object" && ["EPERM", "EACCES", "ENOTSUP"].includes(error.code)) return;
    throw error;
  }
  assert.throws(
    () => resolveClaudeWorkerNodeModules(context, escaped, "unused"),
    /must be beneath KAIZEN_TEST_TEMP_ROOT/,
  );
});

test("Claude worker default remains the repository locked install without creating it", () => {
  const fallback = path.join(REPO_ROOT, "worker-default-node-modules-does-not-need-to-exist");
  assert.equal(resolveClaudeWorkerNodeModules(context, undefined, fallback), path.resolve(fallback));
  assert.equal(fs.existsSync(fallback), false);
});

test("compiled worker output resolves runtime packages only from the selected install tree", () => {
  const installRoot = path.join(fixture, "runtime-resolution");
  const packageRoot = path.join(installRoot, "node_modules", "@kaizen-test", "runtime-probe");
  const compiledRoot = path.join(installRoot, "kaizen-compiled");
  fs.mkdirSync(packageRoot, { recursive: true });
  fs.mkdirSync(compiledRoot);
  fs.writeFileSync(
    path.join(packageRoot, "package.json"),
    JSON.stringify({ name: "@kaizen-test/runtime-probe", type: "module", exports: "./index.js" }),
    "utf8",
  );
  fs.writeFileSync(path.join(packageRoot, "index.js"), "export const marker = 'selected-tree';\n", "utf8");
  const probe = path.join(compiledRoot, "probe.mjs");
  fs.writeFileSync(
    probe,
    "import { marker } from '@kaizen-test/runtime-probe'; console.log(marker);\n",
    "utf8",
  );
  const result = spawnSync(process.execPath, [probe], {
    cwd: compiledRoot,
    encoding: "utf8",
    env: { ...process.env, NODE_PATH: "" },
    shell: false,
  });
  assert.equal(result.status, 0, result.stderr);
  assert.equal(result.stdout.trim(), "selected-tree");
});
