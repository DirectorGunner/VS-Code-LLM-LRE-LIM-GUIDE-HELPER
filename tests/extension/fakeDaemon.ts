/**
 * Shared fake daemon for the extension client tests (node:test). Speaks the exact loopback JSON-lines
 * protocol ({op,args,token}\n -> one line -> close, one exchange per connection) on the real per-OS
 * transport, so both protocol.test.ts (round-trips) and sessionClient.test.ts (start + long-poll pump)
 * exercise the true socket path, not a stub. Extends the original protocol.test fake with:
 *   - per-op RESPONDERS (a function of the request args, so session/events can advance a cursor and go
 *     terminal on a scripted schedule), alongside plain canned objects, and
 *   - a recorder of received requests (assert the exact approve wire shape), and
 *   - the D21 engine/keepalive persistent-connection exception (plan v6 P1R CONTRACT): the server
 *     authenticates like every op, registers the request's window_id, replies one JSON line, then does
 *     NOT close the socket — it holds the connection open until client EOF/error, then deregisters. A
 *     new keepalive for an already-registered window_id replaces the old registration and closes the
 *     old socket. The daemon exposes the live window_id set and per-window drop notifications so tests
 *     can assert refcount registration and observe server-side drop on client close.
 */

import * as fs from "node:fs";
import * as net from "node:net";
import * as path from "node:path";

import { pipeName, runtimeDir } from "../../extension/src/protocol";
import { makeSocketTestRepoRoot } from "./tempRoot";

export const TOKEN = "test-token-123";
export const WIN = process.platform === "win32";

/** A per-op reply: a fixed object, or a function of the request args (dynamic session/events scripts). */
export type OpResponder = Record<string, unknown> | ((args: Record<string, unknown>, req: Record<string, unknown>) => Record<string, unknown>);

export interface FakeDaemon {
  server: net.Server;
  /** Every request the daemon received, in arrival order (assert wire shapes off this). */
  requests: Array<{ op: string; args: Record<string, unknown>; token: unknown }>;
  /** window_ids with a currently-held keepalive socket (the live refcount set), in registration order. */
  registeredWindowIds: () => string[];
  /** Await the next server-side keepalive drop for `windowId` (deregistration on client EOF/error). */
  onKeepaliveDrop: (windowId: string) => Promise<void>;
  /** Stop accepting connections; one-shot tests close each live exchange before calling this. */
  close: () => void;
}

/** Optional per-daemon behavior knobs; today only the keepalive reply's owner provenance. */
export interface FakeDaemonOptions {
  /** status.owner echoed in the engine/keepalive reply (contract: extension-silent | visible-terminal). */
  keepaliveOwner?: "extension-silent" | "visible-terminal";
}

/** Create a temp repo root with a valid control.token so protocol.request authenticates. */
export function fakeRepoRoot(): string {
  const root = makeSocketTestRepoRoot();
  fs.mkdirSync(runtimeDir(root), { recursive: true });
  fs.writeFileSync(path.join(runtimeDir(root), "control.token"), TOKEN, "utf-8");
  return root;
}

/** The default listen path for a root: named pipe on Windows, UDS on POSIX (the daemon's first choice). */
export function listenPathFor(root: string): string {
  return WIN ? pipeName(root) : path.join(runtimeDir(root), "control.sock");
}

/**
 * Start a fake daemon on `listenPath` (a pipe/UDS path, or 0 for an ephemeral TCP port — the Windows
 * fallback leg). Token is checked first (DENIED_LOOPBACK_AUTH on mismatch); then the matching responder
 * runs, else DENIED_UNKNOWN_OP echoing the request. Every op except engine/keepalive supports exactly
 * one exchange (reply then close). engine/keepalive is the single persistent-connection exception: on a
 * live window_id string (<=128 chars) it registers the window, replies one line, and HOLDS the socket
 * open until the client EOF/errors, then deregisters; a duplicate window_id replaces the prior
 * registration and closes the old socket. Malformed JSON and socket/listen errors surface to the test.
 */
export function startFakeDaemon(
  listenPath: string | number,
  ops: Record<string, OpResponder>,
  options: FakeDaemonOptions = {},
): Promise<FakeDaemon> {
  const requests: FakeDaemon["requests"] = [];
  const keepaliveOwner = options.keepaliveOwner ?? "extension-silent";
  // Live keepalive registrations keyed by window_id; ordered insertion mirrors the daemon refcount set.
  const held = new Map<string, net.Socket>();
  const dropWaiters = new Map<string, Array<() => void>>();
  const notifyDrop = (windowId: string): void => {
    const waiters = dropWaiters.get(windowId);
    if (!waiters) return;
    dropWaiters.delete(windowId);
    for (const resolve of waiters) resolve();
  };

  const server = net.createServer((conn) => {
    let buf = "";
    let responded = false;
    let keepaliveWindowId: string | undefined;
    const deregister = (): void => {
      if (keepaliveWindowId !== undefined && held.get(keepaliveWindowId) === conn) {
        held.delete(keepaliveWindowId);
        notifyDrop(keepaliveWindowId);
      }
    };
    conn.on("error", () => { deregister(); conn.destroy(); });
    conn.on("close", deregister);
    conn.on("data", (chunk) => {
      if (responded) return;
      buf += chunk.toString("utf-8");
      const nl = buf.indexOf("\n");
      if (nl < 0) return;
      responded = true;
      let req: { op: string; args?: Record<string, unknown>; token?: unknown };
      try {
        req = JSON.parse(buf.slice(0, nl)) as typeof req;
      } catch {
        conn.end(JSON.stringify({ status: "DENIED", code: "DENIED_BAD_JSON" }) + "\n");
        return;
      }
      const args = req.args ?? {};
      requests.push({ op: req.op, args, token: req.token });
      if (req.token !== TOKEN) {
        conn.end(JSON.stringify({ status: "DENIED", code: "DENIED_LOOPBACK_AUTH" }) + "\n");
        return;
      }
      if (req.op === "engine/keepalive") {
        const windowId = args.window_id;
        if (typeof windowId !== "string" || windowId.length === 0 || windowId.length > 128) {
          conn.end(JSON.stringify({ status: "DENIED", code: "DENIED_KEEPALIVE_WINDOW_ID" }) + "\n");
          return;
        }
        // A duplicate window_id replaces the prior registration and closes the old socket.
        const prior = held.get(windowId);
        if (prior && prior !== conn) prior.destroy();
        keepaliveWindowId = windowId;
        held.set(windowId, conn);
        // Reply one line, then HOLD open — no conn.end(): the socket lives until the client closes it.
        conn.write(JSON.stringify({ status: "OK", op: "engine/keepalive", window_id: windowId, owner: keepaliveOwner }) + "\n");
        return;
      }
      const responder = ops[req.op];
      const reply =
        responder === undefined
          ? { status: "DENIED", code: "DENIED_UNKNOWN_OP", echo: req }
          : typeof responder === "function"
            ? responder(args, req as Record<string, unknown>)
            : responder;
      conn.end(JSON.stringify(reply) + "\n");
    });
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(listenPath, () => {
      server.off("error", reject);
      server.on("error", () => server.close());
      resolve({
        server,
        requests,
        registeredWindowIds: () => [...held.keys()],
        onKeepaliveDrop: (windowId) =>
          held.has(windowId)
            ? new Promise<void>((res) => {
                const waiters = dropWaiters.get(windowId) ?? [];
                waiters.push(res);
                dropWaiters.set(windowId, waiters);
              })
            : Promise.resolve(),
        close: () => {
          for (const socket of held.values()) socket.destroy();
          held.clear();
          server.close();
        },
      });
    });
  });
}
