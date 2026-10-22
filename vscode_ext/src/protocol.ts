/**
 * Loopback client for the Kaizen supervisor daemon (mirrors
 * kaizen_components/orchestration/loopback.py byte-for-byte).
 *
 * Wire: ONE JSON object `{op, args, token}` + "\n" per connection; epoch is handler-optional and
 * this client omits it. The server replies with one JSON line and closes. Transports, in daemon preference order: Windows named pipe
 * `\\.\pipe\kaizen-<sha256(lowercased resolved repo root)[:16]>`, TCP fallback advertised in the
 * owner-only `<runtime>/control.addr`, POSIX UDS `<runtime>/control.sock` with the same TCP fallback
 * when the workspace path exceeds the platform UDS limit. The shared token is minted
 * at daemon start into `<runtime>/control.token`; the server refuses DENIED_LOOPBACK_AUTH without it.
 *
 * Pure Node (no vscode import) so the whole module is unit-testable under node:test.
 */

import * as crypto from "crypto";
import * as fs from "fs";
import * as net from "net";
import * as path from "path";
import { projectDataRoot } from "./projectPaths";

export const MAX_LINE_BYTES = 1 << 20; // matches loopback.py _MAX_LINE_BYTES
const LOOPBACK_TIMEOUT = "loopback timeout";

/** Decoded reply-line shape with optional status/code and pass-through fields. */
export interface LoopbackResponse {
  status?: string;
  code?: string;
  [key: string]: unknown;
}

/** Thrown when no daemon transport answers: the UI's clean "daemon not running" state. */
export class DaemonUnreachable extends Error {
  constructor(message: string, readonly requestMayHaveCrossed = false) {
    super(message);
    this.name = "DaemonUnreachable";
  }
}

/** Internal transport error; fallbackSafe means no request bytes crossed the failed transport. */
class LoopbackAttemptError extends DaemonUnreachable {
  constructor(message: string, readonly fallbackSafe: boolean) {
    super(message, !fallbackSafe);
  }
}

/** Canonical outbound-or-inbound PAYLOAD_TOO_LARGE response matching the Python client. */
export function payloadTooLarge(): LoopbackResponse {
  return { status: "DENIED", code: "PAYLOAD_TOO_LARGE", retryable: false, limit_bytes: MAX_LINE_BYTES };
}

/** Hash the resolved root to 16 hex characters, lowercasing only on Windows for parity. */
export function workspaceHash(repoRoot: string, platform: string = process.platform): string {
  // loopback.workspace_hash: sha256 over the RESOLVED root, lowercased on Windows only.
  const resolved = path.resolve(repoRoot);
  const text = platform === "win32" ? resolved.toLowerCase() : resolved;
  return crypto.createHash("sha256").update(text, "utf-8").digest("hex").slice(0, 16);
}

/** Return the Windows named-pipe transport name for a workspace. */
export function pipeName(repoRoot: string): string {
  return `\\\\.\\pipe\\kaizen-${workspaceHash(projectDataRoot(repoRoot))}`;
}

/** Return the selected project data root's orchestration runtime directory. */
export function runtimeDir(repoRoot: string): string {
  return path.join(projectDataRoot(repoRoot), "runtime", "orchestration", "runtime");
}

/** Read the trimmed control token, or null when the daemon is unavailable. */
export function readToken(repoRoot: string): string | null {
  try {
    return fs.readFileSync(path.join(runtimeDir(repoRoot), "control.token"), "utf-8").trim();
  } catch {
    return null;
  }
}

/** Read one exact loopback TCP address from the owner-only endpoint file. */
function readControlAddress(repoRoot: string, missingMessage: string): { host: string; port: number } {
  let addr: string;
  try {
    addr = fs.readFileSync(path.join(runtimeDir(repoRoot), "control.addr"), "utf-8").trim();
  } catch {
    throw new DaemonUnreachable(missingMessage);
  }
  const i = addr.lastIndexOf(":");
  const host = addr.slice(0, i);
  const port = Number(addr.slice(i + 1));
  if (host !== "127.0.0.1" || !Number.isInteger(port) || port < 1 || port > 65_535) {
    throw new DaemonUnreachable("malformed control.addr");
  }
  return { host, port };
}

/** Perform one JSON-line exchange; every rejection is a LoopbackAttemptError. */
function exchange(connectOpts: net.NetConnectOpts, payload: string, timeoutMs: number): Promise<LoopbackResponse> {
  return new Promise((resolve, reject) => {
    const sock = net.connect(connectOpts);
    let buf = Buffer.alloc(0);
    let settled = false;
    let connected = false;
    const fail = (err: Error) => {
      if (!settled) {
        settled = true;
        sock.destroy();
        reject(err);
      }
    };
    sock.setTimeout(timeoutMs, () => fail(new LoopbackAttemptError(LOOPBACK_TIMEOUT, false)));
    sock.on("error", (err) => fail(new LoopbackAttemptError(String(err), !connected)));
    sock.on("connect", () => {
      connected = true;
      sock.write(payload);
    });
    sock.on("data", (chunk) => {
      buf = Buffer.concat([buf, chunk]);
      if (buf.byteLength > MAX_LINE_BYTES && !settled) {
        settled = true;
        sock.destroy();
        resolve(payloadTooLarge());
        return;
      }
      const nl = buf.indexOf(0x0a);
      if (nl >= 0 && !settled) {
        settled = true;
        sock.destroy();
        try {
          const reply: unknown = JSON.parse(buf.subarray(0, nl).toString("utf-8"));
          if (!reply || typeof reply !== "object" || Array.isArray(reply)) throw new Error("reply is not an object");
          resolve(reply as LoopbackResponse);
        } catch (err) {
          reject(new LoopbackAttemptError(`malformed reply: ${err}`, false));
        }
      }
    });
    sock.on("close", () => fail(new LoopbackAttemptError("daemon closed without a reply", !connected)));
  });
}

/**
 * One request/response round-trip. DENIED/ERROR payloads RESOLVE (they are structured answers the UI
 * renders, e.g. DENIED_STALE_FENCE on attach); only transport failures reject (DaemonUnreachable).
 * On Windows, timeoutMs bounds the combined pipe attempt and safe TCP fallback.
 */
export async function request(
  repoRoot: string,
  op: string,
  args: Record<string, unknown> = {},
  timeoutMs = 5000,
): Promise<LoopbackResponse> {
  const token = readToken(repoRoot);
  if (token === null) throw new DaemonUnreachable("no control.token (daemon not running?)");
  const payload = JSON.stringify({ op, args, token }) + "\n";
  if (Buffer.byteLength(payload, "utf-8") > MAX_LINE_BYTES) return payloadTooLarge();

  if (process.platform === "win32") {
    const deadline = Date.now() + timeoutMs;
    try {
      return await exchange({ path: pipeName(repoRoot) }, payload, timeoutMs);
    } catch (error) {
      // Only a pre-connect failure proves no request bytes crossed the pipe. A timeout, malformed
      // response, close, or post-connect error may follow an accepted request and must never replay it.
      if (!(error instanceof LoopbackAttemptError) || !error.fallbackSafe) throw error;
    }
    const { host, port } = readControlAddress(repoRoot, "no loopback transport (pipe/addr) present");
    const remainingMs = deadline - Date.now();
    if (remainingMs <= 0) throw new DaemonUnreachable(LOOPBACK_TIMEOUT);
    return exchange({ host, port }, payload, remainingMs);
  }
  const socketPath = path.join(runtimeDir(repoRoot), "control.sock");
  if (fs.existsSync(socketPath)) return exchange({ path: socketPath }, payload, timeoutMs);
  const { host, port } = readControlAddress(repoRoot, "no loopback transport (uds/addr) present");
  return exchange({ host, port }, payload, timeoutMs);
}

/** A held-open loopback socket: the single persistent-connection exception (engine/keepalive). */
export interface PersistentConnection {
  /** First JSON-line reply the server sends after registration. */
  readonly reply: LoopbackResponse;
  /** Resolves when the socket ends/errors (server closed the registration or transport dropped). */
  readonly closed: Promise<void>;
  /** Explicit client-side EOF; deregisters the window on the server via socket close. */
  close(): void;
}

/**
 * Open ONE persistent loopback connection, send a single request line, read exactly the first reply
 * line, then HOLD the socket open until the caller closes it or the transport drops. This is the sole
 * exception to protocol.ts's one-request-per-connection contract and is used only for engine/keepalive.
 *
 * Transport resolution mirrors {@link request} (Windows named pipe first, then TCP fallback; POSIX
 * UDS else TCP). No fallback replay after connect: a persistent connection has no idempotence guard,
 * so a post-connect failure rejects rather than retrying on a second transport.
 *
 * Inputs: resolved repo root, op, args, control token, and a bounded connect+first-reply timeout.
 * Returns the registered PersistentConnection on an OK-or-any first reply; rejects DaemonUnreachable
 * when no transport answers within the timeout. State: registers window_id server-side until close.
 */
export async function openPersistentConnection(
  repoRoot: string,
  op: string,
  args: Record<string, unknown>,
  token: string,
  connectTimeoutMs = 5000,
): Promise<PersistentConnection> {
  const payload = JSON.stringify({ op, args, token }) + "\n";
  if (Buffer.byteLength(payload, "utf-8") > MAX_LINE_BYTES) throw new DaemonUnreachable("keepalive payload too large");
  const connectOpts = persistentConnectOptions(repoRoot);
  return holdConnection(connectOpts, payload, connectTimeoutMs);
}

/** Resolve the first available persistent-transport connect options without a fallback replay path. */
function persistentConnectOptions(repoRoot: string): net.NetConnectOpts {
  if (process.platform === "win32") {
    // The pipe answers even before the daemon prints readiness; TCP is the only fallback and is
    // resolved lazily by holdConnection only if the pipe connect itself fails synchronously.
    return { path: pipeName(repoRoot) };
  }
  const socketPath = path.join(runtimeDir(repoRoot), "control.sock");
  if (fs.existsSync(socketPath)) return { path: socketPath };
  const { host, port } = readControlAddress(repoRoot, "no loopback transport (uds/addr) present");
  return { host, port };
}

/** Connect, write the request, resolve after the first reply line, and keep the socket open. */
function holdConnection(connectOpts: net.NetConnectOpts, payload: string, connectTimeoutMs: number): Promise<PersistentConnection> {
  return new Promise((resolve, reject) => {
    const sock = net.connect(connectOpts);
    let buf = Buffer.alloc(0);
    let registered = false;
    let closeResolve: () => void = () => undefined;
    const closed = new Promise<void>((res) => { closeResolve = res; });
    const failEarly = (err: Error) => {
      if (registered) return;
      sock.destroy();
      reject(err instanceof DaemonUnreachable ? err : new DaemonUnreachable(String(err)));
    };
    sock.setTimeout(connectTimeoutMs, () => failEarly(new DaemonUnreachable(LOOPBACK_TIMEOUT)));
    sock.on("error", (err) => { failEarly(err instanceof Error ? err : new Error(String(err))); if (registered) closeResolve(); });
    sock.on("connect", () => sock.write(payload));
    sock.on("data", (chunk) => {
      if (registered) return; // Server holds the socket after the first reply; ignore any later bytes.
      buf = Buffer.concat([buf, chunk]);
      if (buf.byteLength > MAX_LINE_BYTES) return failEarly(new DaemonUnreachable("keepalive reply too large"));
      const nl = buf.indexOf(0x0a);
      if (nl < 0) return;
      let reply: LoopbackResponse;
      try {
        const parsed: unknown = JSON.parse(buf.subarray(0, nl).toString("utf-8"));
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("reply is not an object");
        reply = parsed as LoopbackResponse;
      } catch (err) {
        return failEarly(new DaemonUnreachable(`malformed keepalive reply: ${err}`));
      }
      registered = true;
      sock.setTimeout(0); // Clear the connect deadline; the connection now lives until close.
      resolve({ reply, closed, close: () => sock.destroy() });
    });
    sock.on("close", () => { failEarly(new DaemonUnreachable("keepalive closed before first reply")); closeResolve(); });
  });
}
