#!/usr/bin/env node

/** Compile the Claude worker into the inherited run root and test only that compiled output. */
import * as fs from "node:fs";
import * as path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { resolveClaudeWorkerNodeModules } from "./claudeWorkerTestContext.mjs";
import { cleanupTestContext, resolveTestContext, testChildEnvironment } from "./extension/testContext.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, "..");
const WORKER_ROOT = path.join(
  REPO_ROOT,
  "kaizen_components",
  "orchestration",
  "vendor_workers",
  "claude_agent",
);
const context = resolveTestContext(REPO_ROOT);
try {
  const requestedNodeModules = process.env.KAIZEN_CLAUDE_WORKER_NODE_MODULES;
  const nodeModulesRoot = resolveClaudeWorkerNodeModules(
    context,
    requestedNodeModules,
    path.join(WORKER_ROOT, "node_modules"),
  );
  const compiledRoot = requestedNodeModules
    ? path.join(path.dirname(nodeModulesRoot), "kaizen-compiled")
    : path.join(context.root, "claude-worker-compiled");
  /** @type {Record<string, string | undefined>} */
  const env = testChildEnvironment(context);
  env.KAIZEN_CLAUDE_WORKER_COMPILED_ROOT = compiledRoot;
  env.KAIZEN_CLAUDE_WORKER_NODE_MODULES = nodeModulesRoot;
  env.NODE_PATH = [nodeModulesRoot, env.NODE_PATH].filter(Boolean).join(path.delimiter);

  function run(command, args) {
    const result = spawnSync(command, args, { cwd: WORKER_ROOT, env, stdio: "inherit", shell: false });
    if (result.error) throw result.error;
    if (result.status !== 0) {
      throw new Error(`${path.basename(command)} exited with ${result.status ?? result.signal ?? "no status"}`);
    }
  }

  run(process.execPath, ["--test", path.join(REPO_ROOT, "tests", "claude_worker_runner.test.mjs")]);
  const tsc = path.join(nodeModulesRoot, "typescript", "bin", "tsc");
  if (!fs.existsSync(tsc) || !fs.statSync(tsc).isFile()) {
    throw new Error(`locked Claude-worker TypeScript install is missing: ${tsc}`);
  }
  run(process.execPath, [
    tsc,
    "-p",
    path.join(WORKER_ROOT, "tsconfig.json"),
    "--baseUrl",
    nodeModulesRoot,
    "--typeRoots",
    path.join(nodeModulesRoot, "@types"),
    "--outDir",
    compiledRoot,
  ]);
  const compiledWorkflow = path.join(compiledRoot, "workflow.js");
  if (!fs.existsSync(compiledWorkflow) || !fs.statSync(compiledWorkflow).isFile()) {
    throw new Error(`compiled Claude workflow is missing: ${compiledWorkflow}`);
  }
  run(process.execPath, ["--test", path.join(REPO_ROOT, "tests", "claude_relaunch.test.mjs")]);
} finally {
  if (context.outer) cleanupTestContext(context);
}
