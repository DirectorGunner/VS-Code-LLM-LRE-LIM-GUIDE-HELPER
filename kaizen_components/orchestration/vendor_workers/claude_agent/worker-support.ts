/** Fail-closed line-delimited JSON protocol bridge between the host adapter and one Claude Agent SDK session; stdout carries protocol frames only. */

import { createHash, randomUUID } from "node:crypto";
import { lstat, mkdir, readFile, realpath, rename, stat, unlink, writeFile } from "node:fs/promises";
import { dirname, isAbsolute, join, parse, relative, resolve, sep } from "node:path";
import { createInterface } from "node:readline";
import { TextDecoder } from "node:util";

import {
  createSdkMcpServer,
  type Query,
  type SDKUserMessage,
} from "@anthropic-ai/claude-agent-sdk";

import {
  JournalReceiver,
  journalChunkBodies,
  serializeJournal,
  validateJournalAck,
  type JournalBoundary,
  type ModelIOAck,
} from "./journal.js";
import {
  PROTOCOL_VERSION,
  TURN_EVENTS,
  ProtocolFailure,
  assertDisabledSurface,
  canonicalJson,
  idValue,
  integerValue,
  objectValue,
  protocolFailure,
  sendFrame,
  splitUtf8,
  stringValue,
  validateRequest,
  type JsonObject,
  type RequestFrame,
} from "./protocol.js";
import {
  AsyncInput,
  extractTextDelta,
  MAX_EFFORT_LENGTH,
  normalizeSdkMessage,
  sanitizeCatalog,
  sdkEnvironment,
  startSdkQuery,
  type Effort,
  type ModelEntry,
} from "./sdk_session.js";
import {
  MCP_TOOL_NAMES,
  SDK_TOOL_NAMES,
  TOOL_NAMES,
  TOOL_SCHEMA_CONTRACT,
  WORKFLOW_TOOL_NAME,
  controlledToolSchemasPass,
  createKaizenTools,
  processToolSchemaPass,
  type ToolCallResult,
  type ToolName,
} from "./tool_bridge.js";
import {
  normalizeTaskEvent,
  WorkflowRelaunchLatch,
  workflowInput,
  workflowLaunching,
  workflowOutputs,
} from "./workflow.js";
import {
  WorkflowProbeTracker,
  type WorkflowProbeCorrelation,
} from "./workflow_probe.js";

declare global { type HeadersInit = NonNullable<RequestInit["headers"]>; }

export type UserMessageContent = Exclude<SDKUserMessage["message"]["content"], string>;

export const SDK_VERSION = "0.3.207";
export const MAX_DELTA_BYTES = 32_768;
export const MAX_CONTEXT_BYTES = 256 * 1024;
export const MAX_CONTEXT_TOTAL_BYTES = 1_048_576;
export const MAX_IMAGE_BYTES = 4 * 1024 * 1024;
export const MAX_PROPOSAL_TOTAL_BYTES = 64 * 1024 * 1024;
export const SHA256 = /^[0-9a-f]{64}$/;
export const TEXT_CONTROL_OK = new Set([9, 10, 13]);
export const CAPABILITY_PROBE_VERSION = 1;
export const CAPABILITY_PROBE_FEATURES = [
  "streaming",
  "image_attachments",
  "governed_context",
  "diff_snapshots",
  "controlled_tools",
  "process_execution",
] as const;
export type CapabilityProbeFeature = typeof CAPABILITY_PROBE_FEATURES[number];
export const CAPABILITY_PROBE_EVIDENCE: Record<CapabilityProbeFeature, string> = {
  streaming: "sdk-delta-parser-and-32k-fragmentation",
  image_attachments: "verified-reference-to-sdk-image-block",
  governed_context: "verified-reference-to-governed-prompt",
  diff_snapshots: "proposal-outbox-reference-roundtrip",
  controlled_tools: "exact-kaizen-tool-schema-set",
  process_execution: "direct-argv-process-schema",
};
export interface LocalReference {
  root: "runtime" | "cache";
  path: string;
  sha256: string;
  bytes: number;
  encoding?: "utf-8";
  media_type?: "image/png" | "image/jpeg" | "image/webp" | "image/gif";
}

export interface ToolResolution {
  ok: boolean;
  body: JsonObject;
}

export interface PendingJournalAck {
  payload: Buffer;
  resolve: (value: ModelIOAck) => void;
  reject: (reason: Error) => void;
  timeout: NodeJS.Timeout;
}

export interface WorkflowStopReceipt {
  correlation: WorkflowProbeCorrelation;
  journalId: string;
}

export interface PendingRelaunchTurn {
  turnId: string;
  relaunchJournalId: string;
  message?: SDKUserMessage;
  released: boolean;
}

console.log = () => undefined;
console.info = () => undefined;
console.debug = () => undefined;

/** Decode declared UTF-8 strictly and reject disallowed control characters before SDK use. */
export function decodeDeclaredUtf8(content: Buffer): string {
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(content);
  } catch {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.encoding");
  }
  for (const point of text) {
    const codepoint = point.codePointAt(0)!;
    if (codepoint < 32 && !TEXT_CONTROL_OK.has(codepoint)) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.encoding");
    }
  }
  return text;
}

/** Bind one capability claim to its version, feature, challenge, and fixed enforcement evidence. */
export function capabilityProbeDigest(feature: CapabilityProbeFeature, challenge: string): string {
  const material = `kaizen-capability-probe-v${CAPABILITY_PROBE_VERSION}\0${feature}\0${challenge}\0${CAPABILITY_PROBE_EVIDENCE[feature]}`;
  return createHash("sha256").update(material, "utf8").digest("hex");
}

/** Test lexical path containment without accepting sibling-prefix or absolute-relative escapes. */
export function containedPath(candidate: string, root: string): boolean {
  const rel = relative(root, candidate);
  return rel === "" || (!rel.startsWith(`..${sep}`) && rel !== ".." && !isAbsolute(rel));
}

/** Compare normalized paths through mutual containment for platform-sensitive equality. */
export function samePath(left: string, right: string): boolean {
  return containedPath(left, right) && containedPath(right, left);
}

/** Read only the stable filesystem error code from an unknown failure. */
export function errorCode(error: unknown): string | undefined {
  return (error as NodeJS.ErrnoException).code;
}

/** Validate a plain directory against the single-user pre-existing-swap threat model; this is not a handle-relative hostile-concurrency guarantee. */
export async function assertPlainDirectory(path: string, field: string, containingRoot?: string): Promise<string> {
  const lexical = resolve(path);
  let info;
  try {
    info = await lstat(lexical);
  } catch {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  }
  if (!info.isDirectory() || info.isSymbolicLink()) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  }
  const actual = await realpath(lexical);
  if (!samePath(actual, lexical) || (containingRoot !== undefined && !containedPath(actual, containingRoot))) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  }
  return actual;
}

// These checks enforce the local single-user contract against pre-existing reparse replacements.
// They are not handle-relative OS containment and do not claim safety against a concurrent hostile swap.
/** Create or validate one plain child directory under the pre-existing-reparse-replacement threat model. */
export async function ensurePlainChildDirectory(parent: string, parentReal: string, name: string,
                                         field: string): Promise<{ path: string; real: string }> {
  if (!/^[A-Za-z0-9._-]{1,64}$/.test(name)) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  const path = resolve(parent, name);
  if (!samePath(dirname(path), resolve(parent))) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  try {
    await mkdir(path);
  } catch (error) {
    if (errorCode(error) !== "EEXIST") throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  }
  return { path, real: await assertPlainDirectory(path, field, parentReal) };
}

/** Read a contained plain file under the single-user, non-hostile-concurrent-swap threat model. */
export async function readPlainFile(path: string, containingRoot: string, field: string): Promise<Buffer | undefined> {
  let info;
  try {
    info = await lstat(path);
  } catch (error) {
    if (errorCode(error) === "ENOENT") return undefined;
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  }
  if (!info.isFile() || info.isSymbolicLink()) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  const actual = await realpath(path);
  if (!samePath(actual, resolve(path)) || !containedPath(actual, containingRoot)) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  }
  return await readFile(actual);
}

/** Resolve one absolute non-system-drive path or deny the configured root fail closed. */
export function assertNonSystemAbsolute(path: string, field: string): string {
  if (!isAbsolute(path)) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  if (process.platform === "win32") {
    const systemDrive = (process.env.SystemDrive ?? "").replace(/[\\/]+$/, "").toLowerCase();
    const drive = parse(path).root.replace(/[\\/]+$/, "").toLowerCase();
    if (!systemDrive || !drive || drive === systemDrive) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
    }
  }
  return resolve(path);
}

/** Load the three required worker roots from the environment and reject unsafe locations. */
export function rootsFromEnvironment(): { workspace: string; runtime: string; cache: string } {
  return {
    workspace: assertNonSystemAbsolute(stringValue(process.env.KAIZEN_WORKSPACE_ROOT, "workspace_root", 4096), "workspace_root"),
    runtime: assertNonSystemAbsolute(stringValue(process.env.KAIZEN_CLAUDE_SESSION_ROOT, "runtime_root", 4096), "runtime_root"),
    cache: assertNonSystemAbsolute(stringValue(process.env.KAIZEN_CLAUDE_CACHE_ROOT, "cache_root", 4096), "cache_root"),
  };
}

/** Reject every symlink or reparse component and confirm final realpath containment under root. */
export async function rejectReparseChain(root: string, relativePath: string): Promise<string> {
  const pieces = relativePath.split("/");
  let cursor = root;
  const rootInfo = await lstat(root);
  if (rootInfo.isSymbolicLink()) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.root");
  for (const piece of pieces) {
    cursor = join(cursor, piece);
    const info = await lstat(cursor);
    if (info.isSymbolicLink()) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.path");
  }
  const actualRoot = await realpath(root);
  const actual = await realpath(cursor);
  if (!containedPath(actual, actualRoot)) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.path");
  return actual;
}

/** Validate an exact bounded content-addressed reference before any filesystem access. */
export function referenceValue(value: unknown): LocalReference {
  const raw = objectValue(value, "reference");
  const allowed = new Set(["root", "path", "sha256", "bytes", "encoding", "media_type"]);
  if (Object.keys(raw).some((key) => !allowed.has(key)) || (raw.root !== "runtime" && raw.root !== "cache")) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference");
  }
  const path = stringValue(raw.path, "reference.path", 4096);
  if (path.includes("\\") || path.includes(":") || path.startsWith("/") || path.split("/").some((part) => !part || part === "." || part === "..")) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.path");
  }
  const sha256 = stringValue(raw.sha256, "reference.sha256", 64);
  if (!SHA256.test(sha256)) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.sha256");
  const bytes = integerValue(raw.bytes, "reference.bytes", 0, MAX_PROPOSAL_TOTAL_BYTES);
  if (raw.encoding !== undefined && raw.encoding !== "utf-8") throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.encoding");
  const media = raw.media_type;
  if (media !== undefined && !["image/png", "image/jpeg", "image/webp", "image/gif"].includes(String(media))) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.media_type");
  }
  return { root: raw.root, path, sha256, bytes, ...(raw.encoding ? { encoding: "utf-8" as const } : {}),
    ...(media ? { media_type: media as LocalReference["media_type"] } : {}) };
}

/** Match supported image media types against their required leading container signatures. */
export function validImageMagic(content: Buffer, mediaType: LocalReference["media_type"]): boolean {
  if (mediaType === "image/png") return content.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]));
  if (mediaType === "image/jpeg") return content.length >= 3 && content[0] === 0xff && content[1] === 0xd8 && content[2] === 0xff;
  if (mediaType === "image/gif") return content.subarray(0, 6).toString("ascii") === "GIF87a" || content.subarray(0, 6).toString("ascii") === "GIF89a";
  if (mediaType === "image/webp") return content.subarray(0, 4).toString("ascii") === "RIFF" && content.subarray(8, 12).toString("ascii") === "WEBP";
  return false;
}

/** Resolve and verify a bounded runtime/cache reference, including containment, digest, encoding, and image magic. */
export async function readReference(value: unknown, roots: { runtime: string; cache: string }, maximum: number,
                             requireEncoding?: "utf-8", requireImage = false): Promise<{ ref: LocalReference; content: Buffer }> {
  const ref = referenceValue(value);
  if (ref.bytes > maximum) throw new ProtocolFailure("DENIED_WORKER_OVERSIZE", "reference.bytes");
  if (requireEncoding && ref.encoding !== requireEncoding) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.encoding");
  if (requireImage && !ref.media_type) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.media_type");
  const base = ref.root === "runtime" ? roots.runtime : roots.cache;
  const path = await rejectReparseChain(base, ref.path);
  const info = await stat(path);
  if (!info.isFile() || info.size !== ref.bytes) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.bytes");
  const content = await readFile(path);
  if (createHash("sha256").update(content).digest("hex") !== ref.sha256) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.sha256");
  }
  if (requireEncoding === "utf-8") decodeDeclaredUtf8(content);
  if (requireImage && !validImageMagic(content, ref.media_type)) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "reference.media_type");
  }
  return { ref, content };
}

/** Atomically stage one immutable content-addressed diff-probe snapshot; model I/O text never uses this file plane. */
export async function stageDiffSnapshot(content: string, runtimeRoot: string): Promise<LocalReference> {
  const bytes = Buffer.from(content, "utf8");
  const sha256 = createHash("sha256").update(bytes).digest("hex");
  const relativePath = `outbox/sha256/${sha256.slice(0, 2)}/${sha256}.utf8`;
  const runtimeReal = await assertPlainDirectory(runtimeRoot, "outbox.root");
  const outbox = await ensurePlainChildDirectory(runtimeRoot, runtimeReal, "outbox", "outbox");
  const shaRoot = await ensurePlainChildDirectory(outbox.path, outbox.real, "sha256", "outbox.sha256");
  const prefix = await ensurePlainChildDirectory(shaRoot.path, shaRoot.real, sha256.slice(0, 2), "outbox.prefix");
  const target = resolve(prefix.path, `${sha256}.utf8`);
  if (!samePath(dirname(target), prefix.path)) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "outbox.path");
  const existing = await readPlainFile(target, prefix.real, "outbox.target");
  if (existing !== undefined && !existing.equals(bytes)) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "outbox_collision");
  }
  if (existing === undefined) {
    const temporary = resolve(outbox.path, `.stage-${process.pid}-${randomUUID()}`);
    if (!samePath(dirname(temporary), outbox.path)) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "outbox.stage");
    }
    const writeRuntime = await assertPlainDirectory(runtimeRoot, "outbox.root");
    const writeOutbox = await assertPlainDirectory(outbox.path, "outbox", writeRuntime);
    if (!samePath(writeRuntime, runtimeReal) || !samePath(writeOutbox, outbox.real)) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "outbox.changed");
    }
    await writeFile(temporary, bytes, { flag: "wx" });
    let primaryError: unknown;
    try {
      const staged = await readPlainFile(temporary, outbox.real, "outbox.stage");
      if (staged === undefined || !staged.equals(bytes)) {
        throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "outbox.stage");
      }
      const freshRuntime = await assertPlainDirectory(runtimeRoot, "outbox.root");
      const freshOutbox = await assertPlainDirectory(outbox.path, "outbox", freshRuntime);
      const freshShaRoot = await assertPlainDirectory(shaRoot.path, "outbox.sha256", freshOutbox);
      const freshPrefix = await assertPlainDirectory(prefix.path, "outbox.prefix", freshShaRoot);
      if (!samePath(freshOutbox, outbox.real) || !samePath(freshPrefix, prefix.real)) {
        throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "outbox.changed");
      }
      // Hermetic worker-test seam. The adapter admits KAIZEN_FAKE_CLAUDE_* through the subprocess
      // environment it constructs at spawn, never from provider stream identity state.
      const stagedRace = process.env.KAIZEN_FAKE_CLAUDE_STAGE_RENAME_RACE;
      if (stagedRace === "same" || stagedRace === "collision") {
        await writeFile(target, stagedRace === "same" ? bytes : Buffer.from("collision", "utf8"), { flag: "wx" });
        const injected = new Error("injected staged rename race") as NodeJS.ErrnoException;
        injected.code = "EEXIST";
        throw injected;
      }
      await rename(temporary, target);
    } catch (renameError) {
      primaryError = renameError;
      if (new Set(["EEXIST", "EPERM"]).has(errorCode(renameError) ?? "")) {
        try {
          const existing = await readPlainFile(target, prefix.real, "outbox.target");
          if (existing !== undefined) {
            primaryError = existing.equals(bytes)
              ? undefined
              : new ProtocolFailure("DENIED_WORKER_PROTOCOL", "outbox_collision");
          }
        } catch (collisionError) {
          primaryError = collisionError;
        }
      }
    } finally {
      try {
        const freshOutbox = await assertPlainDirectory(outbox.path, "outbox", runtimeReal);
        const staged = await readPlainFile(temporary, freshOutbox, "outbox.stage");
        if (staged !== undefined) await unlink(temporary);
        if (process.env.KAIZEN_FAKE_CLAUDE_STAGE_CLEANUP_ERROR === "1") {
          throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "outbox.cleanup");
        }
      } catch (cleanupError) {
        if (errorCode(cleanupError) !== "ENOENT" && primaryError === undefined) primaryError = cleanupError;
      }
    }
    if (primaryError !== undefined) throw primaryError;
  }
  const landed = await readPlainFile(target, prefix.real, "outbox.target");
  if (landed === undefined || !landed.equals(bytes)) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "outbox.target");
  }
  return { root: "runtime", path: relativePath, sha256, bytes: bytes.length, encoding: "utf-8" };
}

export {
  createSdkMcpServer,
  JournalReceiver,
  journalChunkBodies,
  serializeJournal,
  validateJournalAck,
  PROTOCOL_VERSION,
  TURN_EVENTS,
  ProtocolFailure,
  assertDisabledSurface,
  canonicalJson,
  idValue,
  integerValue,
  objectValue,
  protocolFailure,
  sendFrame,
  splitUtf8,
  stringValue,
  validateRequest,
  AsyncInput,
  extractTextDelta,
  MAX_EFFORT_LENGTH,
  normalizeSdkMessage,
  sanitizeCatalog,
  sdkEnvironment,
  startSdkQuery,
  MCP_TOOL_NAMES,
  SDK_TOOL_NAMES,
  TOOL_NAMES,
  TOOL_SCHEMA_CONTRACT,
  WORKFLOW_TOOL_NAME,
  controlledToolSchemasPass,
  createKaizenTools,
  processToolSchemaPass,
  normalizeTaskEvent,
  WorkflowRelaunchLatch,
  workflowInput,
  workflowLaunching,
  workflowOutputs,
  WorkflowProbeTracker,
  createHash,
  randomUUID,
  createInterface,
};
export type {
  Query,
  SDKUserMessage,
  JournalBoundary,
  ModelIOAck,
  JsonObject,
  RequestFrame,
  Effort,
  ModelEntry,
  ToolCallResult,
  ToolName,
  WorkflowProbeCorrelation,
};
