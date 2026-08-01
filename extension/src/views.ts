/**
 * The three tree views (v8 M8, plan §D): Approvals queue, Sessions & timelines, Fleet & engines.
 * Renderers only — every fact comes from the shared Store the poll loop fills (daemon status over
 * loopback + R0/C5 reads); the providers hold no authoritative state.
 */

import * as vscode from "vscode";
import { Bindings, isReadOnly, laneItems, RuntimeRunState, sessionTreePresentation, SessionInfo } from "./state";
import { LoopbackResponse } from "./protocol";
import { LOCAL_RUNTIME_UI, LocalRuntimeCatalog, LocalRuntimePlatform, runtimeProfileDescription } from "./localRuntimeProfiles";
import { UI_TEXT } from "./uiText";
import { readVectorPlane, vectorPlaneSummary } from "./vectorPlane";

/** Poll-owned state: status is loopback, digest is R0, timelines are C5, and providers read only. */
export interface Store {
  status: LoopbackResponse | null; // null = daemon unreachable
  digest: Record<string, any> | null; // R0
  timelines: Map<string, Record<string, any>>; // bound sessionId -> C5 result
  bindings: Bindings;
  newEvents: Map<string, number>;
  runtimeCatalog: LocalRuntimeCatalog;
  // UIX-021 (fix F2/F4): truthful per-platform runtime row state derived during sync — "owned" (a live
  // visible Kaizen terminal owns the process; Stop is offered), "external" (the configured endpoint answers
  // but no owned terminal exists; used, never managed or stopped), or false (stopped).
  runtimeRunning: Partial<Record<LocalRuntimePlatform, RuntimeRunState>>;
}

/** Build a tree item from optional display, identity, and command properties. */
function item(
  label: string,
  opts: {
    description?: string;
    context?: string;
    icon?: string;
    collapsible?: vscode.TreeItemCollapsibleState;
    tooltip?: string;
    id?: string;
    command?: vscode.Command;
  } = {},
): vscode.TreeItem {
  const it = new vscode.TreeItem(label, opts.collapsible ?? vscode.TreeItemCollapsibleState.None);
  if (opts.description) it.description = opts.description;
  if (opts.context) it.contextValue = opts.context;
  if (opts.icon) it.iconPath = new vscode.ThemeIcon(opts.icon);
  if (opts.tooltip) it.tooltip = opts.tooltip;
  if (opts.id) it.id = opts.id;
  if (opts.command) it.command = opts.command;
  return it;
}

/** Shared read-only store and refresh emitter for pre-built tree items. */
abstract class BaseProvider implements vscode.TreeDataProvider<vscode.TreeItem> {
  protected readonly emitter = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.emitter.event;
  constructor(protected store: Store) {}
  refresh(): void {
    this.emitter.fire();
  }
  getTreeItem(e: vscode.TreeItem): vscode.TreeItem {
    return e;
  }
  abstract getChildren(e?: vscode.TreeItem): vscode.TreeItem[];
}

/** Open C4 approvals from every bound session's timeline (actionable) + R0's runs-awaiting list. */
export class ApprovalsProvider extends BaseProvider {
  /** Return approval roots; approval items have no children. */
  getChildren(parent?: vscode.TreeItem): vscode.TreeItem[] {
    if (parent) return [];
    const out: vscode.TreeItem[] = [];
    for (const [sessionId, timeline] of this.store.timelines) {
      for (const a of (timeline.approvals as any[]) ?? []) {
        if (a.state !== "open") continue;
        const it = item(a.summary || a.id, {
          description: `${a.request_type ?? "approval"} · ${sessionId}`,
          context: "approval",
          icon: "question",
          id: `approval:${a.id}`,
          tooltip: `approval_id: ${a.id}`,
        });
        (it as any).approvalId = a.id;
        out.push(it);
      }
    }
    for (const r of (this.store.digest?.waiting_approvals as any[]) ?? []) {
      out.push(
        item(r.id, {
          description: `run awaiting ${r.unresolved_approvals} approval(s) — bind its session for actions`,
          icon: "watch",
        }),
      );
    }
    return out.length ? out : [item("No approvals waiting", { icon: "check-all" })];
  }
}

/** Bound session panes (owned vs read-only) with their C5 timelines, plus R0's active runs. */
export class SessionsProvider extends BaseProvider {
  /** Dispatch roots, active-run leaves, or one bound session timeline. */
  getChildren(parent?: vscode.TreeItem): vscode.TreeItem[] {
    if (!parent) {
      const roots: vscode.TreeItem[] = [];
      for (const sessionId of this.store.bindings.sessions) {
        const timeline = this.store.timelines.get(sessionId);
        const session = (timeline?.session ?? { id: sessionId }) as SessionInfo;
        const readonly = isReadOnly(session, (this.store.status?.node_id as string | null) ?? null);
        const fresh = this.store.newEvents.get(sessionId) ?? 0;
        const parts = [session.state ?? "", readonly ? "read-only" : "owned", fresh ? `+${fresh} new` : ""];
        const presentation = sessionTreePresentation(sessionId, session);
        const it = item(presentation.label, {
          description: parts.filter(Boolean).join(" · "),
          context: readonly ? "session-readonly" : "session-owned",
          icon: readonly ? "lock" : "comment-discussion",
          collapsible: vscode.TreeItemCollapsibleState.Expanded,
          id: `session:${sessionId}`,
          tooltip: presentation.tooltip,
          command: { command: "kaizen.copySessionId", title: presentation.copyTitle, arguments: [presentation.copyId] },
        });
        (it as any).sessionId = sessionId;
        roots.push(it);
      }
      const runs = (this.store.digest?.active_agent_runs as any[]) ?? [];
      if (runs.length) {
        roots.push(item("Active runs", { icon: "pulse", collapsible: vscode.TreeItemCollapsibleState.Collapsed, id: "runs" }));
      }
      // Empty -> [] so the package.json viewsWelcome (with its Open Chat button) renders instead of a
      // dead placeholder row.
      return roots;
    }
    if (parent.id === "runs") {
      return ((this.store.digest?.active_agent_runs as any[]) ?? []).map((r) =>
        item(r.id, {
          description: `${r.agent_type} · ${r.open_children} child(ren) · ${r.unresolved_approvals} approval(s)`,
          icon: "play",
          id: `run:${r.id}`,
        }),
      );
    }
    const sessionId = (parent as any).sessionId as string | undefined;
    const timeline = sessionId ? this.store.timelines.get(sessionId) : undefined;
    if (!timeline) return [];
    const entries = [
      ...((timeline.instructions as any[]) ?? []).map((e) => ({ at: e.created_at, icon: "comment", label: e.instruction ?? e.summary, desc: "instruction" })),
      ...((timeline.goals as any[]) ?? []).map((e) => ({ at: e.created_at, icon: "milestone", label: e.title ?? e.summary, desc: `goal · ${e.state}` })),
      ...((timeline.approvals as any[]) ?? []).map((e) => ({ at: e.created_at, icon: "question", label: e.summary ?? e.id, desc: `approval · ${e.state}` })),
    ].sort((a, b) => String(a.at ?? "").localeCompare(String(b.at ?? "")));
    return entries.map((e, index) => item(String(e.label ?? "(no summary)"), {
      description: e.desc,
      icon: e.icon,
      id: `timeline:${sessionId}:${e.at ?? "undated"}:${index}`,
    }));
  }
}

/** Daemon liveness, dynamic engine lanes (absent reserved lane greyed), fleet digest + metrics. */
export class FleetProvider extends BaseProvider {
  /** Dispatch fleet roots and their current daemon, engine, or metrics leaves. */
  getChildren(parent?: vscode.TreeItem): vscode.TreeItem[] {
    if (!parent) {
      return [
        item("Daemon", { icon: "server-process", collapsible: vscode.TreeItemCollapsibleState.Expanded, id: "daemon" }),
        item("Engines", { icon: "circuit-board", collapsible: vscode.TreeItemCollapsibleState.Expanded, id: "engines" }),
        item(LOCAL_RUNTIME_UI.root, {
          icon: "server-environment",
          collapsible: vscode.TreeItemCollapsibleState.Expanded,
          id: "local-runtimes",
          description: this.store.runtimeCatalog.issues.length ? `${this.store.runtimeCatalog.issues.length} rejected` : undefined,
          tooltip: "Installed, validated Ollama and llama.cpp profiles. A selected profile is used only on the next visible launch.",
        }),
        // ARC-055: the vector plane's status is visible here. The row renders the `derived_vectors`
        // block the daemon already published on its status payload — no read of its own, so a poll
        // never starts or prolongs a corpus funnel (ARC-063).
        item("Vector data", {
          icon: "database",
          collapsible: vscode.TreeItemCollapsibleState.Expanded,
          id: "vector-data",
          description: vectorPlaneSummary(readVectorPlane(this.store.status)),
          tooltip: "Health of the derived vector plane, as last evaluated by the engine's integrity scan. Reading this never starts a vector funnel.",
        }),
        item("Fleet", { icon: "globe", collapsible: vscode.TreeItemCollapsibleState.Collapsed, id: "fleet" }),
      ];
    }
    const s = this.store.status;
    if (parent.id === "vector-data") return vectorRows(readVectorPlane(s));
    if (parent.id === "daemon") {
      // D21: no live process means the daemon is OFF, a normal on-demand rest state rather than an error.
      // The first turn can start it automatically, and the fleet-daemon start action remains inline.
      if (!s)
        return [
          item("daemon off", {
            icon: "circle-outline",
            description: "fleet daemon: click to start (visible terminal)",
            tooltip: "The on-demand engine starts automatically on your first chat turn. This inline action starts the separate FLEET daemon in a terminal you own — no background service.",
            command: { command: "kaizen.startDaemon", title: "Start Fleet Daemon" },
            context: "daemon-down", // surfaces the inline ▶ fleet-start button (view/item/context menu)
          }),
        ];
      // status.owner distinguishes the silent on-demand engine from the visible fleet-terminal daemon.
      const onDemand = s.owner === "extension-silent";
      return [
        item(onDemand ? "running (on-demand)" : "running (fleet terminal)", {
          icon: "check",
          description: `pid ${s.pid} · ${s.transport}`,
          tooltip: onDemand
            ? "The silent on-demand engine is serving this workspace. It stops when the last VS Code window closes; there is no user Stop. Stop the fleet daemon separately with the inline button when it is running."
            : "Fleet daemon. Stop with the inline button (graceful shutdown: children reaped, runs finalized).",
          context: "daemon-up", // surfaces the inline ■ stop button (view/item/context menu)
        }),
        item(`node: ${s.node_id ?? "single-node (dist off)"}`, { icon: "vm" }),
      ];
    }
    if (parent.id === "engines") {
      const engines = Array.isArray(s?.engines) ? s.engines.filter((engine): engine is string => typeof engine === "string") : [];
      const lanes = laneItems(engines);
      if (!lanes.length) return [item("unknown (daemon not running)", { icon: "question" })];
      const empty = s && Array.isArray(s.engines) && engines.length === 0 ? [item("No provider engines registered", { icon: "info", description: "daemon connected" })] : [];
      return [...empty, ...lanes.map((l) =>
        item(l.engine, {
          icon: l.present ? "pass" : "circle-slash",
          description: l.present ? "registered" : "not registered — greyed out",
        }),
      )];
    }
    if (parent.id === "local-runtimes") {
      return (["ollama", "llama.cpp"] as LocalRuntimePlatform[]).map((platform) => {
        const profiles = this.store.runtimeCatalog.profiles.filter((profile) => profile.platform === platform);
        const active = this.store.runtimeCatalog.active[platform];
        const label = platform === "ollama" ? "Ollama" : "llama.cpp";
        // UIX-021 (fix F2): only an owned live terminal makes this row running (Stop offered); a reachable
        // external endpoint renders distinctly and is never described as running.
        const state = this.store.runtimeRunning[platform] ?? false;
        const running = state === "owned";
        const external = state === "external";
        const treeItem = item(label, {
          icon: running ? "debug-stop" : external ? "plug" : active ? "check" : profiles.length ? "versions" : "circle-slash",
          collapsible: profiles.length ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.None,
          description: running
            ? `${LOCAL_RUNTIME_UI.running}${active ? ` · ${runtimeProfileDescription(active)}` : ""}`
            : external
              ? UI_TEXT.localRuntime.externalDescription(label)
              : active ? runtimeProfileDescription(active) : profiles.length ? `${profiles.length} installed · select one` : LOCAL_RUNTIME_UI.noProfiles,
          context: running ? "local-runtime-running" : external ? "local-runtime-external" : active ? "local-runtime-selected" : profiles.length ? "local-runtime-available" : "local-runtime-missing",
          tooltip: running
            ? `${LOCAL_RUNTIME_UI.runningDescription(label)}. ${LOCAL_RUNTIME_UI.stopTooltip(label)}`
            : external
              ? UI_TEXT.localRuntime.externalTooltip(label)
              : active
                ? `${active.selectionId}\nEndpoint: ${active.baseUrl}\nSelected for the next launch only; this is not proof that a server is live. Expand for explicit change and start actions.`
                : profiles.length
                  ? `${profiles.length} validated installed profile(s). Expand to select a fork, version, and variant.`
                  : `No validated ${label} schema-v1 manifests were found beneath DEVROOT.`,
          id: `local-runtime:${platform}`,
        });
        (treeItem as vscode.TreeItem & { runtimePlatform?: LocalRuntimePlatform }).runtimePlatform = platform;
        return treeItem;
      });
    }
    if (parent.id?.startsWith("local-runtime:")) {
      const platform = parent.id.slice("local-runtime:".length) as LocalRuntimePlatform;
      if (platform !== "ollama" && platform !== "llama.cpp") return [];
      const profiles = this.store.runtimeCatalog.profiles.filter((profile) => profile.platform === platform);
      if (!profiles.length) return [];
      const active = this.store.runtimeCatalog.active[platform];
      const label = platform === "ollama" ? "Ollama" : "llama.cpp";
      const rows = [
        item(active ? `Selected: ${active.fork}` : "No profile selected", {
          icon: active ? "check" : "info",
          description: active ? `${active.version} · ${active.variant}` : `${profiles.length} validated profile(s) installed`,
          tooltip: active
            ? `${active.selectionId}\nFork: ${active.fork}\nVersion: ${active.version}\nTag: ${active.tag}\nVariant: ${active.variant}\nEndpoint: ${active.baseUrl}\n${LOCAL_RUNTIME_UI.selectedNextLaunch}.`
            : `Choose one of ${profiles.length} validated installed ${label} profile(s).`,
          id: `local-runtime:${platform}:selected`,
        }),
        item(active ? "Change fork, version, or variant…" : "Select fork, version, and variant…", {
          icon: "versions",
          tooltip: `Choose the exact installed ${label} profile used by the next visible launch. This does not start a process.`,
          command: { command: "kaizen.selectLocalRuntime", title: LOCAL_RUNTIME_UI.select, arguments: [platform] },
          id: `local-runtime:${platform}:select`,
        }),
      ];
      // UIX-021: an OWNED running runtime offers Stop (symmetric with Start); a stopped or external-endpoint
      // selected one offers Start — Stop is keyed to owned only because only an owned terminal can be stopped.
      const running = this.store.runtimeRunning[platform] === "owned";
      if (running) rows.push(item(LOCAL_RUNTIME_UI.stopRow, {
        icon: "debug-stop",
        description: LOCAL_RUNTIME_UI.running,
        tooltip: LOCAL_RUNTIME_UI.stopTooltip(label),
        command: { command: "kaizen.stopLocalRuntime", title: LOCAL_RUNTIME_UI.stop, arguments: [platform] },
        context: "local-runtime-stop",
        id: `local-runtime:${platform}:stop`,
      }));
      else if (active) rows.push(item("Start selected profile in visible terminal", {
        icon: "play",
        description: `${active.fork} · ${active.version} · ${active.variant}`,
        tooltip: `Start the selected ${label} profile in a terminal you can inspect and stop. Refuses to replace a process already using its configured port.`,
        command: { command: "kaizen.startLocalRuntime", title: LOCAL_RUNTIME_UI.launch, arguments: [platform] },
        id: `local-runtime:${platform}:start`,
      }));
      return rows;
    }
    const fleet = this.store.digest?.fleet as Record<string, any> | undefined;
    if (!fleet) return [item("distribution off", { icon: "circle-slash" })];
    const metrics = fleet.metrics ?? {};
    const conflicts = metrics.lease_conflicts ?? {};
    return [
      item(`nodes: ${(fleet.nodes as any[])?.length ?? 0}`, { icon: "vm", id: "fleet:nodes" }),
      item(`coordinator: ${fleet.coordinator?.holder ?? "—"}`, {
        icon: "star",
        description: fleet.coordinator?.iso ? String(fleet.coordinator.iso) : "",
        id: "fleet:coordinator",
      }),
      item(`open conflicts: ${conflicts.open_count ?? 0}`, { icon: "warning", id: "fleet:conflicts" }),
      item(`orphan reclaims: ${metrics.orphan_sweeps?.reclaimed_total ?? 0}`, { icon: "trash", id: "fleet:reclaims" }),
      item(`dispatch latency avg: ${metrics.dispatch_latency?.avg_s ?? "—"} s`, { icon: "dashboard", id: "fleet:latency" }),
    ];
  }
}

/**
 * The derived-vector plane, exactly as the engine's last integrity evaluation left it.
 *
 * An unevaluated plane says so and claims neither clean nor degraded (ARC-063) — which is the
 * ordinary case, because a funnel that has idled out is the steady state and no scan reads the plane
 * without being asked (D-05). Each failing check is named rather than merely counted; the names and
 * counts come from the report, and the scanner's row samples never leave the engine.
 *
 * A free function rather than a method: `extension.ts` holds the three providers in one array, so a
 * private member on `FleetProvider` alone would make that array's element type unassignable.
 */
function vectorRows(plane: ReturnType<typeof readVectorPlane>): vscode.TreeItem[] {
  const icon = plane.ready === false ? "error" : plane.ready === true ? "pass" : "question";
  const rows = [
    item(`state: ${plane.state.replace(/_/g, " ")}`, {
      icon,
      description: vectorPlaneSummary(plane),
      tooltip: plane.evaluated
        ? `Evaluated ${plane.evaluatedAt ?? "at an unrecorded time"}${plane.mode ? ` in ${plane.mode} mode` : ""}.`
        : "No integrity scan has read the vector plane. Run an operator-full integrity scan to evaluate it; a status read deliberately does not.",
      id: "vector-data:state",
    }),
  ];
  for (const [index, failure] of plane.failures.entries()) {
    rows.push(item(failure.invariant, {
      icon: "warning",
      description: `${failure.violations} violation${failure.violations === 1 ? "" : "s"}`,
      tooltip: `Failing derived-vector check, as of ${plane.evaluatedAt ?? "the last evaluation"}.`,
      id: `vector-data:failure:${index}`,
    }));
  }
  return rows;
}
