/** Context-stager tests; run-tests.mjs pins cwd to extension/ so cwd/.. is the repository root. */
import assert from "node:assert/strict";
import { createHash, randomUUID } from "node:crypto";
import * as fs from "node:fs/promises";
import * as path from "node:path";
import { test } from "node:test";

import {
  CONTEXT_ITEM_BYTES,
  CONTEXT_LIMIT_ENVELOPE,
  CONTEXT_REF_LIMIT,
  CONTEXT_TOTAL_BYTES,
  ContextStageError,
  ContextStager,
  resolveContextLimit,
  StagedContext,
  validateContextEnvelope,
} from "../../extension/src/contextStager";
import { SecureArtifactStore } from "../../extension/src/artifactStore";

/** Create an auto-cleaned, UUID-scoped AI/work fixture and return both its repository and scratch roots. */
async function workspace(t: { after(fn: () => Promise<void>): void }): Promise<{ repo: string; root: string }> {
  const configuredRepo = process.env.KAIZEN_REPO_ROOT;
  assert.ok(configuredRepo && path.isAbsolute(configuredRepo), "run through run-tests.mjs so KAIZEN_REPO_ROOT is pinned");
  const repo = path.resolve(configuredRepo);
  const root = path.join(repo, "AI", "work", "tmp", `extension-u3-${randomUUID()}`);
  await fs.mkdir(root, { recursive: true });
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  return { repo, root };
}

test("dirty Unicode selection is staged as exact UTF-8 end-exclusive bytes with opaque hash reference", async (t) => {
  const { repo, root } = await workspace(t);
  const source = path.join(root, "dirty.ts");
  await fs.writeFile(source, "saved text", "utf8");
  const exact = "A\ud83d\ude42e\u0301\r\n\u7d42";
  const digest = createHash("sha256").update(Buffer.from(exact, "utf8")).digest("hex");
  const range = { start: { line: 2, character: 3 }, end: { line: 4, character: 1 } };
  const staged = await new ContextStager(repo).selection("selection-1", source, range, exact);
  assert.equal(staged.ref.kind, "selection");
  if (staged.ref.kind !== "selection") throw new Error("selection expected");
  assert.equal(staged.ref.snapshot_ref, `sha256:${digest}`);
  assert.equal(staged.ref.sha256, digest);
  assert.equal(staged.ref.bytes, Buffer.byteLength(exact, "utf8"));
  assert.equal(staged.ref.encoding, "utf-8");
  assert.equal(staged.ref.id, "selection-1");
  assert.equal(staged.bytes, Buffer.byteLength(exact, "utf8"));
  assert.equal(staged.label, "dirty.ts:3-5");
  assert.deepEqual(staged.ref.range, range);
  // UIX-016: a dirty selection carries a chars/4 estimate over its exact bytes, the realpath, and NO
  // modifiedAt (the staged text is not the file on disk).
  assert.equal(staged.tokensEstimate, Math.ceil(Buffer.byteLength(exact, "utf8") / 4));
  assert.equal(staged.absolutePath, await fs.realpath(source));
  assert.equal(staged.modifiedAt, undefined, "selections have no last-modified instant");
  const cached = path.join(repo, "AI", "work", "orchestration", "ui-cache", "context", "sha256", digest);
  t.after(() => fs.rm(cached, { force: true }));
  const sidecar = `${cached}.meta.json`;
  t.after(() => fs.rm(sidecar, { force: true }));
  assert.deepEqual(await fs.readFile(cached), Buffer.from(exact, "utf8"));
  assert.equal(JSON.parse(await fs.readFile(sidecar, "utf8")).origin, "selection");
});

test("invalid ids, ranges, non-files, and mismatched snapshot digests fail closed", async (t) => {
  const { repo, root } = await workspace(t);
  const source = path.join(root, "source.txt");
  await fs.writeFile(source, "source", "utf8");
  const stager = new ContextStager(repo);
  const validRange = { start: { line: 0, character: 0 }, end: { line: 0, character: 1 } };
  for (const id of ["", "x".repeat(129), "bad\ncontrol"]) {
    await assert.rejects(stager.selection(id, source, validRange, "x"), (error: unknown) =>
      error instanceof ContextStageError && error.code === "DENIED_CONTEXT_ID_INVALID");
  }
  for (const range of [
    { start: { line: -1, character: 0 }, end: { line: 0, character: 0 } },
    { start: { line: 0.5, character: 0 }, end: { line: 1, character: 0 } },
    { start: { line: 2, character: 0 }, end: { line: 1, character: 0 } },
  ]) {
    await assert.rejects(stager.selection("range", source, range, "x"), (error: unknown) =>
      error instanceof ContextStageError && error.code === "DENIED_CONTEXT_RANGE_INVALID");
  }
  await assert.rejects(stager.file("directory", root), (error: unknown) =>
    error instanceof ContextStageError && error.code === "DENIED_CONTEXT_PATH_INVALID");

  const mismatched = new ContextStager(repo) as unknown as { selection: ContextStager["selection"]; store: SecureArtifactStore };
  const originalStore = mismatched.store.store.bind(mismatched.store);
  mismatched.store.store = async (...args) => ({ ...(await originalStore(...args)), sha256: "0".repeat(64) });
  await assert.rejects(mismatched.selection("mismatch", source, validRange, "x"), (error: unknown) =>
    error instanceof ContextStageError && error.code === "DENIED_CONTEXT_SNAPSHOT_INVALID");
});

test("artifact metadata verification compares structured JSON values by value", async (t) => {
  const { repo } = await workspace(t);
  const content = Buffer.from(`structured-metadata-${randomUUID()}`);
  const store = new SecureArtifactStore(repo, "context");
  const metadata = { origin: { kind: "selection", tags: ["dirty", "unicode"] } };
  const staged = await store.store(content, metadata);
  const cache = path.dirname(staged.target);
  t.after(async () => {
    await fs.rm(staged.target, { force: true });
    await fs.rm(path.join(cache, `${staged.sha256}.meta.json`), { force: true });
  });
  await assert.doesNotReject(store.store(content, structuredClone(metadata)));
  const sidecar = JSON.parse(await fs.readFile(path.join(cache, `${staged.sha256}.meta.json`), "utf8"));
  assert.deepEqual(sidecar.origin, metadata.origin);
});

test("a precreated content-addressed symlink or junction is rejected before artifact bytes are read", async (t) => {
  const { repo, root } = await workspace(t);
  const source = path.join(root, "dirty-link.ts");
  await fs.writeFile(source, "saved", "utf8");
  const exact = `redirect-${randomUUID()}`;
  const digest = createHash("sha256").update(Buffer.from(exact, "utf8")).digest("hex");
  const cache = path.join(repo, "AI", "work", "orchestration", "ui-cache", "context", "sha256");
  const target = path.join(cache, digest);
  await fs.mkdir(cache, { recursive: true });
  const outside = path.join(root, "outside-object");
  await fs.writeFile(outside, exact, "utf8");
  let redirectedSentinel = outside;
  t.after(() => fs.unlink(target).catch(() => undefined));
  try {
    await fs.symlink(outside, target, "file");
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "EPERM") throw error;
    const outsideDirectory = path.join(root, "outside-directory");
    await fs.mkdir(outsideDirectory);
    redirectedSentinel = path.join(outsideDirectory, "sentinel");
    await fs.writeFile(redirectedSentinel, exact, "utf8");
    await fs.symlink(outsideDirectory, target, "junction");
  }

  await assert.rejects(
    new ContextStager(repo).selection(
      "selection-link",
      source,
      { start: { line: 0, character: 0 }, end: { line: 0, character: exact.length } },
      exact,
    ),
    (error: unknown) => error instanceof ContextStageError && error.code === "DENIED_CONTEXT_REPARSE_ESCAPE",
  );
  assert.equal(await fs.readFile(redirectedSentinel, "utf8"), exact, "the redirected object remains unread/untouched by materialization");
});

test("file references have the exact daemon shape and reject outside/cache/reparse escapes", async (t) => {
  const { repo, root } = await workspace(t);
  const source = path.join(root, "small.txt");
  await fs.writeFile(source, "small", "utf8");
  const stager = new ContextStager(repo);
  const staged = await stager.file("file-1", source);
  assert.deepEqual(staged.ref, {
    id: "file-1",
    kind: "file",
    source_path: path.relative(repo, source).replace(/\\/g, "/"),
  });
  // UIX-016: the daemon wire ref stays UNCHANGED; the staging metadata rides only the host-side view.
  assert.equal(staged.tokensEstimate, Math.ceil(5 / 4), "chars/4 token estimate over the file bytes");
  assert.equal(staged.absolutePath, await fs.realpath(source), "absolute realpath for the hover tooltip");
  const stat = await fs.stat(source);
  assert.equal(staged.modifiedAt, stat.mtimeMs, "file mtime in epoch ms for the hover tooltip");
  await assert.rejects(stager.file("outside", path.resolve(repo, "..")), (error: unknown) =>
    error instanceof ContextStageError && error.code === "DENIED_CONTEXT_PATH_INVALID");

  const cacheSource = path.join(repo, "AI", "work", "orchestration", "ui-cache", "context", "forbidden.txt");
  t.after(() => fs.rm(cacheSource, { force: true }));
  await fs.mkdir(path.dirname(cacheSource), { recursive: true });
  await fs.writeFile(cacheSource, "no", "utf8");
  await assert.rejects(stager.file("cache", cacheSource), (error: unknown) =>
    error instanceof ContextStageError && error.code === "DENIED_CONTEXT_PATH_INVALID");

  const junction = path.join(root, "escape-junction");
  try {
    await fs.symlink(path.resolve(repo, ".."), junction, "junction");
    await assert.rejects(stager.file("reparse", junction), (error: unknown) =>
      error instanceof ContextStageError && error.code === "DENIED_CONTEXT_REPARSE_ESCAPE");
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "EPERM") throw error;
  }
});

test("an explicitly selected external UTF-8 file imports from any absolute path as a new workspace copy", async (t) => {
  const { root } = await workspace(t);
  const activeWorkspace = path.join(root, "active-workspace");
  const externalDirectory = path.join(root, "arbitrary-external-location");
  await fs.mkdir(activeWorkspace);
  await fs.mkdir(externalDirectory);
  const source = path.join(externalDirectory, "notes.md");
  const content = "external governed context\n";
  await fs.writeFile(source, content, "utf8");
  const sourceTime = new Date("2026-07-23T18:30:40.000Z");
  await fs.utimes(source, sourceTime, sourceTime);
  const occupied = path.join(activeWorkspace, "notes.md");
  await fs.writeFile(occupied, "existing workspace file", "utf8");

  const stager = new ContextStager(activeWorkspace);
  assert.equal(stager.isWorkspacePath(source), false, "a sibling path is external to the active workspace");
  assert.equal(stager.isWorkspacePath(occupied), true, "an active-workspace path stages directly");
  const destination = await stager.suggestImportDestination(source);
  assert.equal(path.basename(destination), "notes-imported.md", "the suggested copy never collides with a workspace file");

  const staged = await stager.importFile("external-1", source, destination);
  const sourceReal = await fs.realpath(source);
  const destinationReal = await fs.realpath(destination);
  assert.deepEqual(staged.ref, { id: "external-1", kind: "file", source_path: "notes-imported.md" });
  assert.equal(staged.label, "notes-imported.md");
  assert.equal(staged.absolutePath, destinationReal, "the daemon-facing file is the workspace copy");
  assert.equal(staged.importedFrom, sourceReal, "the external origin remains local tooltip provenance");
  assert.equal(staged.bytes, Buffer.byteLength(content));
  assert.equal(staged.tokensEstimate, Math.ceil(Buffer.byteLength(content) / 4));
  assert.equal(staged.modifiedAt, (await fs.stat(source)).mtimeMs, "the copy preserves the selected source mtime");
  assert.equal(await fs.readFile(destination, "utf8"), content);
  assert.doesNotMatch(JSON.stringify(staged.ref), new RegExp(sourceReal.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")),
    "the external absolute path never enters the daemon reference");
});

test("external import rejects overwrite, outside destinations, non-files, oversize bytes, and invalid UTF-8", async (t) => {
  const { root } = await workspace(t);
  const activeWorkspace = path.join(root, "active-workspace");
  const externalDirectory = path.join(root, "external-sources");
  await fs.mkdir(activeWorkspace);
  await fs.mkdir(externalDirectory);
  const source = path.join(externalDirectory, "source.txt");
  await fs.writeFile(source, "safe", "utf8");
  const stager = new ContextStager(activeWorkspace);

  const existing = path.join(activeWorkspace, "existing.txt");
  await fs.writeFile(existing, "keep", "utf8");
  await assert.rejects(stager.importFile("existing", source, existing), (error: unknown) =>
    error instanceof ContextStageError && error.code === "DENIED_CONTEXT_IMPORT_EXISTS");
  assert.equal(await fs.readFile(existing, "utf8"), "keep", "an existing workspace file is never overwritten");

  const outsideDestination = path.join(root, "outside-copy.txt");
  await assert.rejects(stager.importFile("outside", source, outsideDestination), (error: unknown) =>
    error instanceof ContextStageError && error.code === "DENIED_CONTEXT_IMPORT_DESTINATION");
  await assert.rejects(fs.access(outsideDestination), "an outside destination is never created");

  await assert.rejects(stager.importFile("directory", externalDirectory, path.join(activeWorkspace, "directory.txt")),
    (error: unknown) => error instanceof ContextStageError && error.code === "DENIED_CONTEXT_IMPORT_SOURCE");
  await assert.rejects(stager.importFile("relative", "relative.txt", path.join(activeWorkspace, "relative.txt")),
    (error: unknown) => error instanceof ContextStageError && error.code === "DENIED_CONTEXT_IMPORT_SOURCE");

  const oversized = path.join(externalDirectory, "oversized.txt");
  await fs.writeFile(oversized, Buffer.alloc(CONTEXT_ITEM_BYTES + 1, 65));
  await assert.rejects(stager.importFile("oversized", oversized, path.join(activeWorkspace, "oversized.txt")),
    (error: unknown) => error instanceof ContextStageError && error.code === "DENIED_CONTEXT_TOO_LARGE");

  const invalidUtf8 = path.join(externalDirectory, "invalid.txt");
  const invalidDestination = path.join(activeWorkspace, "invalid.txt");
  await fs.writeFile(invalidUtf8, Buffer.from([0xc3, 0x28]));
  await assert.rejects(stager.importFile("invalid", invalidUtf8, invalidDestination),
    (error: unknown) => error instanceof ContextStageError && error.code === "DENIED_CONTEXT_IMPORT_ENCODING");
  await assert.rejects(fs.access(invalidDestination), "invalid text is rejected before a workspace copy is created");
});

test("UIX-020: resolveContextLimit walks all six key shapes most-specific-first, clamps, and falls back to the envelope", () => {
  const service = "claude";
  const model = "sonnet";
  const profileId = "p1";
  const target = { service, model, profileId };

  // Absent config => the built-in governed context envelope, scope "built-in".
  const fallback = resolveContextLimit(undefined, target);
  assert.deepEqual(fallback, { maxFiles: CONTEXT_REF_LIMIT, maxTotalBytes: CONTEXT_TOTAL_BYTES, scope: "built-in" });
  assert.deepEqual(resolveContextLimit({}, target), { ...CONTEXT_LIMIT_ENVELOPE, scope: "built-in" });

  // Precedence: each more specific key wins over the less specific ones, and the winning key is the scope.
  const config = {
    "default": { maxFiles: 1, maxTotalBytes: 1024 },
    "claude": { maxFiles: 2, maxTotalBytes: 2048 },
    "claude/sonnet": { maxFiles: 3, maxTotalBytes: 3072 },
    "profile:p1": { maxFiles: 4, maxTotalBytes: 4096 },
    "profile:p1/claude": { maxFiles: 5, maxTotalBytes: 5120 },
    "profile:p1/claude/sonnet": { maxFiles: 6, maxTotalBytes: 6144 },
  };
  assert.deepEqual(resolveContextLimit(config, target), { maxFiles: 6, maxTotalBytes: 6144, scope: "profile:p1/claude/sonnet" });
  // Drop the most specific key: the next-most-specific profile/service key wins.
  const { ["profile:p1/claude/sonnet"]: _psm, ...withoutPsm } = config;
  assert.deepEqual(resolveContextLimit(withoutPsm, target), { maxFiles: 5, maxTotalBytes: 5120, scope: "profile:p1/claude" });
  // Only a profile key => it wins over service/model/default.
  assert.deepEqual(resolveContextLimit({ "profile:p1": { maxFiles: 4, maxTotalBytes: 4096 }, "claude/sonnet": { maxFiles: 3, maxTotalBytes: 3072 } }, target),
    { maxFiles: 4, maxTotalBytes: 4096, scope: "profile:p1" });
  // service/model beats bare service beats default.
  assert.deepEqual(resolveContextLimit({ "default": { maxFiles: 1, maxTotalBytes: 1024 }, "claude": { maxFiles: 2, maxTotalBytes: 2048 }, "claude/sonnet": { maxFiles: 3, maxTotalBytes: 3072 } }, target),
    { maxFiles: 3, maxTotalBytes: 3072, scope: "claude/sonnet" });

  // Missing profile identity skips every profile key; a service/model key still applies.
  assert.deepEqual(resolveContextLimit(config, { service, model }), { maxFiles: 3, maxTotalBytes: 3072, scope: "claude/sonnet" });
  // Missing model skips service/model but a bare service key applies.
  assert.deepEqual(resolveContextLimit({ "claude": { maxFiles: 2, maxTotalBytes: 2048 }, "claude/sonnet": { maxFiles: 3, maxTotalBytes: 3072 } }, { service }),
    { maxFiles: 2, maxTotalBytes: 2048, scope: "claude" });

  // Per-field resolution: a specific key that sets only one field inherits the other from a less specific key.
  assert.deepEqual(resolveContextLimit({ "default": { maxFiles: 1, maxTotalBytes: 4096 }, "claude": { maxFiles: 2 } }, target),
    { maxFiles: 2, maxTotalBytes: 4096, scope: "claude" }, "maxTotalBytes falls back to default while maxFiles resolves at the service key");

  // Clamp: a user value ABOVE the envelope is capped down to governance (a setting can only tighten).
  assert.deepEqual(resolveContextLimit({ "claude": { maxFiles: 999, maxTotalBytes: CONTEXT_TOTAL_BYTES * 8 } }, target),
    { maxFiles: CONTEXT_REF_LIMIT, maxTotalBytes: CONTEXT_TOTAL_BYTES, scope: "claude" }, "values above the envelope clamp to the ceiling");
  // Below-floor and malformed values are ignored (not clamped up) => the envelope stands.
  assert.deepEqual(resolveContextLimit({ "claude": { maxFiles: 0, maxTotalBytes: -5 } as unknown as { maxFiles: number; maxTotalBytes: number } }, target),
    { ...CONTEXT_LIMIT_ENVELOPE, scope: "built-in" }, "below-floor values are ignored, leaving the envelope");
});

test("host envelope validation enforces 8 refs, 256 KiB each, and 1 MiB total", () => {
  const item = (index: number, bytes: number): StagedContext => ({
    ref: { id: `file-${index}`, kind: "file", source_path: `file-${index}.txt` },
    label: `file-${index}.txt`,
    bytes,
    tokensEstimate: Math.ceil(bytes / 4),
    absolutePath: `/abs/file-${index}.txt`,
  });
  assert.doesNotThrow(() => validateContextEnvelope(Array.from({ length: 4 }, (_, index) => item(index, CONTEXT_ITEM_BYTES))));
  assert.doesNotThrow(() => validateContextEnvelope(Array.from({ length: 8 }, (_, index) => item(index, CONTEXT_ITEM_BYTES / 2))));
  assert.throws(() => validateContextEnvelope(Array.from({ length: 5 }, (_, index) => item(index, CONTEXT_ITEM_BYTES))),
    (error: unknown) => error instanceof ContextStageError && error.code === "DENIED_CONTEXT_TOTAL_TOO_LARGE");
  assert.throws(() => validateContextEnvelope([item(0, CONTEXT_ITEM_BYTES + 1)]),
    (error: unknown) => error instanceof ContextStageError && error.code === "DENIED_CONTEXT_TOO_LARGE");
  assert.throws(() => validateContextEnvelope(Array.from({ length: 9 }, (_, index) => item(index, 1))),
    (error: unknown) => error instanceof ContextStageError && error.code === "DENIED_CONTEXT_COUNT");
});
