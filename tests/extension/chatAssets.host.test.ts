/** Chat-asset contract tests: host wiring, persistence, and governed context; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";

import { controllerSource, extensionSource, read, readChatCss, webviewSource } from "./chatAssetsHelpers";

test("extension polling continues to refresh the unchanged sidebar and observed data", () => {
  const extension = extensionSource();
  assert.match(extension, /async function refresh\(\)[\s\S]*await panels\.refreshSessions\(\)/);
  assert.match(extension, /let refreshInFlight: Promise<void> \| undefined/);
  assert.match(extension, /if \(refreshInFlight\) return refreshInFlight/);
  assert.match(extension, /finally \{\s*refreshInFlight = undefined/);
  assert.match(extension, /providers\.forEach\(\(p\) => p\.refresh\(\)\)/);
  assert.match(extension, /new ChatPanelManager\([^;]+\(binding\) => bindPanelSession\?\.\(binding\), modelCatalog\.snapshotCapabilities, sessionReadClient\)/);
  assert.match(extension, /bindPanelSession = \(\{ sessionId \}\) => \{[\s\S]*?bindSession\(store\.bindings, sessionId\)[\s\S]*?saveBindings\(bindings\)[\s\S]*?scheduleRefresh\(0\)/);
});

test("daemon-less composer hydration reads C9 before background C11 completes", () => {
  const extension = extensionSource();
  assert.match(extension, /const check = ensure\(targetWorkspaceRoot, forceModelCatalogCheck\);[\s\S]*?if \(forceModelCatalogCheck\) \{[\s\S]*?await check;[\s\S]*?\} else \{[\s\S]*?void check\.then[\s\S]*?const raw = await ports\.sessionReadClient\.capabilitiesSnapshot/);
  assert.match(extension, /checks\.set\(key, operation\);[\s\S]*?ports\.reloadCapabilitySnapshots\(\)/);
});

test("request traffic publishes daemon connection truth and provider-empty state without polling", () => {
  const extension = extensionSource();
  const main = webviewSource();
  const views = read("src", "views.ts");
  assert.match(extension, /const sessionRequest:[\s\S]*?await protocol\.request[\s\S]*?transitionConnection\("connected"\)/);
  assert.match(extension, /catch \(error\) \{[\s\S]*?transitionConnection\(state,[\s\S]*?throw error/);
  assert.match(extension, /updatePanelEnvironment = \(value\) => panels\.setEnvironment\(value\)/);
  // The first Stop still sends the bounded graceful op through the shared handler.
  assert.match(extension, /shutdown: \(\) => control\("shutdown", \{\}, 2500\)/);
  const engineCommands = read("src", "engineCommands.ts");
  assert.match(engineCommands, /createStopDaemonHandler/);
  assert.match(engineCommands, /if \(forceRequested\(\)\) return/);
  assert.match(engineCommands, /const proof = response === null \? null : shutdownProof\(response\)/);
  assert.match(engineCommands, /proof\?\.accepted && proof\.childrenClean[\s\S]*?report\("stopped-gracefully"\)/);
  assert.match(main, /Kaizen engine connected; no provider engines are registered\./);
  assert.match(views, /No provider engines registered/);
});

test("diff documents encode complete identity and evict stale registered keys", () => {
  const provider = read("src", "diffProvider.ts");
  assert.match(provider, /const prefix = identityPrefix\(approval\.agentRunId, approval\.correlationId, approval\.diff\.revision\)/);
  assert.match(provider, /path: `\/\$\{prefix\}\/\$\{encodeURIComponent\(change\.changeId\)\}\/\$\{sideName\}`/);
  assert.match(provider, /return \[encodeURIComponent\(agentRunId\), encodeURIComponent\(correlationId\), revision\]\.join\("\/"\)/);
  assert.match(provider, /if \(document\.isCurrent\(\)\) continue;[\s\S]*this\.documents\.delete\(key\);[\s\S]*this\.changed\.fire\(vscode\.Uri\.parse\(key\)\)/);
});

test("serializer persists only conversation identity and revives through the panel manager", () => {
  const extension = extensionSource();
  const panel = read("src", "chatPanel.ts");
  const main = webviewSource();
  assert.match(extension, /registerWebviewPanelSerializer\(ChatPanelManager\.viewType, panels\)/);
  assert.match(panel, /deserializeWebviewPanel[\s\S]*core\.revive/);
  assert.match(main, /vscode\.setState\(\{ conversationId: message\.snapshot\.conversationId, \.\.\.message\.snapshot\.view \}\)/);
  assert.equal((main.match(/\.setState\(/g) ?? []).length, 1);
  assert.doesNotMatch(main, /setState\([^)]*(?:prompt|draft|queue|attachment|context)/i);
});

test("locked commands, exact keybindings, and only locked chat settings are contributed", () => {
  const pkg = JSON.parse(read("package.json")) as {
    contributes: {
      commands: Array<{ command: string }>;
      keybindings: Array<{ command: string; key: string }>;
      configuration: { properties: Record<string, unknown> };
      menus: Record<string, Array<{ command: string }>>;
    };
  };
  const commands = new Set(pkg.contributes.commands.map((entry) => entry.command));
  for (const command of [
    "kaizen.newConversation", "kaizen.history", "kaizen.focusInput", "kaizen.reopenClosed",
    "kaizen.addFile", "kaizen.addSelection", "kaizen.acceptDiff", "kaizen.rejectDiff", "kaizen.showLogs",
  ]) assert.ok(commands.has(command), `missing ${command}`);
  assert.deepEqual(pkg.contributes.keybindings, [
    { command: "kaizen.openChat", key: "ctrl+alt+j" },
    { command: "kaizen.newConversation", key: "ctrl+alt+n" },
    { command: "kaizen.addSelection", key: "ctrl+alt+a" },
  ]);
  assert.deepEqual(
    Object.keys(pkg.contributes.configuration.properties).filter((key) => key.startsWith("kaizen.chat.")).sort(),
    [
      "kaizen.chat.autosaveBeforeTurn",
      "kaizen.chat.enterBehavior",
      "kaizen.chat.followUpQueueMode",
      "kaizen.chat.renderMarkdown",
    ],
  );
  const menuCommands = Object.values(pkg.contributes.menus).flat().map((entry) => entry.command);
  assert.ok(!menuCommands.includes("kaizen.acceptDiff") && !menuCommands.includes("kaizen.rejectDiff"), "dark diff placeholders have no visible menu");
});

test("new conversation command and webview action both route to a fresh manager tab", () => {
  const extension = extensionSource();
  const renderer = read("src", "chatRenderer.ts");
  const manager = read("src", "chatPanelManager.ts");
  assert.match(extension, /registerCommand\("kaizen\.newConversation", \(\) => panels\.newConversation\(\)/);
  assert.match(renderer, /message\.type === "newConversation"[\s\S]*?actions\.newConversation\(\)/);
  assert.match(manager, /async newConversation\(\)[\s\S]*?state\.create\(\)/);
  assert.match(webviewSource(), /newConversation\.disabled = false/);
  assert.doesNotMatch(renderer, /controller\.handle\(message[^)]*newConversation/);
});

test("tail-session compatibility command uses capability-driven editor chat", () => {
  const pkg = JSON.parse(read("package.json")) as {
    contributes: {
      commands: Array<{ command: string; title: string }>;
      viewsWelcome: Array<{ view: string; contents: string }>;
    };
  };
  const command = pkg.contributes.commands.find((entry) => entry.command === "kaizen.tailSession");
  assert.equal(command?.title, "Agent Kaizen: New Conversation (Compatibility)");
  const extension = extensionSource();
  assert.match(extension, /registerCommand\("kaizen\.tailSession", \(\) => panels\.newConversation\(\)\)/);
  assert.doesNotMatch(extension, /only 'local_llm' is wired|codex\/claude are denied|Prompt for the .* run/);
  const welcome = pkg.contributes.viewsWelcome.find((entry) => entry.view === "kaizenSessions")?.contents ?? "";
  assert.match(welcome, /Start a governed agent turn/);
  assert.doesNotMatch(welcome, /local[-_ ]LLM/i);
});

test("history is a real newest-first driven/observed screen and selection uses daemon ids", () => {
  const main = webviewSource();
  const model = read("src", "historyModel.ts");
  const manager = read("src", "chatPanelManager.ts");
  const extension = extensionSource();
  assert.match(main, /historyController: "driven" \| "observed"/);
  assert.match(main, /type: "historySelect"[\s\S]*sessionId: entry\.sessionId[\s\S]*agentRunId: entry\.agentRunId/);
  assert.match(main, /threadId\.textContent = entry\.threadId[\s\S]*threadId\.title = entry\.threadId/);
  assert.match(main, /copyThreadId\(copy, entry\.threadId\)/);
  assert.match(main, /const threadId = next\.conversation\?\.sessionId[\s\S]*value\.textContent = threadId \?\? ""[\s\S]*value\.title = threadId \?\? ""/);
  assert.match(main, /navigator\.clipboard\.writeText\(threadId\)/);
  assert.match(model, /sort\(\(left, right\) => compareNewest/);
  assert.match(model, /clean\(value\.title\) \?\? titleFallback\(snippet\)/);
  assert.match(model, /runAttribution\(value\.started_by\)[\s\S]*runAttribution\(value\.current\)/);
  assert.match(main, /historyAttribution\(entry\.startedBy\)[\s\S]*historyAttribution\(entry\.current\)/);
  assert.match(main, /historyFact\("Started"[\s\S]*historyFact\("Last reply"/);
  const css = readChatCss();
  assert.match(css, /\.history-row\[data-rating="poor"\][\s\S]*var\(--vscode-charts-red\)/);
  assert.match(css, /\.history-row\[data-rating="acceptable"\][\s\S]*var\(--vscode-charts-blue\)/);
  assert.match(css, /\.history-row\[data-rating="excellent"\][\s\S]*var\(--vscode-charts-green\)/);
  assert.match(css, /\.history-row\[data-has-errors="true"\][\s\S]*var\(--vscode-charts-yellow\)/);
  assert.match(manager, /!active\.hasDraft && active\.controller\.isGenuinelyEmpty\(\)/);
  assert.match(manager, /this\.entries\.get\(await this\.newConversation\(\)\)/);
  assert.match(extension, /registerCommand\("kaizen\.history", \(\) => panels\.showHistory\(\)\)/);
});

test("governed context is host-staged, capability-dark, metadata-only, and never persists prompt bytes", () => {
  const panel = read("src", "chatPanel.ts");
  const stager = read("src", "contextStager.ts");
  const artifactStore = read("src", "artifactStore.ts");
  const mentions = read("src", "mentionIndex.ts");
  const controller = controllerSource();
  const main = webviewSource();
  assert.match(panel, /editor\.document\.getText\(selection\)/);
  assert.match(stager, /Buffer\.from\(exactText, "utf8"\)/);
  assert.match(stager, /snapshot_ref: `sha256:\$\{digest\}`/);
  assert.match(stager, /new SecureArtifactStore\(workspaceRoot, "context"\)/);
  assert.match(artifactStore, /\.part`/);
  assert.match(mentions, /spawn\("git", \["ls-files", "-co", "--exclude-standard", "-z"\]/);
  assert.match(mentions, /shell: false/);
  assert.match(controller, /this\.client\.turn\(text, \{\s*\.\.\.composerEnvelope\(submittedContext, submittedImages\),\s*client_request_id: clientRequestId,\s*\}\)/);
  assert.match(controller, /context_refs: context\.map/);
  // UIX-010/012: file context degrades disabled-not-hidden via the shared denial predicate; only an
  // explicitly advertised governed_context:false (never absent metadata) may degrade the control.
  assert.match(main, /fileContextDenial\(snapshot\) === undefined/);
  assert.doesNotMatch(main, /contextActions\.hidden\s*=/, "contextActions never hides on state");
  assert.doesNotMatch(main, /fileSelection\.hidden\s*=/, "File Selection degrades disabled-not-hidden");
  assert.match(main, /fileContextDenial\(next\)/);
  const controlsSource = read("src", "webview", "profileControls.ts");
  assert.match(controlsSource, /features\.governed_context === false\) return "unsupported"/);
  assert.doesNotMatch(controlsSource, /governed_context === true\) return/, "absent governed_context metadata stays ENABLED");
  assert.equal((main.match(/\.setState\(/g) ?? []).length, 1, "context and prompt remain out of webview persistence");
});

test("reduced fidelity and omission/expiry metadata are visible without replaying historical bytes", () => {
  const main = webviewSource();
  const controller = controllerSource();
  assert.match(controller, /response\.transcript_seeded === true/);
  assert.match(controller, /event\.body_omitted !== true/);
  assert.match(main, /next\.conversation\?\.continuationNotice/);
  assert.match(main, /bytes expired/);
  assert.doesNotMatch(main, /readFile|snapshot_ref/);
});
