/** Chat-asset contract tests: composer row and history controls; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";

import { historyAttribution, historyMatches, historyModelLabel } from "../../extension/src/webview/historyView";
import { read, readChatCss, webviewSource } from "./chatAssetsHelpers";

test("composer renders Profile, Service, runtime, Model, Effort, Files and the Selected, Permissions, Send second row", () => {
  const html = read("media", "webview", "chat.html");
  const css = readChatCss();
  const primaryStart = html.indexOf('<div class="composer-control-row composer-primary-row">');
  const secondaryStart = html.indexOf('<div class="composer-control-row composer-secondary-row">');
  const footerEnd = html.indexOf("</footer>", secondaryStart);
  assert.ok(primaryStart >= 0 && secondaryStart > primaryStart && footerEnd > secondaryStart);
  const primary = html.slice(primaryStart, secondaryStart);
  const secondary = html.slice(secondaryStart, footerEnd);
  for (const [picker, toggle, active, menu, select] of [
    ["profilePicker", "profileToggle", "profileActive", "profileMenu", "namedProfile"],
    ["providerPicker", "providerToggle", "providerActive", "providerMenu", "provider"],
    ["modelPicker", "modelToggle", "modelActive", "modelMenu", "model"],
    ["effortPicker", "effortToggle", "effortActive", "effortMenu", "effort"],
  ]) {
    assert.match(primary, new RegExp(`<details id="${picker}"[\\s\\S]*?<summary id="${toggle}"[^>]*aria-haspopup="menu"[^>]*aria-controls="${menu}"[^>]*aria-expanded="false"[\\s\\S]*?id="${active}"[\\s\\S]*?id="${menu}"[^>]*role="menu"[\\s\\S]*?<select id="${select}"[^>]*aria-hidden="true"[^>]*tabindex="-1"`));
  }
  assert.match(primary, /id="providerPicker"[\s\S]*id="localRuntimeAction"[\s\S]*id="modelPicker"[\s\S]*id="effortPicker"[\s\S]*id="contextActions"[\s\S]*id="fileSelection"/);
  assert.match(secondary, /id="composerSelectionSummary"[^>]*>Selected:<\/span>[\s\S]*id="permissionPicker"[\s\S]*id="send"/);
  assert.doesNotMatch(secondary, /id="fileSelection"/);
  const primaryIds = ["profilePicker", "providerPicker", "localRuntimeAction", "modelPicker", "effortPicker", "fileSelection"].map((id) => primary.indexOf(`id="${id}"`));
  const secondaryIds = ["composerSelectionSummary", "permissionPicker", "send"].map((id) => secondary.indexOf(`id="${id}"`));
  assert.ok([...primaryIds, ...secondaryIds].every((index) => index >= 0));
  assert.deepEqual([...primaryIds].sort((left, right) => left - right), primaryIds, "row one retains Profile, Service, runtime, Model, Effort, Files order");
  assert.deepEqual([...secondaryIds].sort((left, right) => left - right), secondaryIds, "row two retains summary, Permissions, Send order");
  assert.match(primary, /id="profileActive"[^>]*>Profile<\/span><span class="composer-picker-chevron"/);
  assert.match(primary, /id="providerActive"[^>]*>Service<\/span><span class="composer-picker-chevron"/);
  assert.match(primary, /id="modelActive"[^>]*>Model<\/span><span class="composer-picker-chevron"/);
  assert.match(primary, /id="effortActive"[^>]*>Effort<\/span><span class="composer-picker-chevron"/);
  assert.match(primary, /id="fileSelectionActive"[^>]*>Files<\/span><span class="view-picker-chevron"/);
  assert.match(secondary, /id="permissionActive"[^>]*>Permissions<\/span><span class="composer-picker-chevron"/);
  assert.doesNotMatch(primary + secondary, /id="(?:engine|platform|platformField|localModel|localModelField|modelField|models)"/);
  assert.doesNotMatch(primary, /id="auth"/);
  assert.match(html, /<div id="contextActions"(?![^>]*\bhidden)[^>]*>/, "contextActions must not ship with the hidden attribute");
  assert.match(css, /\.composer-controls\s*\{[^}]*display:\s*grid/);
  assert.match(css, /\.composer-control-row,\s*\.profile-pills,\s*\.context-actions\s*\{[^}]*flex-wrap:\s*nowrap/s);
  assert.match(css, /\.composer-secondary-row\s*\{[^}]*justify-content:\s*space-between/);
  assert.match(css, /\.composer-selection-summary\s*\{[^}]*display:\s*flex[^}]*white-space:\s*nowrap/s);
  assert.match(css, /\.composer-selection-field\s*\{[^}]*min-width:\s*0[^}]*text-overflow:\s*ellipsis/s);
  assert.match(css, /\.composer-selection-field:not\(\.composer-selection-model\)\s*\{[^}]*max-width:\s*16ch/s, "Profile and Service status fields stay compact");
  assert.match(css, /\.composer-selection-model\s*\{[^}]*max-width:\s*24ch/s, "the model-focused status field keeps a larger right-truncated allowance");
  assert.match(css, /\.composer-secondary-actions\s*\{[^}]*display:\s*flex[^}]*flex:\s*0 0 auto/s);
  assert.match(css, /\.profile-pills > \.pill\s*\{[^}]*flex:\s*0 1 auto[^}]*padding:\s*0/s, "primary controls shrink without clipping their menus");
  assert.match(css, /\.composer-runtime-action\s*\{[^}]*flex:\s*0 0 28px[^}]*border-radius:\s*999px/s, "the persistent runtime icon keeps a compact nonshrinking slot");
  assert.match(css, /\.composer-picker-active\s*\{[^}]*max-width:\s*15ch/s);
  assert.match(css, /\.composer-picker > summary\s*\{[^}]*gap:\s*0\.25em[^}]*padding:\s*1px 2px 1px 3px/s, "composer labels keep the compact shared inset");
  assert.match(css, /\.composer-primary-row \.composer-picker > summary\s*\{[^}]*padding-left:\s*5px/s, "Profile, Service, Model, and Effort receive the requested extra left inset");
  assert.match(css, /\.file-selection > summary\s*\{[^}]*gap:\s*0\.25em[^}]*padding-left:\s*3px/s, "Files has the same one-space separation and small left padding");
  assert.match(css, /\.composer-picker-menu\s*\{[^}]*position:\s*fixed[^}]*top:\s*0[^}]*bottom:\s*auto/s, "composer menus use viewport-anchored upward geometry");
  assert.doesNotMatch(css, /\.profile-pills\s*\{[^}]*overflow:\s*hidden/s, "responsive layout must not clip composer menus");
  assert.match(css, /\.file-selection-menu\s*\{[^}]*top:\s*auto[^}]*bottom:\s*calc\(100% \+ 4px\)/s, "Files opens upward");
  const rendererSource = read("src", "webview", "profileRenderer.ts");
  for (const [element, label] of [["provider", "Service"], ["model", "Model"], ["effort", "Effort"]]) {
    assert.match(rendererSource, new RegExp(`bindCompactSelect\\(${element}, elements\\.${element}Compact, 16, "${label}"\\)`));
  }
  assert.match(rendererSource, /bindCompactSelect\(permission, elements\.permissionCompact, 5\)/, "Permissions shows its selected mode within the five-character budget");
  assert.doesNotMatch(rendererSource, /bindCompactSelect\(permission,[^\r\n]*"Permissions"/, "Permissions is never a fixed closed label");
  assert.match(rendererSource, /summaryPrefix\.textContent = "Selected:"/);
  assert.match(rendererSource, /\? "composer-selection-field composer-selection-model"\s*: "composer-selection-field"/s, "the last (model) summary field carries the wider class");
  assert.match(rendererSource, /selectionSummary\.replaceChildren\(summaryPrefix, \.\.\.summaryFields, readiness\)/);
  assert.match(rendererSource, /select\.selectedIndex = selectedIndex/, "browser first-option fallback is explicitly cleared");
  assert.match(rendererSource, /selectionSummary\.title = `\$\{chart\.selectionSummary\.title\}\\n\$\{chart\.selectionSummary\.readiness\.title\}`/, "the summary tooltip carries the readiness detail");
  const menu = /<details id="overflow"[\s\S]*?<\/details>/.exec(html)?.[0] ?? "";
  for (const id of ["auth", "threadRatingPoor", "threadRatingAcceptable", "threadRatingExcellent", "threadRatingClear", "refreshCapabilities", "pruneConversation", "kill"]) {
    assert.match(menu, new RegExp(`id="${id}"`));
  }
  assert.doesNotMatch(menu, /id="stopDaemon"/, "daemon lifecycle lives in the Fleet & Engines sidebar, not the chat overflow menu");
  assert.equal((html.match(/id="turnStop"/g) ?? []).length, 1, "exactly one Chat engine Stop action");
  assert.doesNotMatch(html, /id="(?:interrupt|close)"/);
});

test("Service owns one persistent host-authorized runtime Play/Stop action and Model contains no runtime action", () => {
  const html = read("media", "webview", "chat.html");
  const main = webviewSource();
  const renderer = read("src", "webview", "profileRenderer.ts");
  const protocol = [
    read("src", "webviewProtocol.d.ts"),
    read("src", "webview-messages.d.ts"),
  ].join("\n");
  const controls = read("src", "webview", "profileControls.ts");
  const text = read("src", "webview", "uiText.ts");
  const css = readChatCss();
  assert.match(html, /id="providerPicker"[\s\S]*<button id="localRuntimeAction"[^>]*disabled[^>]*>&#9654;<\/button>[\s\S]*id="modelPicker"/);
  assert.match(css, /\.composer-runtime-action\[data-action="stop"\]:not\(:disabled\)/);
  assert.match(main, /runtimeAction: localRuntimeAction/);
  assert.doesNotMatch(renderer, /LOCAL_RUNTIME_START_VALUE|__kaizen_start_local_runtime__/);
  assert.match(renderer, /this\.post\(\{ type: "localRuntimeAction", action: runtime\.action, platform: runtime\.platform \}\)/);
  assert.match(protocol, /interface WvLocalRuntimeAction[\s\S]*action: "start" \| "stop"[\s\S]*platform: ComposerRuntimePlatform/);
  assert.match(protocol, /\| WvLocalRuntimeAction/);
  assert.match(text, /start: \(label: string\): string => `Start \$\{label\} runtime…`/);
  assert.match(controls, /platform\.id === "openai_compatible" \? uiText\.provider\.llamaCpp : platform\.label/);
  assert.match(text, /llamaCpp: "llama\.cpp"/);
  assert.match(text, /runtimeNotRunningTitle: "Runtime not running\. Use the Play button beside Service or Fleet & Engines\."/);
  assert.match(main, /openai_compatible: "llama\.cpp"/);
  assert.doesNotMatch(main, /openai_compatible: "OpenAI-compatible"/);
});

test("thread rating actions and history filters are explicit accessible controls", () => {
  const html = read("media", "webview", "chat.html");
  const css = readChatCss();
  const main = webviewSource();
  assert.match(html, /id="threadRating"[^>]*aria-labelledby="threadRatingLabel"[\s\S]*id="threadRatingPoor"[^>]*aria-pressed="false"[\s\S]*id="threadRatingAcceptable"[^>]*aria-pressed="false"[\s\S]*id="threadRatingExcellent"[^>]*aria-pressed="false"[\s\S]*id="threadRatingClear"/);
  assert.match(html, /id="threadRatingStatus"[^>]*role="status"[^>]*aria-live="polite"/);
  assert.match(html, /id="historyRatingFilterLabel"[\s\S]*id="historyRatingAll"[^>]*aria-pressed="true"[\s\S]*id="historyRatingUnrated"[\s\S]*id="historyRatingPoor"[\s\S]*id="historyRatingAcceptable"[\s\S]*id="historyRatingExcellent"/);
  assert.match(html, /id="historyErrorFilterLabel"[\s\S]*id="historyErrorsAll"[^>]*aria-pressed="true"[\s\S]*id="historyErrorsOnly"[^>]*aria-pressed="false"/);
  assert.match(main, /this\.post\(\{ type: "threadRating", rating \}\)/);
  assert.match(main, /historyMatches\(entry, this\.historyRating, this\.historyErrorsOnly\)/);
  assert.match(css, /\.thread-rating-actions button\[aria-pressed="true"\]/);
  assert.match(css, /\.history-filter-options button\[aria-pressed="true"\]/);
});

test("history and active prune controls delegate one native confirmation and retain full session identity", () => {
  const html = read("media", "webview", "chat.html");
  const main = webviewSource();
  const css = readChatCss();
  const uiText = read("src", "webview", "uiText.ts");
  assert.match(html, /id="pruneConversation"[^>]*class="menu-button danger"[^>]*disabled/);
  assert.doesNotMatch(main, /window\.confirm|pruneConfirmation/, "the host owns the one native confirmation modal");
  assert.match(main, /type: "pruneConversation", sessionId: conversation\.sessionId/);
  assert.match(main, /type: "pruneConversation", sessionId: entry\.sessionId/);
  assert.match(css, /\.history-thread-id\s*\{[^}]*flex:\s*0 1 33\.333%[^}]*max-width:\s*33\.333%/);
  assert.match(uiText, /Permanently delete all related Kaizen database data/i);
});

test("historyModelLabel derives a compact label and the caller preserves the full id via title authority", () => {
  // Path segment after the last "/", trailing -GGUF stripped, ":<quant>" suffix stripped.
  assert.equal(historyModelLabel("hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M"), "Qwen3.5-9B");
  assert.equal(historyModelLabel("hf.co/unsloth/Qwen3.5-9B-GGUF"), "Qwen3.5-9B");
  assert.equal(historyModelLabel("Qwen3.5-9B:Q4_K_M"), "Qwen3.5-9B");
  // Plain ids without a path or recognized suffix pass through unchanged.
  assert.equal(historyModelLabel("claude-opus-4-8"), "claude-opus-4-8");
  assert.equal(historyModelLabel("model-new.gguf"), "model-new.gguf");
  // Provider join uses " - " for display; the untruncated provider+model rides the title authority.
  const attribution = historyAttribution({ engine: "local_llm", provider: "ollama", model: "hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M" });
  assert.equal(attribution.display, "Ollama - Qwen3.5-9B");
  assert.equal(attribution.authority, "ollama hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M");
});

test("history rating and error filters remain independent", () => {
  const base = { sessionId: "s", threadId: "s", agentRunId: "r", controller: "driven" as const, title: "t", state: "idle" as const, resumable: false, readOnly: false };
  const excellentError = { ...base, threadRating: "excellent" as const, hasErrors: true };
  const unratedClean = { ...base, sessionId: "u", threadId: "u", hasErrors: false };
  assert.equal(historyMatches(excellentError, "excellent", false), true);
  assert.equal(historyMatches(excellentError, "unrated", false), false);
  assert.equal(historyMatches(excellentError, "excellent", true), true);
  assert.equal(historyMatches(unratedClean, "unrated", false), true);
  assert.equal(historyMatches(unratedClean, "all", true), false);
});
