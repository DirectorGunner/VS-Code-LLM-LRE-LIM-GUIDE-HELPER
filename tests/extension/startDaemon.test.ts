import assert from "node:assert/strict";
import { test } from "node:test";

import {
  DAEMON_READINESS_ATTEMPTS,
  DAEMON_READINESS_INTERVAL_MS,
  DAEMON_TERMINAL_MESSAGE,
  daemonTerminalName,
  daemonTerminalOptions,
  disposeDaemonTerminal,
  startDaemonTerminal,
  TerminalOptionsShape,
  TerminalPort,
  WindowPort,
} from "../../extension/src/startDaemon";

class FakeTerminal implements TerminalPort {
  shown = 0;
  disposed = 0;
  preserveFocus: boolean | undefined;

  constructor(
    readonly name: string,
    public exitStatus: unknown = undefined,
  ) {}

  show(preserveFocus?: boolean): void {
    this.shown += 1;
    this.preserveFocus = preserveFocus;
  }

  dispose(): void {
    this.disposed += 1;
  }
}

class FakeWindow implements WindowPort<FakeTerminal> {
  readonly created: TerminalOptionsShape[] = [];

  constructor(public terminals: FakeTerminal[] = []) {}

  createTerminal(options: TerminalOptionsShape): FakeTerminal {
    this.created.push(options);
    const terminal = new FakeTerminal(options.name);
    this.terminals = [...this.terminals, terminal];
    return terminal;
  }
}

test("terminal options: the terminal IS the daemon process — python + kaizen.py daemon run, cwd workspace", () => {
  const options = daemonTerminalOptions("D:/venv/python.exe", "D:/repo", "D:/repo/kaizen.py", "D:/workspace");
  assert.deepEqual(options, {
    name: daemonTerminalName("D:/repo"),
    cwd: "D:/repo",
    shellPath: "D:/venv/python.exe",
    shellArgs: ["D:/repo/kaizen.py", "daemon", "run", "--workspace-root", "D:/workspace"],
    message: DAEMON_TERMINAL_MESSAGE,
  });
});

test("bounded readiness polling accompanies control-first progressive-provider startup copy", () => {
  assert.ok((DAEMON_READINESS_ATTEMPTS - 1) * DAEMON_READINESS_INTERVAL_MS >= 210_000);
  assert.ok(DAEMON_READINESS_ATTEMPTS <= 120);
  assert.match(DAEMON_TERMINAL_MESSAGE, /Control becomes available without waiting for provider discovery/);
  assert.match(DAEMON_TERMINAL_MESSAGE, /provider capabilities appear progressively/);
  assert.doesNotMatch(DAEMON_TERMINAL_MESSAGE, /cold capability discovery|up to 4 minutes/);
  assert.match(DAEMON_TERMINAL_MESSAGE, /visible terminal owns the daemon process/);
  assert.match(DAEMON_TERMINAL_MESSAGE, /Ctrl\+C/);
  assert.match(DAEMON_TERMINAL_MESSAGE, /\r\n$/);
});

test("selected local endpoints are inherited only by a newly created daemon terminal", () => {
  const environment = {
    KAIZEN_LLM_BASE_URL: "http://127.0.0.1:11434/v1",
    KAIZEN_OPENAI_COMPAT_BASE_URL: "http://127.0.0.1:8080/v1",
  };
  const options = daemonTerminalOptions("py", "D:/repo", "D:/repo/kaizen.py", "D:/workspace", environment);
  assert.deepEqual(options.env, environment);

  const window = new FakeWindow();
  startDaemonTerminal(window, "py", "D:/repo", "D:/repo/kaizen.py", "D:/workspace", environment);
  assert.deepEqual(window.created[0].env, environment);
});

test("no live daemon terminal: creates one and reveals it", () => {
  const window = new FakeWindow();
  const { terminal, created } = startDaemonTerminal(window, "py", "D:/repo", "D:/repo/kaizen.py", "D:/workspace");
  assert.equal(created, true);
  assert.equal(window.created.length, 1);
  assert.deepEqual(window.created[0], daemonTerminalOptions("py", "D:/repo", "D:/repo/kaizen.py", "D:/workspace"));
  assert.equal(terminal.name, daemonTerminalName("D:/repo"));
  assert.equal((terminal as FakeTerminal).shown, 1);
  assert.equal((terminal as FakeTerminal).preserveFocus, true);
});

test("live daemon terminal exists: reveals it, never spawns a second daemon", () => {
  const live = new FakeTerminal(daemonTerminalName("D:/repo"));
  const window = new FakeWindow([live]);
  const { terminal, created } = startDaemonTerminal(window, "py", "D:/repo", "D:/repo/kaizen.py", "D:/workspace");
  assert.equal(created, false);
  assert.equal(terminal, live);
  assert.equal(window.created.length, 0);
  assert.equal(live.shown, 1);
  assert.equal(live.preserveFocus, true);
});

test("exited daemon terminal is dead: a fresh one is created", () => {
  const dead = new FakeTerminal(daemonTerminalName("D:/repo"), { code: 0 });
  const window = new FakeWindow([dead]);
  const { created } = startDaemonTerminal(window, "py", "D:/repo", "D:/repo/kaizen.py", "D:/workspace");
  assert.equal(created, true);
  assert.equal(window.created.length, 1);
  assert.equal(dead.shown, 0);
});

test("unrelated terminals are ignored", () => {
  const other = new FakeTerminal("build");
  const window = new FakeWindow([other]);
  const { created } = startDaemonTerminal(window, "py", "D:/repo", "D:/repo/kaizen.py", "D:/workspace");
  assert.equal(created, true);
  assert.equal(window.created.length, 1);
  assert.equal(other.shown, 0);
});

test("a live daemon terminal for another Kaizen root is never reused", () => {
  const otherRoot = new FakeTerminal(daemonTerminalName("D:/other-root"));
  const window = new FakeWindow([otherRoot]);
  const { terminal, created } = startDaemonTerminal(window, "py", "D:/repo", "D:/repo/kaizen.py", "D:/workspace");
  assert.equal(created, true);
  assert.notEqual(terminal, otherRoot);
  assert.equal(otherRoot.shown, 0);
  assert.equal(window.created[0].name, daemonTerminalName("D:/repo"));
});

test("two activations for one root never yield two live daemon terminals (singleton reuse)", () => {
  // The visible-terminal daemon's per-root terminal name is its singleton guard: a second start for the
  // same root while the first terminal is still live reveals the existing terminal instead of spawning a
  // second daemon process (fix daemon-lifecycle: no dual spawn for one workspace root).
  const window = new FakeWindow();
  const first = startDaemonTerminal(window, "py", "D:/repo", "D:/repo/kaizen.py", "D:/workspace");
  assert.equal(first.created, true);
  const second = startDaemonTerminal(window, "py", "D:/repo", "D:/repo/kaizen.py", "D:/workspace");
  assert.equal(second.created, false, "the second activation must NOT create a second daemon terminal");
  assert.equal(second.terminal, first.terminal, "it reveals the one live daemon terminal");
  assert.equal(window.created.length, 1, "exactly one daemon terminal ever exists for this root");
});

test("disposeDaemonTerminal stops the live visible daemon for one root and reports it found", () => {
  const live = new FakeTerminal(daemonTerminalName("D:/repo"));
  const otherRoot = new FakeTerminal(daemonTerminalName("D:/other-root"));
  const unrelated = new FakeTerminal("build");
  const window = new FakeWindow([live, otherRoot, unrelated]);
  const found = disposeDaemonTerminal(window, "D:/repo");
  assert.equal(found, true, "a live daemon terminal for this root was found and disposed");
  assert.equal(live.disposed, 1, "the terminal IS the daemon process; disposing it stops the daemon");
  assert.equal(otherRoot.disposed, 0, "another root's daemon is never touched");
  assert.equal(unrelated.disposed, 0, "unrelated terminals are never disposed");
});

test("disposeDaemonTerminal returns false when no live daemon terminal exists (nothing to stop)", () => {
  const dead = new FakeTerminal(daemonTerminalName("D:/repo"), { code: 0 });
  const window = new FakeWindow([dead]);
  assert.equal(disposeDaemonTerminal(window, "D:/repo"), false, "an exited terminal is not a live daemon");
  assert.equal(dead.disposed, 0);
  assert.equal(disposeDaemonTerminal(new FakeWindow(), "D:/repo"), false, "no terminals => nothing to stop");
});
