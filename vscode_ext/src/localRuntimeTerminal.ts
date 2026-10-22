import { createHash } from "node:crypto";
import * as http from "node:http";
import * as net from "node:net";
import * as path from "node:path";
import { LocalRuntimeProfile, LocalRuntimePlatform, verifyRuntimeExecutable } from "./localRuntimeProfiles";
import { DisposableTerminalPort, TerminalOptionsShape, TerminalPort, WindowPort } from "./startDaemon";

export const RUNTIME_TERMINAL_PREFIX = "Kaizen Local Runtime";
export const LOCAL_RUNTIME_PORT_PROBE_TIMEOUT_MS = 750;
export const LOCAL_RUNTIME_READY_ATTEMPTS = 120;
export const LOCAL_RUNTIME_READY_INTERVAL_MS = 500;
export const LOCAL_RUNTIME_CATALOG_PROBE_TIMEOUT_MS = 1_000;
const LOCAL_RUNTIME_CATALOG_MAX_BYTES = 1024 * 1024;

/**
 * Distinct, catchable conflict failure (contract state d): the platform's terminal or its configured
 * loopback port is owned by another process, so the command surfaces conflict wording rather than a
 * generic launch failure. "terminal" = another live same-platform Kaizen terminal; "port" = occupied port.
 */
export class LocalRuntimeConflictError extends Error {
  constructor(message: string, readonly conflict: "terminal" | "port") {
    super(message);
    this.name = "LocalRuntimeConflictError";
  }
}

export type LoopbackPortProbeResult =
  | { state: "free" }
  | { state: "occupied" }
  | { state: "timeout" }
  | { state: "error"; code?: string };

export type LoopbackPortProbe = (host: string, port: number, timeoutMs: number) => Promise<LoopbackPortProbeResult>;
export type LocalRuntimeCatalogProbe = (profile: LocalRuntimeProfile, timeoutMs: number) => Promise<boolean>;

export interface LocalRuntimeReadinessOptions {
  attempts?: number;
  intervalMs?: number;
  catalogProbe?: LocalRuntimeCatalogProbe;
  signal?: AbortSignal;
  terminal?: TerminalPort;
}

/** Bounded TCP ownership preflight; connection refusal is the only positive evidence of a free port. */
export const probeLoopbackPort: LoopbackPortProbe = async (host, port, timeoutMs) => await new Promise((resolve) => {
  const socket = net.createConnection({ host, port });
  let settled = false;
  const finish = (result: LoopbackPortProbeResult): void => {
    if (settled) return;
    settled = true;
    socket.destroy();
    resolve(result);
  };
  socket.setTimeout(timeoutMs, () => finish({ state: "timeout" }));
  socket.once("connect", () => finish({ state: "occupied" }));
  socket.once("error", (error: NodeJS.ErrnoException) => {
    finish(error.code === "ECONNREFUSED" ? { state: "free" } : { state: "error", ...(error.code ? { code: error.code } : {}) });
  });
});

/** Runtime-specific loopback catalog URL; a listening socket alone is not provider readiness. */
export function localRuntimeCatalogUrl(profile: LocalRuntimeProfile): URL {
  return profile.platform === "ollama"
    ? new URL("/api/tags", profile.baseUrl)
    : new URL("models", profile.baseUrl.endsWith("/") ? profile.baseUrl : `${profile.baseUrl}/`);
}

/** Validate only the provider's bounded catalog envelope; model contents remain daemon-owned. */
export function runtimeCatalogPayloadReady(profile: LocalRuntimeProfile, statusCode: number | undefined, body: string): boolean {
  if (!statusCode || statusCode < 200 || statusCode >= 300) return false;
  try {
    const value = JSON.parse(body) as unknown;
    const field = profile.platform === "ollama" ? "models" : "data";
    return !!value && typeof value === "object" && !Array.isArray(value) && Array.isArray((value as Record<string, unknown>)[field]);
  } catch {
    return false;
  }
}

/** Require one bounded 2xx JSON response with the platform's catalog array. */
export const probeLocalRuntimeCatalog: LocalRuntimeCatalogProbe = async (profile, timeoutMs) => await new Promise((resolve) => {
  // llama.cpp requires the injected shared process gate; direct HTTP is never its discovery path.
  if (profile.platform === "llama.cpp") { resolve(false); return; }
  let settled = false;
  let request: http.ClientRequest | undefined;
  let response: http.IncomingMessage | undefined;
  let wallClock: ReturnType<typeof setTimeout> | undefined;
  const finish = (ready: boolean): void => {
    if (settled) return;
    settled = true;
    if (wallClock) clearTimeout(wallClock);
    resolve(ready);
  };
  wallClock = setTimeout(() => {
    response?.destroy();
    request?.destroy();
    finish(false);
  }, timeoutMs);
  request = http.get(localRuntimeCatalogUrl(profile), (incoming) => {
    response = incoming;
    if (!incoming.statusCode || incoming.statusCode < 200 || incoming.statusCode >= 300) {
      incoming.resume();
      finish(false);
      return;
    }
    const chunks: Buffer[] = [];
    let bytes = 0;
    incoming.on("data", (chunk: Buffer) => {
      bytes += chunk.length;
      if (bytes > LOCAL_RUNTIME_CATALOG_MAX_BYTES) {
        incoming.destroy();
        finish(false);
        return;
      }
      chunks.push(chunk);
    });
    incoming.once("end", () => {
      if (settled) return;
      finish(runtimeCatalogPayloadReady(profile, incoming.statusCode, Buffer.concat(chunks).toString("utf8")));
    });
    incoming.once("error", () => finish(false));
  });
  request.once("error", () => finish(false));
});

/** One bounded catalog check permits reuse of a healthy loopback runtime without claiming process ownership. */
export async function localRuntimeCatalogReady(
  profile: LocalRuntimeProfile,
  catalogProbe: LocalRuntimeCatalogProbe = probeLocalRuntimeCatalog,
): Promise<boolean> {
  try {
    return await catalogProbe(profile, LOCAL_RUNTIME_CATALOG_PROBE_TIMEOUT_MS);
  } catch {
    return false;
  }
}

/** Digest path identity with samePath's win32 case folding (localRuntimeProfiles.ts) so a DEVROOT
 * drive-letter casing flip (D:\ vs d:\) never renames the same profile's terminal across sessions. */
function canonicalPathIdentity(value: string): string {
  const resolved = path.resolve(value);
  return process.platform === "win32" ? resolved.toLowerCase() : resolved;
}

/** Stable identity prevents a selected fork/version from being confused with a different live terminal. */
export function localRuntimeTerminalName(profile: LocalRuntimeProfile): string {
  const digest = createHash("sha256")
    .update(profile.selectionId)
    .update("\0")
    .update(canonicalPathIdentity(profile.manifestPath))
    .update("\0")
    .update(profile.sha256)
    .update("\0")
    .update(canonicalPathIdentity(profile.executable))
    .update("\0")
    .update(profile.baseUrl)
    .digest("hex")
    .slice(0, 10);
  return `${RUNTIME_TERMINAL_PREFIX} [${profile.platform}:${digest}]`;
}

function alive(terminal: TerminalPort): boolean {
  return terminal.exitStatus === undefined;
}

/** Reveal only the exact selected profile's live terminal. */
export function revealLocalRuntimeTerminal<T extends TerminalPort>(window: WindowPort<T>, profile: LocalRuntimeProfile): T | undefined {
  const terminal = window.terminals.find((candidate) => candidate.name === localRuntimeTerminalName(profile) && alive(candidate));
  terminal?.show(true);
  return terminal;
}

/** Stable per-platform prefix for the runtime terminal name; row state derives from a live match here. */
function localRuntimeTerminalPrefix(platform: LocalRuntimePlatform): string {
  return `${RUNTIME_TERMINAL_PREFIX} [${platform}:`;
}

/**
 * True when a live visible runtime terminal owns this platform, derived purely from window.terminals
 * + the runtime-terminal naming. This is the sole source of the tree's running-vs-stopped row state, so the
 * Stop action is offered exactly when there is a terminal (process) to stop.
 */
export function isLocalRuntimeRunning<T extends TerminalPort>(window: WindowPort<T>, platform: LocalRuntimePlatform): boolean {
  const prefix = localRuntimeTerminalPrefix(platform);
  return window.terminals.some((candidate) => candidate.name.startsWith(prefix) && alive(candidate));
}

/**
 * Stop this platform's running runtime by disposing its visible terminal, which kills the owned
 * process tree (symmetric with Start). Disposes every live terminal that matches the platform prefix (the
 * launch path admits at most one) and returns how many were disposed so the caller reports truthfully and
 * only refreshes when a process was actually stopped.
 */
export function disposeLocalRuntimeTerminal<T extends DisposableTerminalPort>(window: WindowPort<T>, platform: LocalRuntimePlatform): number {
  const prefix = localRuntimeTerminalPrefix(platform);
  const targets = window.terminals.filter((candidate) => candidate.name.startsWith(prefix) && alive(candidate));
  for (const terminal of targets) terminal.dispose();
  return targets.length;
}

/** Direct executable options for a visible, user-stoppable local runtime. */
export function localRuntimeTerminalOptions(profile: LocalRuntimeProfile, devroot: string, modelPath?: string): TerminalOptionsShape {
  const endpoint = new URL(profile.baseUrl);
  if (profile.platform === "ollama") {
    return {
      name: localRuntimeTerminalName(profile),
      cwd: profile.runtimeDirectory,
      shellPath: profile.executable,
      shellArgs: ["serve"],
      env: {
        OLLAMA_HOST: `${endpoint.hostname}:${endpoint.port}`,
        OLLAMA_MODELS: path.join(devroot, "Ollama", "models"),
      },
      message: `Starting selected Ollama profile ${profile.selectionId}. This visible terminal owns the process; press Ctrl+C here to stop it. Selection alone is not proof that this server is live.\r\n`,
    };
  }
  if (!modelPath) throw new Error("A DEVROOT-contained .gguf model is required for llama.cpp");
  return {
    name: localRuntimeTerminalName(profile),
    cwd: profile.runtimeDirectory,
    shellPath: profile.executable,
    shellArgs: ["--model", modelPath, "--host", endpoint.hostname, "--port", endpoint.port],
    message: `Starting selected llama.cpp profile ${profile.selectionId}. This visible terminal owns the process; press Ctrl+C here to stop it. Selection alone is not proof that this server is live.\r\n`,
  };
}

/** Verify then launch directly; never detach, hide, download, kill, or install. */
export async function startLocalRuntimeTerminal<T extends TerminalPort>(
  window: WindowPort<T>,
  profile: LocalRuntimeProfile,
  devroot: string,
  modelPath?: string,
  portProbe: LoopbackPortProbe = probeLoopbackPort,
): Promise<{ terminal: T; created: boolean }> {
  const existing = revealLocalRuntimeTerminal(window, profile);
  if (existing) return { terminal: existing, created: false };
  const conflictPrefix = `${RUNTIME_TERMINAL_PREFIX} [${profile.platform}:`;
  const conflict = window.terminals.find((candidate) => candidate.name.startsWith(conflictPrefix) && alive(candidate));
  if (conflict) {
    throw new LocalRuntimeConflictError(`Another ${profile.platform} profile is running in a visible Kaizen terminal. Stop it there with Ctrl+C before starting this selection.`, "terminal");
  }
  await verifyRuntimeExecutable(profile);
  const endpoint = new URL(profile.baseUrl);
  let portState: LoopbackPortProbeResult;
  try {
    portState = await portProbe(endpoint.hostname, Number(endpoint.port), LOCAL_RUNTIME_PORT_PROBE_TIMEOUT_MS);
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    portState = { state: "error", ...(code ? { code } : {}) };
  }
  if (portState.state === "occupied") {
    throw new LocalRuntimeConflictError(`Loopback endpoint ${endpoint.hostname}:${endpoint.port} is already in use by a process not owned by the exact selected Kaizen terminal. The selected fork/version cannot be proven; stop the existing server first.`, "port");
  }
  if (portState.state === "timeout") {
    throw new Error(`The bounded loopback probe for ${endpoint.hostname}:${endpoint.port} timed out. The selected fork/version cannot be proven, so no runtime was started.`);
  }
  if (portState.state === "error") {
    throw new Error(`The loopback probe for ${endpoint.hostname}:${endpoint.port} failed${portState.code ? ` (${portState.code})` : ""}. The selected fork/version cannot be proven, so no runtime was started.`);
  }
  const terminal = window.createTerminal(localRuntimeTerminalOptions(profile, devroot, modelPath));
  terminal.show(true);
  return { terminal, created: true };
}

/** Wait for the selected runtime's actual catalog endpoint; the daemon remains the final catalog authority. */
export async function waitForLocalRuntimeReady(
  profile: LocalRuntimeProfile,
  options: LocalRuntimeReadinessOptions = {},
): Promise<boolean> {
  const attempts = Math.max(1, options.attempts ?? LOCAL_RUNTIME_READY_ATTEMPTS);
  const intervalMs = Math.max(0, options.intervalMs ?? LOCAL_RUNTIME_READY_INTERVAL_MS);
  const catalogProbe = options.catalogProbe ?? probeLocalRuntimeCatalog;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    if (options.signal?.aborted || (options.terminal && !alive(options.terminal))) return false;
    try {
      const ready = await catalogProbe(profile, LOCAL_RUNTIME_CATALOG_PROBE_TIMEOUT_MS);
      if (options.signal?.aborted || (options.terminal && !alive(options.terminal))) return false;
      if (ready) return true;
    } catch { /* A cold or malformed endpoint remains not ready until the bounded retry budget expires. */ }
    if (attempt + 1 < attempts && intervalMs > 0) await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  return false;
}
