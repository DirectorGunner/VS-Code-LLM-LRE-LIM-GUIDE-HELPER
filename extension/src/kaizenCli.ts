/**
 * Bounded CLI bridge (v8 M8, plan §D): spawns `python kaizen.py <op> ... --json` in the workspace
 * and parses its JSON reply. Reads are the default; owner-confirmed C11 local-model catalog repairs
 * are explicitly daemon-independent. Conversation CONTROL mutations still use loopback (protocol.ts).
 */

import { execFile, spawn } from "child_process";
import * as fs from "fs";
import * as path from "path";

/**
 * Refusal to name an interpreter (UIX-092). Thrown instead of returning a bare `python`/`python3`,
 * because every caller passes this result straight into spawn/execFile/shellPath: any non-throwing
 * "absent" value would still be a launch, and a bare name would be a launch of whatever the inherited
 * search path happens to resolve.
 */
export class InterpreterUnavailableError extends Error {
  readonly code = "DENIED_INTERPRETER_UNAVAILABLE" as const;

  constructor(message: string) {
    super(message);
    this.name = "InterpreterUnavailableError";
  }
}

/** The canonical managed environment's interpreter beneath one development root. */
function managedInterpreter(root: string): string {
  return process.platform === "win32"
    ? path.join(root, "Python", "venvs", "kaizen", "Scripts", "python.exe")
    : path.join(root, "Python", "venvs", "kaizen", "bin", "python");
}

/**
 * Resolve the interpreter for `kaizen.py`: an explicit machine-scoped setting, else the canonical
 * managed environment, else refuse.
 *
 * `configured` MUST already have been read at machine scope — `ExecutableAuthority.interpreter()` in
 * workspaceTrust.ts is the only caller that is allowed to supply it, because UIX-092 forbids workspace
 * content from selecting an executable and a workspace-merged `get("pythonPath")` would let it.
 *
 * Interpreter determinism (fix daemon-lifecycle): resolve the venv from the repoRoot PARENT first and
 * DEVROOT second. Anchoring on the resolved repo root — the same input both spawn paths and every
 * successive activation share — makes them agree on ONE interpreter, so the daemon can never be started
 * once from the kaizen venv and once from the system Python.
 *
 * There is NO ambient fallback (UIX-092, P-05b). This function used to return "python.exe"/"python3"
 * when no managed environment existed, which handed an untrusted inherited search path the ability to
 * choose what Agent Kaizen executes. An absent environment is now an actionable refusal instead.
 */
export function resolvePython(repoRoot: string, configured: string): string {
  const explicit = configured.trim();
  if (explicit) return explicit;
  const devroot = process.env.DEVROOT?.trim();
  const searched: string[] = [];
  for (const root of [path.dirname(path.resolve(repoRoot)), devroot]) {
    if (!root) continue;
    const venv = managedInterpreter(root);
    searched.push(venv);
    try {
      if (fs.statSync(venv).isFile()) return venv;
    } catch {
      // Missing or inaccessible candidates fall through to the next explicit precedence tier.
    }
  }
  throw new InterpreterUnavailableError(
    "No Agent Kaizen Python environment is available, and no interpreter is ever taken from the inherited "
    + 'search path. Set "kaizen.pythonPath" in User (machine) settings, or create the managed environment. '
    + `Searched: ${searched.join(" and ") || "no candidate development root"}.`,
  );
}

/** Parse structured JSON even on nonzero exits; reject only when the bounded reply has no JSON. */
export function kaizenCommand(
  repoRoot: string,
  python: string,
  args: string[],
  timeoutMs = 30000,
): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    execFile(
      python,
      [path.join(repoRoot, "kaizen.py"), ...args, "--json"],
      { cwd: repoRoot, timeout: timeoutMs, maxBuffer: 8 * 1024 * 1024, windowsHide: true },
      (err, stdout, stderr) => {
        // kaizen.py emits structured JSON on DENIED paths too (nonzero exit) — parse before failing.
        const parsed = parseJsonReply(String(err ? stderr ?? "" : stdout ?? ""));
        if (parsed) return resolve(parsed);
        const operation = args[0] ?? "<op>";
        const detail = String(stderr ?? "").trim().slice(-512);
        const overflow = err && "code" in err && err.code === "ERR_CHILD_PROCESS_STDIO_MAXBUFFER";
        reject(new Error(
          overflow
            ? `kaizen.py ${operation} output exceeded 8 MiB`
            : `no JSON from kaizen.py ${operation}${detail ? `: ${detail}` : ""}`,
        ));
      },
    );
  });
}

/** Read-side compatibility wrapper; mutation call sites use kaizenCommand so their authority is explicit. */
export function kaizenRead(
  repoRoot: string,
  python: string,
  args: string[],
  timeoutMs = 30000,
): Promise<Record<string, unknown>> {
  return kaizenCommand(repoRoot, python, args, timeoutMs);
}

/**
 * Run one internal kaizen.py subcommand with a bounded JSON request on stdin.
 *
 * This is the secret-safe bridge used by Profile storage: request data never appears in argv,
 * environment variables, shell text, or a temporary file. The child is awaited to close on every
 * path, and the serialized request buffer is zeroed after stdin accepts it.
 */
export function kaizenStdinCommand(
  repoRoot: string,
  python: string,
  subcommand: string,
  request: Record<string, unknown>,
  timeoutMs = 30000,
  environment: Record<string, string> = {},
): Promise<Record<string, unknown>> {
  if (!/^[a-z][a-z0-9-]*$/.test(subcommand)) return Promise.reject(new Error("invalid kaizen.py subcommand"));
  let requestBytes: Buffer;
  try {
    requestBytes = Buffer.from(JSON.stringify(request), "utf-8");
  } catch {
    return Promise.reject(new Error(`kaizen.py ${subcommand} request is not JSON-serializable`));
  }
  if (requestBytes.byteLength > 1024 * 1024) {
    requestBytes.fill(0);
    return Promise.reject(new Error(`kaizen.py ${subcommand} request exceeded 1 MiB`));
  }
  return new Promise((resolve, reject) => {
    const child = spawn(
      python,
      [path.join(repoRoot, "kaizen.py"), subcommand, "--json"],
      {
        cwd: repoRoot,
        windowsHide: true,
        shell: false,
        stdio: ["pipe", "pipe", "pipe"],
        env: { ...process.env, ...environment },
      },
    );
    const stdout: Buffer[] = [];
    const stderr: Buffer[] = [];
    let stdoutBytes = 0;
    let stderrBytes = 0;
    let settled = false;
    const clearRequest = () => requestBytes.fill(0);
    const finish = (callback: () => void) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      clearRequest();
      callback();
    };
    const overflow = () => {
      child.kill();
      finish(() => reject(new Error(`kaizen.py ${subcommand} output exceeded 8 MiB`)));
    };
    child.stdout.on("data", (chunk: Buffer | string) => {
      const value = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
      stdoutBytes += value.byteLength;
      if (stdoutBytes > 8 * 1024 * 1024) return overflow();
      stdout.push(value);
    });
    child.stderr.on("data", (chunk: Buffer | string) => {
      const value = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
      stderrBytes += value.byteLength;
      if (stderrBytes > 8 * 1024 * 1024) return overflow();
      stderr.push(value);
    });
    child.on("error", () => finish(() => reject(new Error(`kaizen.py ${subcommand} could not start`))));
    child.on("close", (code) => finish(() => {
      const out = Buffer.concat(stdout).toString("utf-8");
      const err = Buffer.concat(stderr).toString("utf-8");
      const parsed = parseJsonReply(code === 0 ? out : err) ?? parseJsonReply(code === 0 ? err : out);
      if (parsed) return resolve(parsed);
      reject(new Error(`no JSON from kaizen.py ${subcommand}`));
    }));
    const timer = setTimeout(() => {
      child.kill();
      finish(() => reject(new Error(`kaizen.py ${subcommand} timed out`)));
    }, timeoutMs);
    child.stdin.on("error", () => undefined);
    child.stdin.end(requestBytes);
  });
}

export function parseJsonReply(output: string): Record<string, unknown> | undefined {
  const lines = output.split(/\r?\n/);
  const candidates = [output.trim(), ...lines.slice().reverse().map((line) => line.trim())];
  for (let index = lines.length - 1; index >= 0; index -= 1) {
    if (lines[index].trim() === "{") candidates.push(lines.slice(index).join("\n").trim());
  }
  for (const candidate of candidates) {
    if (!candidate.startsWith("{") || !candidate.endsWith("}")) continue;
    try {
      const parsed: unknown = JSON.parse(candidate);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) return parsed as Record<string, unknown>;
    } catch {
      // Try the next clean JSON candidate.
    }
  }
  return undefined;
}
