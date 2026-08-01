/** Host-only governed-context validation and content-addressed dirty-selection staging. */

import { createHash } from "node:crypto";
import * as fs from "node:fs/promises";
import * as path from "node:path";
import { TextDecoder } from "node:util";

import type { ContextRange, ContextRef } from "./sessionClient";
import { ArtifactStoreError, SecureArtifactStore } from "./artifactStore";

export const CONTEXT_REF_LIMIT = 8;
export const CONTEXT_ITEM_BYTES = 256 * 1024;
export const CONTEXT_TOTAL_BYTES = 1024 * 1024;
const CONTEXT_ITEM_KIB = CONTEXT_ITEM_BYTES / 1024;

/** UIX-020: the daemon-enforced governance envelope; a user setting can only ever tighten it. */
export interface ContextLimit {
  maxFiles: number;
  maxTotalBytes: number;
}

/** UIX-020: the user's kaizen.contextLimits map — keys are "default", "<service>", "<service>/<model>",
 * "profile:<id>", "profile:<id>/<service>", "profile:<id>/<service>/<model>"; each value may set either field. */
export type ContextLimitsConfig = Record<string, Partial<ContextLimit>>;

/** The active service/model/profile the effective limit is resolved against; absent parts skip their keys. */
export interface ContextLimitTarget {
  service?: string;
  model?: string;
  profileId?: string;
}

/** The effective limit plus the most-specific configured key that contributed it ("built-in" if none did). */
export interface ResolvedContextLimit extends ContextLimit {
  scope: string;
}

/** The daemon-enforced envelope: the hard ceiling every resolved limit is clamped to (governance, ARC). */
export const CONTEXT_LIMIT_ENVELOPE: ContextLimit = { maxFiles: CONTEXT_REF_LIMIT, maxTotalBytes: CONTEXT_TOTAL_BYTES };

/** Return true only for a finite integer >= 1 (the schema floor); anything else is ignored, not clamped up. */
function usableLimit(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 1;
}

/**
 * UIX-020: resolve the effective {maxFiles, maxTotalBytes} for the active service/model/profile, most
 * specific first (profile/service/model > profile/service > profile > service/model > service > default),
 * then clamp to the daemon-enforced envelope — a user setting can only tighten, never loosen. Each field
 * resolves independently from the most specific key that sets it; the scope is the most specific key that
 * contributed any value, or "built-in" when the config is silent. Missing target parts skip their keys.
 */
export function resolveContextLimit(config: ContextLimitsConfig | undefined, target: ContextLimitTarget): ResolvedContextLimit {
  const { service, model, profileId } = target;
  // Most-specific-first precedence; absent target parts drop out so their keys are never consulted.
  const keys = [
    profileId && service && model ? `profile:${profileId}/${service}/${model}` : undefined,
    profileId && service ? `profile:${profileId}/${service}` : undefined,
    profileId ? `profile:${profileId}` : undefined,
    service && model ? `${service}/${model}` : undefined,
    service ? service : undefined,
    "default",
  ].filter((key): key is string => key !== undefined);
  const resolved: ContextLimit = { ...CONTEXT_LIMIT_ENVELOPE };
  let scopeIndex = keys.length; // sentinel: no configured key contributed anything => "built-in"
  for (const field of ["maxFiles", "maxTotalBytes"] as const) {
    for (let index = 0; index < keys.length; index += 1) {
      const candidate = config?.[keys[index]]?.[field];
      if (usableLimit(candidate)) {
        // Clamp on read: the envelope is the ceiling, so a looser user value is capped to governance.
        resolved[field] = Math.min(candidate, CONTEXT_LIMIT_ENVELOPE[field]);
        // Scope reports the single most specific key that contributed ANY field (keys are specific-first).
        if (index < scopeIndex) scopeIndex = index;
        break;
      }
    }
  }
  return { ...resolved, scope: scopeIndex < keys.length ? keys[scopeIndex] : "built-in" };
}

export interface StagedContext {
  ref: ContextRef;
  label: string;
  bytes: number;
  /** UIX-016: chars/4 token estimate over the exact staged bytes; the host reads the file anyway. */
  tokensEstimate: number;
  /** UIX-016: the absolute host path, surfaced only on hover (never sent to the daemon). */
  absolutePath: string;
  /** UIX-012/016: explicitly selected external origin for an imported copy; host/webview only. */
  importedFrom?: string;
  /** UIX-016: file mtime in epoch ms for the hover tooltip; absent for selections (dirty text). */
  modifiedAt?: number;
}

/** Validates governed workspace context and stages content-addressed selections. */
export class ContextStager {
  private readonly store: SecureArtifactStore;

  constructor(private readonly workspaceRoot: string) {
    this.store = new SecureArtifactStore(workspaceRoot, "context");
  }

  /** Return whether an absolute picker path is lexically inside this active workspace. */
  isWorkspacePath(candidate: string): boolean {
    return path.isAbsolute(candidate) && isContained(path.resolve(this.workspaceRoot), path.resolve(candidate));
  }

  /** Suggest a new root-level workspace filename without reserving or overwriting it. */
  async suggestImportDestination(sourcePath: string): Promise<string> {
    const parsed = path.parse(path.basename(sourcePath));
    for (let index = 0; index < 1000; index += 1) {
      const suffix = index === 0 ? "" : index === 1 ? "-imported" : `-imported-${index}`;
      const candidate = path.join(this.workspaceRoot, `${parsed.name}${suffix}${parsed.ext}`);
      try {
        await fs.lstat(candidate);
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code === "ENOENT") return candidate;
        throw new ContextStageError("DENIED_CONTEXT_IMPORT_DESTINATION", "The workspace import destination is unavailable");
      }
    }
    throw new ContextStageError("DENIED_CONTEXT_IMPORT_DESTINATION", "Choose a different workspace import filename");
  }

  /**
   * Import one explicitly selected external plain UTF-8 file into a new workspace destination, then stage
   * that copy through the unchanged workspace-file reference contract. Existing workspace files are never
   * overwritten, and the external absolute path remains host/webview-only tooltip provenance.
   */
  async importFile(id: string, sourcePath: string, destinationPath: string): Promise<StagedContext> {
    const source = await this.readExternalFile(sourcePath);
    const destination = await this.safeImportDestination(destinationPath);
    let created = false;
    try {
      const handle = await fs.open(destination, "wx");
      created = true;
      try {
        await handle.writeFile(source.content);
        await handle.sync();
      } finally {
        await handle.close();
      }
      await fs.utimes(destination, source.accessedAt, source.modifiedAt);
      const staged = await this.file(id, destination);
      return { ...staged, importedFrom: source.realPath, modifiedAt: source.modifiedAt.getTime() };
    } catch (error) {
      if (created) {
        try {
          await fs.unlink(destination);
        } catch {
          throw new ContextStageError(
            "DENIED_CONTEXT_IMPORT_CLEANUP",
            "The failed context import left a partial workspace copy that must be removed manually",
          );
        }
      }
      if (error instanceof ContextStageError) throw error;
      if ((error as NodeJS.ErrnoException).code === "EEXIST") {
        throw new ContextStageError(
          "DENIED_CONTEXT_IMPORT_EXISTS",
          "Choose a new workspace filename; context import never overwrites an existing file",
        );
      }
      throw new ContextStageError("DENIED_CONTEXT_IMPORT_DESTINATION", "The workspace import copy could not be created");
    }
  }

  /** Validate a workspace file reference; the ref carries the path only — the daemon reads the bytes at turn time and content-addresses them into AI/work/orchestration/ui-cache (audited 2026-07-22). */
  async file(id: string, absolutePath: string): Promise<StagedContext> {
    const source = await this.safeSource(absolutePath);
    const stat = await fs.stat(source.realPath);
    if (!stat.isFile()) throw new ContextStageError("DENIED_CONTEXT_PATH_INVALID", "Context source must be a file");
    this.assertSize(stat.size);
    return {
      ref: { id: validId(id), kind: "file", source_path: source.relativePath },
      label: path.basename(source.relativePath),
      bytes: stat.size,
      // UIX-016 staging metadata: a chars/4 token estimate for the model-cap notice, the realpath for the
      // hover tooltip, and the file's last-modified instant. None of this rides the wire to the daemon.
      tokensEstimate: Math.ceil(stat.size / 4),
      absolutePath: source.realPath,
      modifiedAt: stat.mtimeMs,
    };
  }

  /** Stage exact selection text and return an end-exclusive content-addressed reference. */
  async selection(
    id: string,
    absolutePath: string,
    range: ContextRange,
    exactText: string,
  ): Promise<StagedContext> {
    const source = await this.safeSource(absolutePath);
    assertRange(range);
    const bytes = Buffer.from(exactText, "utf8");
    this.assertSize(bytes.length);
    const digest = createHash("sha256").update(bytes).digest("hex");
    let staged: Awaited<ReturnType<SecureArtifactStore["store"]>>;
    try {
      staged = await this.store.store(bytes, { origin: "selection" });
    } catch (error) {
      if (error instanceof ArtifactStoreError) {
        const pathFailure = error.code === "DENIED_ARTIFACT_PATH";
        throw new ContextStageError(
          pathFailure ? "DENIED_CONTEXT_REPARSE_ESCAPE" : "DENIED_CONTEXT_SNAPSHOT_INVALID",
          pathFailure ? "Context snapshot cache contains a reparse or non-file target" : "Context snapshot could not be staged safely",
        );
      }
      throw error;
    }
    if (staged.sha256 !== digest) throw new ContextStageError("DENIED_CONTEXT_SNAPSHOT_INVALID", "Selection snapshot hash mismatch");
    return {
      ref: {
        id: validId(id),
        kind: "selection",
        source_path: source.relativePath,
        range: structuredClone(range),
        snapshot_ref: `sha256:${digest}`,
        sha256: digest,
        bytes: bytes.length,
        encoding: "utf-8",
      },
      label: `${path.basename(source.relativePath)}:${range.start.line + 1}-${range.end.line + 1}`,
      bytes: bytes.length,
      // UIX-016: chars/4 over the exact selection bytes; no modifiedAt (a dirty selection is not a file).
      tokensEstimate: Math.ceil(bytes.length / 4),
      absolutePath: source.realPath,
    };
  }

  /** Read one stable explicitly selected external plain UTF-8 file without following a reparse redirect. */
  private async readExternalFile(candidate: string): Promise<{
    content: Buffer;
    realPath: string;
    accessedAt: Date;
    modifiedAt: Date;
  }> {
    if (!path.isAbsolute(candidate)) {
      throw new ContextStageError("DENIED_CONTEXT_IMPORT_SOURCE", "Selected context path must be absolute");
    }
    const target = path.resolve(candidate);
    let initial: Awaited<ReturnType<typeof fs.lstat>>;
    let realPath: string;
    try {
      initial = await fs.lstat(target);
      if (initial.isSymbolicLink() || !initial.isFile()) {
        throw new ContextStageError("DENIED_CONTEXT_IMPORT_SOURCE", "Selected context source is not a plain file");
      }
      realPath = await fs.realpath(target);
      if (!samePath(realPath, target)) {
        throw new ContextStageError("DENIED_CONTEXT_IMPORT_SOURCE", "Selected context source is a reparse redirect");
      }
    } catch (error) {
      if (error instanceof ContextStageError) throw error;
      throw new ContextStageError("DENIED_CONTEXT_IMPORT_SOURCE", "Selected context source is unavailable");
    }
    this.assertSize(initial.size);
    let handle: Awaited<ReturnType<typeof fs.open>>;
    try {
      handle = await fs.open(target, "r");
    } catch {
      throw new ContextStageError("DENIED_CONTEXT_IMPORT_SOURCE", "Selected context source became unavailable");
    }
    try {
      const [opened, current, currentReal] = await Promise.all([handle.stat(), fs.lstat(target), fs.realpath(target)]);
      if (current.isSymbolicLink() || !current.isFile() || !samePath(currentReal, target) ||
          opened.dev !== initial.dev || opened.ino !== initial.ino || opened.dev !== current.dev || opened.ino !== current.ino ||
          opened.size !== initial.size || current.size !== initial.size ||
          opened.mtimeMs !== initial.mtimeMs || current.mtimeMs !== initial.mtimeMs) {
        throw new ContextStageError("DENIED_CONTEXT_IMPORT_SOURCE", "Selected context source changed during verification");
      }
      const content = await handle.readFile();
      const [after, afterPath, afterReal] = await Promise.all([handle.stat(), fs.lstat(target), fs.realpath(target)]);
      if (afterPath.isSymbolicLink() || !afterPath.isFile() || !samePath(afterReal, target) ||
          after.dev !== opened.dev || after.ino !== opened.ino || after.dev !== afterPath.dev || after.ino !== afterPath.ino ||
          after.size !== opened.size || afterPath.size !== opened.size || content.length !== after.size ||
          after.mtimeMs !== opened.mtimeMs || afterPath.mtimeMs !== opened.mtimeMs) {
        throw new ContextStageError("DENIED_CONTEXT_IMPORT_SOURCE", "Selected context source changed during read");
      }
      try {
        new TextDecoder("utf-8", { fatal: true }).decode(content);
      } catch {
        throw new ContextStageError(
          "DENIED_CONTEXT_IMPORT_ENCODING",
          "Governed file context must be UTF-8 text; use image attachment for supported images",
        );
      }
      return {
        content,
        realPath,
        accessedAt: new Date(initial.atimeMs),
        modifiedAt: new Date(initial.mtimeMs),
      };
    } catch (error) {
      if (error instanceof ContextStageError) throw error;
      throw new ContextStageError("DENIED_CONTEXT_IMPORT_SOURCE", "Selected context source changed or became unavailable");
    } finally {
      await handle.close();
    }
  }

  /** Resolve a new non-reparse destination strictly inside the active workspace. */
  private async safeImportDestination(candidate: string): Promise<string> {
    if (!path.isAbsolute(candidate)) {
      throw new ContextStageError("DENIED_CONTEXT_IMPORT_DESTINATION", "The import copy must use an absolute workspace path");
    }
    const root = path.resolve(this.workspaceRoot);
    const target = path.resolve(candidate);
    if (!isContained(root, target)) {
      throw new ContextStageError("DENIED_CONTEXT_IMPORT_DESTINATION", "The import copy must be saved inside the active workspace");
    }
    const relativePath = path.relative(root, target).replace(/\\/g, "/");
    if (relativePath.toLocaleLowerCase().startsWith("ai/work/orchestration/ui-cache/")) {
      throw new ContextStageError("DENIED_CONTEXT_IMPORT_DESTINATION", "Context imports cannot be saved inside the UI cache");
    }
    const parent = path.dirname(target);
    try {
      const [realRoot, parentStat, realParent] = await Promise.all([
        fs.realpath(root),
        fs.lstat(parent),
        fs.realpath(parent),
      ]);
      if (parentStat.isSymbolicLink() || !parentStat.isDirectory() ||
          !isContainedOrSame(realRoot, realParent) || !samePath(parent, realParent)) {
        throw new ContextStageError(
          "DENIED_CONTEXT_REPARSE_ESCAPE",
          "The workspace import destination contains a reparse redirect",
        );
      }
    } catch (error) {
      if (error instanceof ContextStageError) throw error;
      throw new ContextStageError("DENIED_CONTEXT_IMPORT_DESTINATION", "The workspace import destination is unavailable");
    }
    try {
      await fs.lstat(target);
      throw new ContextStageError(
        "DENIED_CONTEXT_IMPORT_EXISTS",
        "Choose a new workspace filename; context import never overwrites an existing file",
      );
    } catch (error) {
      if (error instanceof ContextStageError) throw error;
      if ((error as NodeJS.ErrnoException).code !== "ENOENT") {
        throw new ContextStageError("DENIED_CONTEXT_IMPORT_DESTINATION", "The workspace import destination is unavailable");
      }
    }
    return target;
  }

  /** Enforce lexical and realpath containment and return a POSIX workspace path. */
  private async safeSource(candidate: string): Promise<{ realPath: string; relativePath: string }> {
    const root = path.resolve(this.workspaceRoot);
    const lexical = path.resolve(candidate);
    if (!isContained(root, lexical)) {
      throw new ContextStageError("DENIED_CONTEXT_PATH_INVALID", "Context source is outside the workspace");
    }
    let realRoot: string;
    let realSource: string;
    try {
      [realRoot, realSource] = await Promise.all([fs.realpath(root), fs.realpath(lexical)]);
    } catch {
      throw new ContextStageError("DENIED_CONTEXT_PATH_INVALID", "Context source is unavailable");
    }
    if (!isContained(realRoot, realSource)) {
      throw new ContextStageError("DENIED_CONTEXT_REPARSE_ESCAPE", "Context source escapes the workspace through a reparse point");
    }
    const relativePath = path.relative(root, lexical).replace(/\\/g, "/");
    if (!relativePath || relativePath.split("/").some((part) => !part || part === "..")) {
      throw new ContextStageError("DENIED_CONTEXT_PATH_INVALID", "Context source path is invalid");
    }
    if (relativePath.toLocaleLowerCase().startsWith("ai/work/orchestration/ui-cache/")) {
      throw new ContextStageError("DENIED_CONTEXT_PATH_INVALID", "Context sources cannot point into the UI cache");
    }
    return { realPath: realSource, relativePath };
  }

  private assertSize(bytes: number): void {
    if (!Number.isSafeInteger(bytes) || bytes < 0 || bytes > CONTEXT_ITEM_BYTES) {
      throw new ContextStageError("DENIED_CONTEXT_TOO_LARGE", `Each context item is limited to ${CONTEXT_ITEM_KIB} KiB`);
    }
  }
}

/** Enforce at most eight 256-KiB references and a 1-MiB aggregate envelope. */
export function validateContextEnvelope(items: readonly StagedContext[]): void {
  if (items.length > CONTEXT_REF_LIMIT) {
    throw new ContextStageError("DENIED_CONTEXT_COUNT", "At most 8 context references are allowed");
  }
  let total = 0;
  for (const item of items) {
    if (!Number.isSafeInteger(item.bytes) || item.bytes < 0 || item.bytes > CONTEXT_ITEM_BYTES) {
      throw new ContextStageError("DENIED_CONTEXT_TOO_LARGE", `Each context item is limited to ${CONTEXT_ITEM_KIB} KiB`);
    }
    total += item.bytes;
  }
  if (total > CONTEXT_TOTAL_BYTES) {
    throw new ContextStageError("DENIED_CONTEXT_TOTAL_TOO_LARGE", "Context references are limited to 1 MiB total");
  }
}

export class ContextStageError extends Error {
  constructor(readonly code: string, message: string) {
    super(message);
    this.name = "ContextStageError";
  }
}

/** Trim and validate a bounded control-free context identifier. */
function validId(value: string): string {
  const id = value.trim();
  if (!id || id.length > 128 || /[\u0000-\u001f]/.test(id)) {
    throw new ContextStageError("DENIED_CONTEXT_ID_INVALID", "Context id is invalid");
  }
  return id;
}

/** Validate non-negative safe-integer coordinates and end-exclusive ordering. */
function assertRange(range: ContextRange): void {
  const values = [range.start.line, range.start.character, range.end.line, range.end.character];
  if (!values.every((value) => Number.isSafeInteger(value) && value >= 0)) {
    throw new ContextStageError("DENIED_CONTEXT_RANGE_INVALID", "Selection range is invalid");
  }
  if (range.end.line < range.start.line || (range.end.line === range.start.line && range.end.character < range.start.character)) {
    throw new ContextStageError("DENIED_CONTEXT_RANGE_INVALID", "Selection end must be end-exclusive and after its start");
  }
}

/** Return true only when candidate is a strict descendant of root. */
function isContained(root: string, candidate: string): boolean {
  const relative = path.relative(root, candidate);
  return relative !== "" && relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
}

/** Return true when candidate is root itself or a strict descendant. */
function isContainedOrSame(root: string, candidate: string): boolean {
  return samePath(root, candidate) || isContained(root, candidate);
}

/** Compare resolved paths case-insensitively only on Windows. */
function samePath(left: string, right: string): boolean {
  const a = path.resolve(left);
  const b = path.resolve(right);
  return process.platform === "win32" ? a.toLocaleLowerCase() === b.toLocaleLowerCase() : a === b;
}
