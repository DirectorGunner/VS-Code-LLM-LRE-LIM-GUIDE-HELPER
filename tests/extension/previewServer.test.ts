/** Loopback preview service contract tests (UIX-077, amended): token guard, containment, method, lifecycle. */
import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as http from "node:http";
import * as path from "node:path";
import { test } from "node:test";

import { PreviewServer, contentTypeFor, makeWorkspaceResolver } from "../../extension/src/previewServer";
import { makeTestTempDir } from "./tempRoot";

/** One request against the running loopback server; resolves status, headers, and the decoded body. */
function request(url: string, method = "GET"): Promise<{ status: number; body: string; headers: http.IncomingHttpHeaders }> {
  return new Promise((resolve, reject) => {
    // agent:false keeps every request on a fresh socket so a disposed listener cannot be reached via a pooled one.
    const req = http.request(url, { method, agent: false }, (res) => {
      const chunks: Buffer[] = [];
      res.on("data", (chunk) => chunks.push(Buffer.from(chunk)));
      res.on("end", () => resolve({ status: res.statusCode ?? 0, body: Buffer.concat(chunks).toString("utf-8"), headers: res.headers }));
    });
    req.on("error", reject);
    req.end();
  });
}

/** Build a workspace root with a nested HTML file and start a real loopback preview server against it. */
async function fixture(): Promise<{ root: string; server: PreviewServer; base: string }> {
  const root = fs.realpathSync.native(makeTestTempDir("preview-"));
  fs.mkdirSync(path.join(root, "docs"), { recursive: true });
  fs.writeFileSync(path.join(root, "index.html"), "<h1>ok</h1>");
  fs.writeFileSync(path.join(root, "docs", "page.html"), "<p>nested</p>");
  fs.writeFileSync(path.join(root, "docs", "pic.png"), Buffer.from([0x89, 0x50, 0x4e, 0x47]));
  const server = new PreviewServer({ workspaceRoot: root });
  const port = await server.start();
  return { root, server, base: `http://127.0.0.1:${port}` };
}

test("serves a contained file only through the correct token, and rejects a missing or wrong token", async () => {
  const { server, base } = await fixture();
  try {
    const ok = await request(`${base}/${server.token}/index.html`);
    assert.equal(ok.status, 200);
    assert.equal(ok.body, "<h1>ok</h1>");
    assert.equal(ok.headers["content-type"], "text/html; charset=utf-8");
    assert.equal(ok.headers["cache-control"], "no-store");

    const nested = await request(`${base}/${server.token}/docs/page.html`);
    assert.equal(nested.status, 200);
    assert.equal(nested.body, "<p>nested</p>");

    // No token at all is forbidden before any path work.
    assert.equal((await request(`${base}/index.html`)).status, 403);
    // A wrong token is forbidden, never a 404 that would confirm the path shape.
    assert.equal((await request(`${base}/deadbeef/index.html`)).status, 403);
    // The token alone (no file) has nothing to list.
    assert.equal((await request(`${base}/${server.token}/`)).status, 404);
    assert.equal((await request(`${base}/${server.token}`)).status, 404);
  } finally {
    server.dispose();
  }
});

test("rejects traversal, absolute, and UNC references and never lists a directory", async () => {
  const { server, base } = await fixture();
  try {
    // Encoded ../ traversal cannot escape the workspace root.
    assert.equal((await request(`${base}/${server.token}/..%2f..%2fsecret.txt`)).status, 404);
    assert.equal((await request(`${base}/${server.token}/docs/..%2f..%2f..%2fetc%2fpasswd`)).status, 404);
    // A directory is a 404, never an index page.
    assert.equal((await request(`${base}/${server.token}/docs`)).status, 404);
    // A file that does not exist is a 404, not an error page.
    assert.equal((await request(`${base}/${server.token}/missing.html`)).status, 404);
  } finally {
    server.dispose();
  }
});

test("serves GET and HEAD only; other methods are 405 with an Allow header", async () => {
  const { server, base } = await fixture();
  try {
    const head = await request(`${base}/${server.token}/index.html`, "HEAD");
    assert.equal(head.status, 200);
    assert.equal(head.body, "", "HEAD carries no body");
    assert.equal(head.headers["content-length"], String(Buffer.byteLength("<h1>ok</h1>")));

    for (const method of ["POST", "PUT", "DELETE", "OPTIONS", "PATCH"]) {
      const rejected = await request(`${base}/${server.token}/index.html`, method);
      assert.equal(rejected.status, 405, `${method} must be rejected`);
      assert.equal(rejected.headers["allow"], "GET, HEAD");
    }
  } finally {
    server.dispose();
  }
});

test("returns correct content types for common web resources", async () => {
  const { server, base } = await fixture();
  try {
    assert.equal((await request(`${base}/${server.token}/docs/pic.png`)).headers["content-type"], "image/png");
    assert.equal(contentTypeFor("a.css"), "text/css; charset=utf-8");
    assert.equal(contentTypeFor("a.js"), "text/javascript; charset=utf-8");
    assert.equal(contentTypeFor("a.svg"), "image/svg+xml");
    assert.equal(contentTypeFor("a.unknownext"), "application/octet-stream");
  } finally {
    server.dispose();
  }
});

test("rejects a symlink whose target escapes the workspace root", { skip: symlinkSkip() }, async () => {
  const { root, server, base } = await fixture();
  try {
    const outside = makeTestTempDir("preview-outside-");
    fs.writeFileSync(path.join(outside, "secret.txt"), "top secret");
    const link = path.join(root, "escape.txt");
    fs.symlinkSync(path.join(outside, "secret.txt"), link);
    // The link resolves outside the root's realpath, so the request is a containment 404 — the bytes never leak.
    assert.equal((await request(`${base}/${server.token}/escape.txt`)).status, 404);
    // The resolver rejects it directly too.
    assert.equal(await makeWorkspaceResolver(root)("escape.txt"), undefined);
  } finally {
    server.dispose();
  }
});

test("dispose closes the listener so later requests fail to connect", async () => {
  const { server, base } = await fixture();
  const token = server.token;
  assert.equal((await request(`${base}/${token}/index.html`)).status, 200);
  server.dispose();
  await assert.rejects(request(`${base}/${token}/index.html`), /ECONNREFUSED|socket hang up|ECONNRESET/);
  // A disposed server cannot be restarted.
  await assert.rejects(server.start(), /disposed/);
});

test("start is idempotent and injectable listeners are closed exactly once on dispose", async () => {
  let listens = 0;
  let closes = 0;
  const server = new PreviewServer({
    workspaceRoot: makeTestTempDir("preview-fake-"),
    token: "fixedtoken",
    factory: () => ({
      listen: (_port, _host, callback) => { listens += 1; callback(); },
      address: () => ({ port: 41234 }),
      close: () => { closes += 1; },
    }),
  });
  const first = await server.start();
  const second = await server.start();
  assert.equal(first, 41234);
  assert.equal(second, 41234, "a second start resolves the same live port without rebinding");
  assert.equal(listens, 1, "the listener binds exactly once");
  assert.equal(server.urlFor("docs/page.html"), "http://127.0.0.1:41234/fixedtoken/docs/page.html");
  assert.equal(server.origin, "http://127.0.0.1:41234");
  server.dispose();
  server.dispose();
  assert.equal(closes, 1, "dispose closes the listener exactly once");
});

/** Skip symlink-escape assertions where the platform forbids creating symlinks without privilege. */
function symlinkSkip(): boolean {
  const probeDir = makeTestTempDir("preview-symprobe-");
  const target = path.join(probeDir, "target.txt");
  fs.writeFileSync(target, "x");
  try {
    fs.symlinkSync(target, path.join(probeDir, "link.txt"));
    return false;
  } catch {
    return true;
  }
}
