#!/usr/bin/env node

/** Compile and run every extension test beneath one inherited deterministic run root. */
import * as fs from "node:fs";
import * as path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import pythonSelection from "./pythonSelection.cjs";
import { cleanupTestContext, resolveTestContext, testChildEnvironment } from "./testContext.mjs";

const { sharedPython } = pythonSelection;
const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, "..", "..");
const EXTENSION_ROOT = path.join(REPO_ROOT, "extension");
const TEST_ROOT = path.join(REPO_ROOT, "tests", "extension");

for (const required of [path.join(REPO_ROOT, "kaizen.py"), EXTENSION_ROOT, TEST_ROOT, path.join(REPO_ROOT, "AI", "work")]) {
  if (!fs.existsSync(required)) throw new Error(`extension test repository sentinel is missing: ${required}`);
}

function run(command, args, env) {
  const result = spawnSync(command, args, { cwd: EXTENSION_ROOT, env, stdio: "inherit", shell: false });
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(`${path.basename(command)} exited with ${result.status ?? result.signal ?? "no status"}`);
  }
}

function discoverTestSources(root) {
  const pending = [root];
  const found = [];
  while (pending.length) {
    const directory = pending.pop();
    for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
      const candidate = path.join(directory, entry.name);
      if (entry.isDirectory()) pending.push(candidate);
      else if (entry.isFile() && entry.name.endsWith(".test.ts")) found.push(candidate);
    }
  }
  return found.sort((left, right) => left.localeCompare(right, "en"));
}

function resolveNodeModulesRoot(context, candidate) {
  if (!candidate) return path.join(EXTENSION_ROOT, "node_modules");
  if (!path.isAbsolute(candidate)) {
    throw new Error("KAIZEN_EXTENSION_NODE_MODULES must be an absolute path");
  }
  const resolved = path.resolve(candidate);
  if (!fs.existsSync(resolved) || !fs.statSync(resolved).isDirectory()) {
    throw new Error(`KAIZEN_EXTENSION_NODE_MODULES is not an existing directory: ${resolved}`);
  }
  const physical = fs.realpathSync(resolved);
  const relative = path.relative(fs.realpathSync(context.root), physical);
  if (relative === "" || relative === ".." || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative)) {
    throw new Error("KAIZEN_EXTENSION_NODE_MODULES must be beneath KAIZEN_TEST_TEMP_ROOT");
  }
  return physical;
}

const context = resolveTestContext(REPO_ROOT);
try {
  const compiledRoot = path.join(context.root, "compiled");
  const extensionBuildRoot = path.join(context.root, "extension-build");
  const env = testChildEnvironment(context);
  const nodeModulesRoot = resolveNodeModulesRoot(context, process.env.KAIZEN_EXTENSION_NODE_MODULES);
  env.KAIZEN_EXTENSION_ROOT = EXTENSION_ROOT;
  env.KAIZEN_EXTENSION_COMPILED_ROOT = extensionBuildRoot;
  env.KAIZEN_EXTENSION_NODE_MODULES = nodeModulesRoot;
  env.NODE_PATH = [nodeModulesRoot, env.NODE_PATH].filter(Boolean).join(path.delimiter);
  env.PYTHONPATH = [REPO_ROOT, env.PYTHONPATH].filter(Boolean).join(path.delimiter);
  const sourceTests = discoverTestSources(TEST_ROOT);
  if (sourceTests.length === 0) throw new Error(`no extension tests were discovered beneath ${TEST_ROOT}`);
  const tsc = path.join(nodeModulesRoot, "typescript", "bin", "tsc");
  if (!fs.existsSync(tsc)) throw new Error(`TypeScript compiler is missing: ${tsc}`);
  const isolatedResolution = [
    "--baseUrl",
    nodeModulesRoot,
    "--typeRoots",
    path.join(nodeModulesRoot, "@types"),
  ];
  run(process.execPath, [
    tsc,
    "-p",
    path.join(EXTENSION_ROOT, "tsconfig.json"),
    ...isolatedResolution,
    "--outDir",
    path.join(extensionBuildRoot, "out"),
  ], env);
  run(process.execPath, [
    tsc,
    "-p",
    path.join(EXTENSION_ROOT, "src", "webview"),
    ...isolatedResolution,
    "--outDir",
    path.join(extensionBuildRoot, "out", "webview"),
  ], env);
  run(process.execPath, [
    tsc,
    "-p",
    path.join(TEST_ROOT, "tsconfig.json"),
    ...isolatedResolution,
    "--outDir",
    compiledRoot,
  ], env);
  const compiledTests = sourceTests.map((source) => {
    const relative = path.relative(REPO_ROOT, source).replace(/\.ts$/, ".js");
    return path.join(compiledRoot, relative);
  });
  for (const compiledTest of compiledTests) {
    if (!fs.existsSync(compiledTest)) throw new Error(`compiled extension test is missing: ${compiledTest}`);
  }
  run(process.execPath, ["--test", ...compiledTests], env);
  run(sharedPython({ repoRoot: REPO_ROOT, env }), [
    "-B", "-m", "unittest", "discover", "-s", TEST_ROOT, "-p", "test_build_vsix.py",
  ], env);
} finally {
  if (context.outer) cleanupTestContext(context);
}
