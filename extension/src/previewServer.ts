/**
 * Loopback preview service (UIX-077, amended): a token-guarded, workspace-confined, GET/HEAD-only
 * static file server bound to 127.0.0.1 on an ephemeral port. The file viewer frames the saved file
 * from this origin so scripts, styles, images, and nested frames run as authored and relative paths
 * resolve against the file's directory — VS Code's webview service worker serves subresource fetches
 * but not iframe navigations, so the Live Preview loopback pattern is the faithful in-panel transport.
 *
 * The server lives no longer than the panel that started it (dispose closes the listener) and never
 * lists directories. Every request path is prefixed by a per-server 128-bit random token; a request
 * without it is rejected before any path work. Resolution is strict realpath containment inside the
 * workspace root: traversal, symlink escapes, and absolute/UNC references are all rejected.
 */

import * as crypto from "node:crypto";
import * as http from "node:http";
import * as fs from "node:fs";
import * as fsp from "node:fs/promises";
import * as path from "node:path";

/** Minimal listener surface so tests can inject a fake and assert lifecycle without binding a real socket. */
export interface PreviewHttpServer {
  listen(port: number, host: string, callback: () => void): void;
  address(): { port: number } | string | null;
  close(callback?: () => void): void;
}

/** Build an http server from a request handler; production uses node:http, tests inject a fake. */
export type PreviewServerFactory = (
  handler: (request: http.IncomingMessage, response: http.ServerResponse) => void,
) => PreviewHttpServer;

/** Resolve a request path to an absolute file inside the root, or undefined when it escapes; realpath-based. */
export type PreviewPathResolver = (relativePath: string) => Promise<string | undefined>;

/** Correct Content-Type for common web resource types; unknown extensions fall back to octet-stream. */
const CONTENT_TYPES: Readonly<Record<string, string>> = {
  ".html": "text/html; charset=utf-8",
  ".htm": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".gif": "image/gif",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
  ".bmp": "image/bmp",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".ttf": "font/ttf",
  ".otf": "font/otf",
  ".txt": "text/plain; charset=utf-8",
  ".md": "text/plain; charset=utf-8",
  ".map": "application/json; charset=utf-8",
  ".wasm": "application/wasm",
  ".mp4": "video/mp4",
  ".webm": "video/webm",
  ".mp3": "audio/mpeg",
  ".ogg": "audio/ogg",
  ".wav": "audio/wav",
};

export function contentTypeFor(fsPath: string): string {
  return CONTENT_TYPES[path.extname(fsPath).toLowerCase()] ?? "application/octet-stream";
}

/**
 * Strict realpath containment: reject absolute/UNC references, resolve the candidate, and require both
 * the candidate and its realpath (following symlinks) to stay inside the workspace root's realpath. A
 * missing file is not an escape — it 404s later; only an existing symlink that escapes is rejected here.
 */
export function makeWorkspaceResolver(workspaceRoot: string): PreviewPathResolver {
  const rootReal = safeRealpath(workspaceRoot) ?? path.resolve(workspaceRoot);
  return async (relativePath: string): Promise<string | undefined> => {
    // A decoded request path must be workspace-relative; absolute, UNC (\\host), or drive-letter refs escape.
    if (relativePath === "" || path.isAbsolute(relativePath) || /^[a-zA-Z]:/.test(relativePath) || /^[\\/]{2}/.test(relativePath)) {
      return undefined;
    }
    const candidate = path.resolve(rootReal, relativePath);
    if (!isInside(rootReal, candidate)) return undefined;
    // Follow symlinks on whatever prefix exists; an escaping realpath (link target outside root) is rejected.
    const real = await realpathAllowingMissing(candidate);
    if (!real || !isInside(rootReal, real)) return undefined;
    return candidate;
  };
}

/** True when child is the root itself or a descendant of it (case-sensitive path arithmetic). */
function isInside(root: string, child: string): boolean {
  if (child === root) return true;
  const relative = path.relative(root, child);
  return relative !== "" && !relative.startsWith("..") && !path.isAbsolute(relative);
}

function safeRealpath(target: string): string | undefined {
  try {
    return fs.realpathSync.native(target);
  } catch {
    return undefined;
  }
}

/** Realpath the longest existing prefix; reject when any existing component escapes, allow a missing tail. */
async function realpathAllowingMissing(target: string): Promise<string | undefined> {
  let probe = target;
  const missing: string[] = [];
  // Walk up to the nearest existing ancestor so a not-yet-created file is not treated as a symlink escape.
  while (true) {
    try {
      const real = await fsp.realpath(probe);
      return missing.length ? path.join(real, ...missing.reverse()) : real;
    } catch {
      const parent = path.dirname(probe);
      if (parent === probe) return undefined;
      missing.push(path.basename(probe));
      probe = parent;
    }
  }
}

export interface PreviewServerOptions {
  workspaceRoot: string;
  /** Inject a fake http server (and optionally a resolver) for tests; production uses the real defaults. */
  factory?: PreviewServerFactory;
  resolver?: PreviewPathResolver;
  token?: string;
}

const defaultFactory: PreviewServerFactory = (handler) => http.createServer(handler);

/** Owns one lazily-bound loopback listener; start() is idempotent and dispose() closes it exactly once. */
export class PreviewServer {
  private readonly workspaceRoot: string;
  private readonly factory: PreviewServerFactory;
  private readonly resolver: PreviewPathResolver;
  readonly token: string;
  private server: PreviewHttpServer | undefined;
  private port: number | undefined;
  private starting: Promise<number> | undefined;
  private disposed = false;

  constructor(options: PreviewServerOptions) {
    this.workspaceRoot = options.workspaceRoot;
    this.factory = options.factory ?? defaultFactory;
    this.resolver = options.resolver ?? makeWorkspaceResolver(options.workspaceRoot);
    this.token = options.token ?? crypto.randomBytes(16).toString("hex");
  }

  /** Bind 127.0.0.1 on an ephemeral port on first call; later calls resolve the same live port. */
  async start(): Promise<number> {
    if (this.disposed) throw new Error("preview server is disposed");
    if (this.port !== undefined) return this.port;
    if (this.starting) return this.starting;
    this.starting = new Promise<number>((resolve, reject) => {
      const server = this.factory((request, response) => this.handle(request, response));
      server.listen(0, "127.0.0.1", () => {
        const address = server.address();
        if (!address || typeof address === "string") {
          server.close();
          reject(new Error("preview server did not bind a TCP port"));
          return;
        }
        this.server = server;
        this.port = address.port;
        resolve(address.port);
      });
    });
    return this.starting;
  }

  /** Compose the loopback URL for a workspace-relative path once the server is bound. */
  urlFor(relativePath: string): string {
    if (this.port === undefined) throw new Error("preview server is not started");
    const encoded = relativePath.split(/[\\/]/).filter((segment) => segment.length > 0).map(encodeURIComponent).join("/");
    return `http://127.0.0.1:${this.port}/${this.token}/${encoded}`;
  }

  /** The loopback origin (scheme + host + port) for CSP grants and image-base construction. */
  get origin(): string | undefined {
    return this.port === undefined ? undefined : `http://127.0.0.1:${this.port}`;
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    const server = this.server;
    // Close the listener and force any lingering keep-alive sockets shut so the port stops answering at once.
    (server as { closeAllConnections?: () => void } | undefined)?.closeAllConnections?.();
    server?.close();
    this.server = undefined;
    this.port = undefined;
    this.starting = undefined;
  }

  /** GET/HEAD only, token required, strict containment, no directory listing, no-store, correct type. */
  private handle(request: http.IncomingMessage, response: http.ServerResponse): void {
    void this.handleAsync(request, response).catch(() => this.fail(response, 500));
  }

  private async handleAsync(request: http.IncomingMessage, response: http.ServerResponse): Promise<void> {
    const method = (request.method ?? "GET").toUpperCase();
    if (method !== "GET" && method !== "HEAD") {
      response.setHeader("Allow", "GET, HEAD");
      this.fail(response, 405);
      return;
    }
    const rawPath = (request.url ?? "/").split("?")[0].split("#")[0];
    let decoded: string;
    try {
      decoded = decodeURIComponent(rawPath);
    } catch {
      this.fail(response, 400);
      return;
    }
    const segments = decoded.split("/").filter((segment) => segment.length > 0);
    // The token guards every path; an absent or mismatched token is rejected before any filesystem work.
    if (segments.length === 0 || segments[0] !== this.token) {
      this.fail(response, 403);
      return;
    }
    const relative = segments.slice(1).join(path.sep);
    if (relative === "") {
      this.fail(response, 404);
      return;
    }
    const resolved = await this.resolver(relative);
    if (!resolved) {
      this.fail(response, 404);
      return;
    }
    let stat: fs.Stats;
    try {
      stat = await fsp.stat(resolved);
    } catch {
      this.fail(response, 404);
      return;
    }
    // No directory listing: a directory request is a 404, never an index page.
    if (!stat.isFile()) {
      this.fail(response, 404);
      return;
    }
    response.statusCode = 200;
    response.setHeader("Content-Type", contentTypeFor(resolved));
    response.setHeader("Content-Length", String(stat.size));
    response.setHeader("Cache-Control", "no-store");
    response.setHeader("X-Content-Type-Options", "nosniff");
    if (method === "HEAD") {
      response.end();
      return;
    }
    await new Promise<void>((resolve, reject) => {
      const stream = fs.createReadStream(resolved);
      stream.on("error", reject);
      stream.on("end", () => resolve());
      stream.pipe(response);
    });
  }

  private fail(response: http.ServerResponse, status: number): void {
    response.statusCode = status;
    response.setHeader("Content-Type", "text/plain; charset=utf-8");
    response.setHeader("Cache-Control", "no-store");
    response.end();
  }
}
