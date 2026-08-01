/** Chat-asset contract tests: timeline and message rendering; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";
import * as vm from "node:vm";

import { controllerSource, extensionSource, read, readChatCss, reducerSource, sandboxableMain, webviewSource } from "./chatAssetsHelpers";

test("timeline renderer keys by agent_run_id:sequence_no and mutates existing inline nodes", () => {
  const reducer = reducerSource();
  const main = webviewSource();
  assert.match(reducer, /return `\$\{agentRunId\}:\$\{sequenceNo\}`/);
  assert.match(reducer, /scopedCorrelation\(agentRunId, correlationId\)/);
  assert.match(main, /const timelineNodes = new Map<string, HTMLElement>/);
  assert.match(main, /timelineNodes\.get\(item\.key\)/);
  assert.match(main, /transcript\.replaceChildren\(\.\.\.orderedNodes\)/);
  assert.match(main, /node\.dataset\.timelineKey = item\.key/);
  assert.match(main, /renderToolCard\(node, item\.card\)/);
  assert.match(main, /renderApprovalCard\(node, item\.approval\)/);
});

test("message views render from raw text, isolate HTML, keep exact full-copy authority, and preserve fenced-code copy", () => {
  const main = webviewSource();
  const safeHtml = read("src", "webview", "safeHtmlPreview.ts");
  assert.match(main, /const rawMessageText = new WeakMap<HTMLElement, string>\(\)/);
  assert.match(main, /rawMessageText\.set\(node, text\)/);
  assert.match(main, /timelineRawText\(message\)/);
  assert.match(main, /copyText\(messageButton, raw\)/);
  assert.match(main, /role === "user" \|\| role === "assistant"/);
  assert.match(main, /className = "message-source";\s*source\.textContent = text/);
  assert.match(main, /frame\.setAttribute\("sandbox", ""\)/);
  assert.match(main, /frame\.srcdoc = createSafeHtmlPreviewDocument\(html\)/);
  assert.match(main, /const codeButton = target\.closest<HTMLButtonElement>\("\.copy-code"\)/);
  assert.match(main, /renderedMessageState\.get\(node\)[\s\S]*prior\?\.role === role[\s\S]*prior\.text === text[\s\S]*prior\.label === label[\s\S]*prior\.view === messageViewMode/);
  assert.match(safeHtml, /document\.createElement\("template"\)/);
  assert.match(safeHtml, /sanitizeFragment\(template\.content\)/);
  assert.match(safeHtml, /default-src 'none'; style-src 'unsafe-inline'; script-src 'none'; img-src 'none'; media-src 'none'; font-src 'none'; connect-src 'none'; frame-src 'none'; object-src 'none'; worker-src 'none'; form-action 'none'; base-uri 'none'/);
  assert.doesNotMatch(main, /body\.innerHTML\s*=\s*text|frame\.innerHTML\s*=/);
  assert.match(main, /import \{ renderSafeMarkdown \} from "\.\/safeMarkdown\.js"/);
});

test("model-reply headers use only per-message provider and exact model provenance", () => {
  const main = webviewSource();
  const css = readChatCss();
  assert.match(main, /renderMessage\(node, item\.message\)/);
  assert.match(main, /if \(message\.role !== "assistant"\) return message\.role === "user" \? "User" : "System"/);
  assert.match(main, /if \(!message\.provider \|\| !message\.model\) return "Provider\/model unavailable"/);
  assert.match(main, /return `\$\{providerLabel\(message\.provider\)\} .* \$\{message\.model\}`/);
  assert.match(main, /const streamingLabel = messageRoleLabel\(\{ role: "assistant"[\s\S]*provider: next\.streamingBubble\.provider, model: next\.streamingBubble\.model \}\)/);
  assert.doesNotMatch(main, /messageRoleLabel[\s\S]{0,400}(?:selectedProfile|selectedEngine|snapshot|provider\.value|model\.value)/);
  assert.match(main, /claude: "Claude"[\s\S]*codex: "Codex"[\s\S]*llama_cpp: "llama\.cpp"[\s\S]*ollama: "Ollama"[\s\S]*openai_compatible: "llama\.cpp"[\s\S]*vllm: "vLLM"/);
  assert.match(main, /const copyLabel = role === "assistant" \? "model reply" : `\$\{role\} message`/);
  assert.doesNotMatch(css, /\.message-role\s*\{[^}]*text-transform/);
});

test("HTML frame bound reserves previews for the newest messages and cached frames survive streaming renders", () => {
  const compiledMain = read("out", "webview", "main.js");
  const source = sandboxableMain(compiledMain).concat("\nsetTimelineViewMode('html'); globalThis.selectNewestHtmlPreviewsForTest = selectNewestHtmlPreviews;\n");
  class FakeElement {
    readonly dataset: Record<string, string> = {};
    className = "";
    textContent = "";
    value = "";
    hidden = false;
    disabled = false;
    open = false;
    scrollHeight = 0;
    scrollTop = 0;
    clientHeight = 0;
    append(): void {}
    replaceChildren(): void {}
    addEventListener(): void {}
    setAttribute(): void {}
    removeAttribute(): void {}
    remove(): void {}
    focus(): void {}
    querySelector(): null { return null; }
    closest(): null { return null; }
  }
  const elements = new Map<string, FakeElement>();
  const document = {
    activeElement: null,
    createElement: () => new FakeElement(),
    getElementById: (id: string) => {
      const element = elements.get(id) ?? new FakeElement();
      elements.set(id, element);
      return element;
    },
  };
  const sandbox: Record<string, unknown> = {
    acquireVsCodeApi: () => ({ postMessage: () => undefined, setState: () => undefined }),
    clearTimeout,
    document,
    queueMicrotask,
    setTimeout,
    window: { addEventListener: () => undefined, clearTimeout, queueMicrotask, setInterval: () => 0, setTimeout },
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
  };
  vm.runInNewContext(source, sandbox, { filename: "out/webview/main.js" });
  const selectNewest = sandbox.selectNewestHtmlPreviewsForTest as (items: unknown[]) => Map<string, string>;
  const items = Array.from({ length: 13 }, (_, index) => ({ key: `run:${index + 1}`, kind: "message", message: { role: "assistant", text: `<p>${index + 1}</p>` } }));
  const selected = selectNewest(items);
  assert.equal(selected.size, 12);
  assert.equal(selected.has("run:1"), false);
  assert.equal(selected.get("run:13"), "<p>13</p>");
});

test("queue/draft loss is persistent and destructive actions carry draft state", () => {
  const main = webviewSource();
  const controller = controllerSource();
  const extension = extensionSource();
  assert.doesNotMatch(main, /window\.addEventListener\("beforeunload"|hasEphemeralState\(\)/);
  assert.match(main, /type: "newConversation", hasDraft: prompt\.value\.length > 0/);
  assert.match(main, /temporary and will be lost if this tab reloads or closes/);
  assert.match(controller, /confirmEphemeralLoss\(hasDraft\)/);
  assert.match(extension, /confirmEphemeralLoss: async/);
  assert.match(extension, /\{ modal: true \}/);
});

test("running input queues follow-ups while Chat Stop invokes the Fleet engine Stop command", () => {
  const main = webviewSource();
  const renderer = read("src", "chatRenderer.ts");
  assert.match(main, /const queueMode = running \|\| next\.pendingPrompt/);
  assert.match(main, /send\.textContent = queueMode \? "Queue" : "Send"/);
  assert.match(main, /turnStop\.addEventListener\("click", \(\) => post\(\{ type: "stopDaemon" \}\)\)/);
  assert.match(renderer, /message\.type === "stopDaemon"[\s\S]*?executeCommand\("kaizen\.stopDaemon"\)[\s\S]*?return/);
  assert.doesNotMatch(main, /type: "steer"/);
  assert.match(main, /kill\.addEventListener\("click"/);
});

test("Chat Stop reuses the exact Fleet & Engines daemon-stop command", () => {
  const pkg = JSON.parse(read("package.json")) as {
    contributes: { commands: Array<{ command: string }>; menus: Record<string, Array<{ command: string; when?: string }>> };
  };
  assert.ok(pkg.contributes.commands.some((entry) => entry.command === "kaizen.startDaemon"));
  assert.ok(pkg.contributes.commands.some((entry) => entry.command === "kaizen.stopDaemon"));
  assert.ok(pkg.contributes.menus["view/item/context"].some((entry) => entry.command === "kaizen.startDaemon" && /daemon-down/.test(entry.when ?? "")));
  assert.ok(pkg.contributes.menus["view/item/context"].some((entry) => entry.command === "kaizen.stopDaemon" && /daemon-up/.test(entry.when ?? "")));
  const extension = extensionSource();
  const controller = read("src", "conversationController.ts");
  const commands = read("src", "engineCommands.ts");
  assert.match(extension, /startDaemonTerminal\(/);
  assert.match(extension, /const stopDaemon = createStopDaemonHandler\(\{[\s\S]*?showWarningMessage[\s\S]*?shutdown: \(\) => control\("shutdown", \{\}, 2500\)/);
  assert.match(extension, /const stopDaemon = createStopDaemonHandler\(\{[\s\S]*?killEngineChild: \(\) => engineSupervisor\.killChild\(\)[\s\S]*?disposeVisibleTerminal:/);
  assert.match(extension, /registerCommand\("kaizen\.stopDaemon", stopDaemon\)/);
  assert.match(extension, /engineStoppable: engineSupervisor\.stoppable \|\| store\.status\?\.running === true/);
  assert.match(controller, /this\.environment\.engineStoppable === true[\s\S]*?this\.turnStop\.view|this\.turnStop\.view\([\s\S]*?this\.environment\.engineStoppable === true/);
  assert.match(commands, /if \(active\) \{[\s\S]*?forceActive\(active\)[\s\S]*?return/);
  assert.match(commands, /ports\.report\(killedChild \|\| disposedTerminal \? "force-stopped" : "nothing-found"\)/);
  const renderer = read("src", "chatRenderer.ts");
  assert.doesNotMatch(renderer, /executeCommand\("kaizen\.startDaemon"\)/);
  assert.match(renderer, /message\.type === "stopDaemon"[\s\S]*?executeCommand\("kaizen\.stopDaemon"\)/);
});
