/**
 * Bounded logging, runtime targeting, and root projection helpers.
 *
 * This module used to bind an OS process probe for the cross-activation singleton guard: signal-0
 * liveness, an identity check that shelled out to `Get-CimInstance Win32_Process` / `ps -o args=` and
 * regex-matched `kaizen.py daemon run` against the result, and a `process.kill(pid)` that reaped what
 * that regex matched. CODEX A-05 removed all three. A command line is not an authenticated proof of
 * anything (a venv launcher pair need not even show the same one), and no pid a prior activation
 * recorded may authorize terminating a process — the engine authenticates itself through `status`
 * instead, and the only remaining force-kill is EngineSupervisor.killChild() over its own child handle.
 */

import type * as vscode from "vscode";
import type { LocalRuntimeCatalog, LocalRuntimePlatform, LocalRuntimeProfile } from "./localRuntimeProfiles";
import type * as protocol from "./protocol";
import type { RootContext } from "./rootContext";

const loggedProcessCorrelations = new Set<string>();

/** Log capability codes and process lifecycle metadata without prompt, command, output, or model bytes. */
export function logResponseMetadata(logs: Pick<vscode.OutputChannel, "appendLine">, op: string, response: protocol.LoopbackResponse): void {
  if (op === "session/capabilities" && Array.isArray(response.engines)) {
    for (const raw of response.engines) {
      if (!raw || typeof raw !== "object" || Array.isArray(raw)) continue;
      const engine = raw as Record<string, unknown>;
      const availability = engine.availability && typeof engine.availability === "object" && !Array.isArray(engine.availability) ? engine.availability as Record<string, unknown> : {};
      logs.appendLine(`capability engine=${logField(engine.id)} state=${logField(availability.state)} code=${logField(availability.code ?? "none")} drivable=${engine.drivable === true}`);
      const routes = engine.workflow_capabilities && typeof engine.workflow_capabilities === "object" && !Array.isArray(engine.workflow_capabilities) ? engine.workflow_capabilities as Record<string, unknown> : {};
      for (const [route, rawRoute] of Object.entries(routes)) {
        if (!rawRoute || typeof rawRoute !== "object" || Array.isArray(rawRoute)) continue;
        const result = rawRoute as Record<string, unknown>;
        logs.appendLine(`workflow capability engine=${logField(engine.id)} route=${logField(route)} available=${result.available === true} code=${logField(result.code ?? "none")}`);
      }
    }
  }
  if (op !== "session/events" || !Array.isArray(response.events)) return;
  for (const raw of response.events) {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) continue;
    const event = raw as Record<string, unknown>;
    if (event.event_kind !== "tool_call") continue;
    const correlation = textField(event.correlation_id);
    const run = textField(event.agent_run_id) ?? "legacy";
    if (!correlation) continue;
    const key = `${run}\0${correlation}`;
    let processOpen = false;
    if (typeof event.body === "string") {
      try {
        const body = JSON.parse(event.body) as unknown;
        processOpen = !!body && typeof body === "object" && !Array.isArray(body) && (body as Record<string, unknown>).tool === "kaizen_run_process";
      } catch { /* Malformed event bodies are handled by the reducer and are never logged. */ }
    }
    if (processOpen && loggedProcessCorrelations.size < 2_048) loggedProcessCorrelations.add(key);
    if (!processOpen && !loggedProcessCorrelations.has(key)) continue;
    logs.appendLine(`process lifecycle run=${logField(run)} sequence=${logField(event.sequence_no)} marker=${logField(event.marker)} code=${logField(event.code ?? "none")} correlation=${logField(correlation)}`);
    if (event.marker !== "open") loggedProcessCorrelations.delete(key);
  }
}

/** Normalize one bounded log field and remove control-character injection. */
export function logField(value: unknown, maximum = 128): string {
  const text = value === undefined || value === null ? "unknown" : String(value);
  return text.replace(/[\u0000-\u001f\u007f]+/g, " ").trim().slice(0, maximum) || "unknown";
}

/** Return one bounded identifier for in-memory lifecycle correlation only. */
function textField(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() && value.length <= 256 ? value.trim() : undefined;
}

/** Resolve a command argument without trusting arbitrary tree-item properties. */
export function localRuntimePlatformOf(target: unknown): LocalRuntimePlatform | undefined {
  const value = typeof target === "string" ? target : (target as { runtimePlatform?: unknown } | undefined)?.runtimePlatform;
  return value === "ollama" || value === "llama.cpp" ? value : undefined;
}

/** Return only the currently selected validated profile for a requested platform. */
export function localRuntimeProfileOf(catalog: LocalRuntimeCatalog, target: unknown): LocalRuntimeProfile | undefined {
  const platform = localRuntimePlatformOf(target);
  return platform ? catalog.active[platform] : undefined;
}

/** Project the deterministic root decision without conflating it with daemon/provider readiness. */
export function rootView(context: RootContext): import("./webviewProtocol").ConversationSnapshot["root"] {
  return {
    available: context.kaizenRoot !== null,
    source: context.source,
    ...(context.kaizenRoot ? { kaizenRoot: context.kaizenRoot } : {}),
    ...(context.workspaceRoot ? { workspaceRoot: context.workspaceRoot } : {}),
    ...(context.configurationPath ? { configurationPath: context.configurationPath } : {}),
    ...(context.reason ? { reason: context.reason } : {}),
  };
}

/** Flush panel metadata before VS Code tears down the extension host. */
