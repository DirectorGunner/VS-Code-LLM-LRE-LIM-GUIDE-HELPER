/** Configuration validation, SDK startup, and capability probes. */
import {
  CAPABILITY_PROBE_FEATURES,
  CAPABILITY_PROBE_VERSION,
  MAX_DELTA_BYTES,
  MAX_EFFORT_LENGTH,
  MCP_TOOL_NAMES,
  ProtocolFailure,
  SDK_TOOL_NAMES,
  SDK_VERSION,
  TOOL_NAMES,
  TOOL_SCHEMA_CONTRACT,
  WORKFLOW_TOOL_NAME,
  assertPlainDirectory,
  assertDisabledSurface,
  canonicalJson,
  capabilityProbeDigest,
  controlledToolSchemasPass,
  createHash,
  createKaizenTools,
  createSdkMcpServer,
  ensurePlainChildDirectory,
  extractTextDelta,
  idValue,
  integerValue,
  objectValue,
  processToolSchemaPass,
  protocolFailure,
  randomUUID,
  readReference,
  referenceValue,
  rootsFromEnvironment,
  sanitizeCatalog,
  sdkEnvironment,
  splitUtf8,
  stageDiffSnapshot,
  startSdkQuery,
  stringValue,
  workflowInput,
  type CapabilityProbeFeature,
  type JsonObject,
  type LocalReference,
  type ModelEntry,
  type Query,
  type RequestFrame,
} from "./worker-support.js";

import { WorkerBase } from "./worker-base.js";

export abstract class WorkerInitialization extends WorkerBase {
  protected async initialize(request: RequestFrame): Promise<void> {
    if (this.queryHandle) {
      this.requireSession(request);
      if (Object.keys(request.body).length !== 1) {
        throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "refresh.body");
      }
      this.consumeControlRequest(request.body.journal_id, "supportedModels");
      const reportedModels = await this.queryHandle.supportedModels();
      const controlJournalId = await this.commitInbound(
        { operation: "supportedModels", models: reportedModels },
        "control_result",
        undefined,
        `ctl-${request.id}`,
      );
      const models = sanitizeCatalog(reportedModels);
      const selectedModelEfforts = this.assertProfile(models);
      this.selectedModelEfforts = selectedModelEfforts;
      const body = { ...this.initializedBody(models), control_journal_id: controlJournalId };
      this.respond(request, true, body);
      this.event("initialized", body);
      return;
    }
    if (!request.session_id) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "session_id");
    if (this.sessionId && this.sessionId !== request.session_id) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "session_id");
    this.sessionId = request.session_id;
    if (Object.keys(request.body).length !== 2 || request.body.journal_id === undefined) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "initialize.body");
    }
    const controlJournals = objectValue(request.body.control_journal_ids, "initialize.control_journal_ids");
    if (Object.keys(controlJournals).length !== 2) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "initialize.control_journal_ids");
    }
    const configuration = this.consumeJournalObject(request.body.journal_id);
    if (configuration.auth_mode !== "subscription") {
      throw new ProtocolFailure("DENIED_AUTH_MODE_MISMATCH", "auth_mode");
    }
    const catalogProbe = configuration.catalog_probe === true;
    const hasModel = configuration.model !== undefined;
    const hasEffort = configuration.reasoning_effort !== undefined;
    if (hasEffort && !hasModel) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "profile");
    if (!hasModel && !catalogProbe) throw new ProtocolFailure("DENIED_MODEL_REQUIRED", "model");
    if (hasModel) {
      this.selectedModel = stringValue(configuration.model, "model", 256);
    }
    if (hasEffort) {
      const effort = configuration.reasoning_effort;
      if (typeof effort !== "string" || effort.length < 1 || effort.length > MAX_EFFORT_LENGTH
          || effort !== effort.trim()) {
        throw new ProtocolFailure("DENIED_EFFORT_UNSUPPORTED", "reasoning_effort");
      }
      this.selectedEffort = effort;
    }
    this.maxTurns = integerValue(configuration.max_turns ?? 8, "max_turns", catalogProbe ? 0 : 1, 32);
    if (!new Set(["plan", "ask", "agent", "full"]).has(String(configuration.permission_mode))) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "permission_mode");
    }
    const sdk = objectValue(configuration.sdk, "sdk");
    if (sdk.permission_mode !== "dontAsk" || sdk.persist_session !== false) {
      throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "sdk.session_settings");
    }
    const settings = objectValue(sdk.settings, "sdk.settings");
    if (settings.enableWorkflows !== true || settings.workflowKeywordTriggerEnabled !== false) {
      throw new ProtocolFailure("DENIED_WORKFLOW_UNAVAILABLE", "sdk.settings");
    }
    if (!Array.isArray(sdk.setting_sources) || sdk.setting_sources.length !== 0
        || !Array.isArray(sdk.builtin_tools) || sdk.builtin_tools.length !== 1 || sdk.builtin_tools[0] !== WORKFLOW_TOOL_NAME
        || !Array.isArray(sdk.kaizen_tools) || sdk.kaizen_tools.length !== TOOL_NAMES.length
        || sdk.kaizen_tools.some((name, index) => name !== TOOL_NAMES[index])) {
      throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "sdk.tools");
    }
    const systemPrompt = stringValue(sdk.system_prompt, "sdk.system_prompt", 65_536);
    const schemaRevision = createHash("sha256").update(canonicalJson(TOOL_SCHEMA_CONTRACT), "utf8").digest("hex");
    if (canonicalJson(configuration.tool_schema_contract) !== canonicalJson(TOOL_SCHEMA_CONTRACT)
        || configuration.tool_schema_revision !== schemaRevision) {
      throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "tool_schema_contract");
    }
    this.roots = rootsFromEnvironment();
    const [, runtimeReal] = await Promise.all([
      assertPlainDirectory(this.roots.workspace, "workspace_root"),
      assertPlainDirectory(this.roots.runtime, "runtime_root"),
      assertPlainDirectory(this.roots.cache, "cache_root"),
    ]);
    await Promise.all([
      ensurePlainChildDirectory(this.roots.runtime, runtimeReal, "temp", "runtime.temp"),
      ensurePlainChildDirectory(this.roots.runtime, runtimeReal, "outbox", "outbox"),
    ]);
    const mcp = createSdkMcpServer({
      name: "kaizen",
      version: "1.0.0",
      tools: createKaizenTools(this.invokeTool.bind(this)),
    });
    this.initMessagePromise = new Promise<JsonObject>((resolveInit, rejectInit) => {
      this.initMessageResolve = resolveInit;
      this.initMessageReject = rejectInit;
    });
    this.queryHandle = startSdkQuery(this.input, {
        abortController: new AbortController(),
        additionalDirectories: [],
        agents: {},
        allowedTools: [...MCP_TOOL_NAMES, WORKFLOW_TOOL_NAME],
        betas: [],
        /** Journal and mediate every SDK permission request, denying malformed, unsupported, or recursive Workflow calls. */
        canUseTool: async (toolName, input, options) => {
          const journalId = await this.commitInbound(
            { callback: "canUseTool", tool_name: toolName, tool_input: input, options },
            "callback_input",
            this.activeTurnId,
            `cb-${randomUUID()}`,
          );
          let callId = `tool-${randomUUID()}`;
          let cleanInput: JsonObject = {};
          let callbackOptions: JsonObject | undefined;
          let forcedCode: string | undefined;
          try {
            callbackOptions = objectValue(options, "canUseTool.options");
            callId = idValue(callbackOptions.toolUseID, "canUseTool.toolUseID");
            cleanInput = objectValue(input, "tool.input");
          } catch {
            forcedCode = "DENIED_WORKER_PROTOCOL";
          }
          const cleanName = typeof toolName === "string" && toolName.length <= 256 ? toolName : "UNKNOWN_CALLBACK_TOOL";
          if (!forcedCode && !SDK_TOOL_NAMES.has(cleanName)) forcedCode = "DENIED_TOOL_UNSUPPORTED";
          else if (!forcedCode && cleanName === WORKFLOW_TOOL_NAME) {
            try {
              cleanInput = workflowInput(cleanInput);
            } catch (error) {
              forcedCode = protocolFailure(error, "DENIED_WORKFLOW_UNAVAILABLE", "workflow.input").code;
            }
          }
          if (!forcedCode && this.activeTurnId) {
            forcedCode = this.workflowRelaunch.gate(
              this.activeTurnId,
              cleanName,
              callId,
              cleanInput,
              callbackOptions?.agentID,
            );
          }
          if (cleanName === WORKFLOW_TOOL_NAME && (!callbackOptions || callbackOptions.agentID !== undefined)) {
            forcedCode ??= "DENIED_WORKFLOW_RECURSIVE";
            this.noteNestedWorkflowMediation(callbackOptions?.agentID, cleanName, cleanInput, false);
          }
          const outcome = await this.requestToolResolution(
            cleanName,
            cleanInput,
            "can_use_tool",
            callId,
            journalId,
            forcedCode,
          );
          const allowed = !forcedCode && outcome.ok && outcome.body.status === "OK" && outcome.body.decision === "allow";
          if (cleanName !== WORKFLOW_TOOL_NAME) this.noteNestedWorkflowMediation(callbackOptions?.agentID, cleanName, cleanInput, allowed);
          if (!allowed) return { behavior: "deny" as const, message: String(outcome.body.code ?? forcedCode ?? "DENIED_TOOL_UNSUPPORTED"), interrupt: false, toolUseID: callId };
          if (cleanName === WORKFLOW_TOOL_NAME) this.noteWorkflowLaunch(cleanName, callId, cleanInput, "can_use_tool");
          return { behavior: "allow" as const, updatedInput: cleanInput, toolUseID: callId };
        },
        cwd: this.roots.workspace,
        ...(this.selectedEffort ? { effort: this.selectedEffort } : {}),
        enableFileCheckpointing: false,
        env: sdkEnvironment(this.roots),
        hooks: {
          PreCompact: [{
            hooks: [async (input) => {
              const journalId = await this.commitInbound(
                input,
                "callback_input",
                this.activeTurnId,
                `compact-${randomUUID()}`,
              );
              let forcedCode: string | undefined;
              try {
                const callback = objectValue(input, "PreCompact");
                if (callback.hook_event_name !== "PreCompact"
                    || (callback.trigger !== "manual" && callback.trigger !== "auto")
                    || (callback.custom_instructions !== null && typeof callback.custom_instructions !== "string")) {
                  forcedCode = "DENIED_WORKER_PROTOCOL";
                }
              } catch {
                forcedCode = "DENIED_WORKER_PROTOCOL";
              }
              const callId = `compact-${randomUUID()}`;
              const resolution = new Promise<JsonObject>((resolveCompaction, rejectCompaction) => {
                this.pendingCompactions.set(callId, { resolve: resolveCompaction, reject: rejectCompaction });
              });
              this.event("compaction.event", {
                phase: "pre_compact", call_id: callId, journal_id: journalId,
                ...(forcedCode ? { forced_code: forcedCode } : {}),
              }, this.activeTurnId);
              try {
                return await resolution;
              } finally {
                this.pendingCompactions.delete(callId);
              }
            }],
          }],
          PreToolUse: [{
            hooks: [async (input) => {
              const journalId = await this.commitInbound(
                input,
                "callback_input",
                this.activeTurnId,
                `cb-${randomUUID()}`,
              );
              let callback: JsonObject | undefined;
              let toolName = "UNKNOWN_CALLBACK_TOOL";
              let callId = `tool-${randomUUID()}`;
              let cleanInput: JsonObject = {};
              let forcedCode: string | undefined;
              try {
                callback = objectValue(input, "PreToolUse");
                toolName = stringValue(callback.tool_name, "PreToolUse.tool_name", 256);
                callId = idValue(callback.tool_use_id, "PreToolUse.tool_use_id");
                cleanInput = objectValue(callback.tool_input, "tool.input");
              } catch {
                forcedCode = "DENIED_WORKER_PROTOCOL";
              }
              if (!forcedCode && !SDK_TOOL_NAMES.has(toolName)) forcedCode = "DENIED_TOOL_UNSUPPORTED";
          else if (!forcedCode && toolName === WORKFLOW_TOOL_NAME) {
            try {
              cleanInput = workflowInput(cleanInput);
            } catch (error) {
              forcedCode = protocolFailure(error, "DENIED_WORKFLOW_UNAVAILABLE", "workflow.input").code;
            }
          }
          if (!forcedCode && this.activeTurnId) {
            forcedCode = this.workflowRelaunch.gate(
              this.activeTurnId,
              toolName,
              callId,
              cleanInput,
              callback?.agent_id,
            );
          }
              if (toolName === WORKFLOW_TOOL_NAME && (!callback || callback.agent_id !== undefined)) {
                forcedCode ??= "DENIED_WORKFLOW_RECURSIVE";
                this.noteNestedWorkflowMediation(callback?.agent_id, toolName, cleanInput, false);
              }
              const outcome = await this.requestToolResolution(
                toolName,
                cleanInput,
                "pre_tool_use",
                callId,
                journalId,
                forcedCode,
              );
              const allowed = !forcedCode && outcome.ok && outcome.body.status === "OK" && outcome.body.decision === "allow";
              const reason = allowed ? "Kaizen ToolGateway" : String(outcome.body.code ?? forcedCode ?? "DENIED_TOOL_UNSUPPORTED");
              if (toolName === WORKFLOW_TOOL_NAME) {
                if (allowed) this.noteWorkflowLaunch(toolName, callId, cleanInput, "pre_tool_use");
              } else {
                this.noteNestedWorkflowMediation(callback?.agent_id, toolName, cleanInput, allowed);
              }
              return {
                hookSpecificOutput: {
                  hookEventName: "PreToolUse" as const,
                  permissionDecision: allowed ? "allow" as const : "deny" as const,
                  permissionDecisionReason: reason,
                },
              };
            }],
          }],
        },
        maxTurns: this.maxTurns,
        mcpServers: { kaizen: mcp },
        ...(this.selectedModel ? { model: this.selectedModel } : {}),
        permissionMode: "dontAsk",
        plugins: [],
        promptSuggestions: false,
        settingSources: [],
        settings: { enableWorkflows: true, workflowKeywordTriggerEnabled: false },
        skills: [],
        strictMcpConfig: true,
        systemPrompt,
        tools: [WORKFLOW_TOOL_NAME],
    });
    void this.consumeMessages().catch((error: unknown) => this.fail(error));
    let timeoutHandle: NodeJS.Timeout;
    const timeout = new Promise<never>((_, rejectTimeout) => {
      timeoutHandle = setTimeout(
        () => rejectTimeout(new ProtocolFailure("DENIED_SDK_UNAVAILABLE", "initialize_timeout")), 120_000);
      timeoutHandle.unref();
    });
    let control: Awaited<ReturnType<Query["initializationResult"]>>;
    let initMessage: JsonObject;
    try {
      [control, initMessage] = await Promise.all([
        Promise.race([
          Promise.resolve().then(() => {
            this.consumeControlRequest(controlJournals.initialization_result, "initializationResult");
            return this.queryHandle!.initializationResult();
          }),
          timeout,
        ]),
        Promise.race([this.initMessagePromise, timeout]),
      ]);
    } finally {
      clearTimeout(timeoutHandle!);
    }
    const controlJournalId = await this.commitInbound(
      { operation: "initializationResult", result: control },
      "control_result",
      undefined,
      `ctl-${request.id}`,
    );
    this.assertAccount(control.account);
    const controlSurface = control as unknown as JsonObject;
    for (const field of ["agents", "skills", "plugins"] as const) {
      assertDisabledSurface(controlSurface[field], `reported_${field}`);
    }
    const mcpControlJournalId = await this.assertInitSurface(initMessage, controlJournals.mcp_server_status);
    const models = sanitizeCatalog(control.models);
    const selectedModelEfforts = this.assertProfile(models);
    this.selectedModelEfforts = selectedModelEfforts;
    const body = { ...this.initializedBody(models), control_journal_id: controlJournalId,
      mcp_control_journal_id: mcpControlJournalId };
    this.respond(request, true, body);
    this.event("initialized", body);
  }

  /** Project normalized readiness while keeping Workflow dark until independent live proof succeeds. */
  protected initializedBody(models: ModelEntry[]): JsonObject {
    return {
      status: "ready",
      auth_mode: "subscription",
      auth_source: "oauth",
      runtime_version: SDK_VERSION,
      tools: [...TOOL_NAMES],
      builtin_tools: this.workflowReported ? [WORKFLOW_TOOL_NAME] : [],
      workflow_configured: true,
      workflows: false,
      workflow_unavailable_code: this.workflowReported
        ? "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED"
        : "DENIED_WORKFLOW_TOOL_UNAVAILABLE",
      compaction: { pre_compact_hook: true, compact_boundary: true, authority: `pinned-sdk-${SDK_VERSION}` },
      models,
      ...(this.selectedModel ? { selected_model: this.selectedModel } : {}),
      ...(this.selectedEffort ? { reasoning_effort: this.selectedEffort } : {}),
      max_turns: this.maxTurns!,
    };
  }

  /** Emit challenge-bound self-attestation for a supported worker enforcement capability. */
  protected async probeCapability(request: RequestFrame): Promise<void> {
    this.requireSession(request);
    if (!this.queryHandle || !this.roots || this.activeTurnId) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "capability.state");
    }
    const featureValue = stringValue(request.body.feature, "capability.feature", 64);
    if (!(CAPABILITY_PROBE_FEATURES as readonly string[]).includes(featureValue)) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "capability.feature");
    }
    const feature = featureValue as CapabilityProbeFeature;
    const challenge = idValue(request.body.challenge, "capability.challenge");
    const expectedKeys = new Set(["feature", "challenge"]);
    if (feature === "image_attachments") {
      expectedKeys.add("prompt");
      expectedKeys.add("image_ref");
    } else if (feature === "governed_context") {
      expectedKeys.add("prompt");
      expectedKeys.add("context");
    }
    if (Object.keys(request.body).length !== expectedKeys.size
        || Object.keys(request.body).some((key) => !expectedKeys.has(key))) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "capability.body");
    }

    let artifactRef: LocalReference | undefined;
    if (feature === "streaming") {
      const sample = `KAIZEN_CAPABILITY_STREAM:${challenge}:` + "\u20ac".repeat(12_000);
      const extracted = extractTextDelta({
        type: "stream_event",
        event: { type: "content_block_delta", delta: { type: "text_delta", text: sample } },
      });
      const fragments = extracted ? splitUtf8(extracted, MAX_DELTA_BYTES) : [];
      if (fragments.length < 2 || fragments.join("") !== sample
          || fragments.some((item) => Buffer.byteLength(item, "utf8") > MAX_DELTA_BYTES)) {
        throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "capability.streaming");
      }
    } else if (feature === "image_attachments") {
      const message = await this.buildMessage({ prompt: request.body.prompt, images: [request.body.image_ref] });
      const envelope = objectValue(message.message, "capability.image.message");
      if (!Array.isArray(envelope.content) || envelope.content.length !== 2) {
        throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "capability.image.content");
      }
      const image = objectValue(envelope.content[1], "capability.image.block");
      const source = objectValue(image.source, "capability.image.source");
      const requested = referenceValue(request.body.image_ref);
      if (image.type !== "image" || source.type !== "base64" || source.media_type !== requested.media_type
          || typeof source.data !== "string"
          || createHash("sha256").update(Buffer.from(source.data, "base64")).digest("hex") !== requested.sha256) {
        throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "capability.image.block");
      }
    } else if (feature === "governed_context") {
      const message = await this.buildMessage({
        prompt: request.body.prompt, contexts: [request.body.context],
      });
      const envelope = objectValue(message.message, "capability.context.message");
      const expected = "KAIZEN_CAPABILITY_PROBE_PROMPT\n\n<kaizen_context index=\"1\">\nKAIZEN_CAPABILITY_CONTEXT\n</kaizen_context>";
      if (envelope.content !== expected) {
        throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "capability.context.content");
      }
    } else if (feature === "diff_snapshots") {
      const content = `KAIZEN_CAPABILITY_DIFF:${challenge}`;
      artifactRef = await stageDiffSnapshot(content, this.roots.runtime);
      const verified = await readReference(artifactRef, this.roots, 1024, "utf-8");
      if (verified.content.toString("utf8") !== content) {
        throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "capability.diff_snapshots");
      }
    } else if (feature === "controlled_tools") {
      const definitions = createKaizenTools(this.invokeTool.bind(this)) as unknown[];
      const names = definitions.map((item, index) => objectValue(item, `capability.tools[${index}]`).name);
      if (definitions.length !== TOOL_NAMES.length || names.some((name, index) => name !== TOOL_NAMES[index])
          || !controlledToolSchemasPass()) {
        throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "capability.controlled_tools");
      }
    } else if (feature === "process_execution") {
      if (!processToolSchemaPass()) {
        throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "capability.process_execution");
      }
    }
    const proof = {
      probe_version: CAPABILITY_PROBE_VERSION,
      feature,
      challenge,
      status: "proven",
      evidence_sha256: capabilityProbeDigest(feature, challenge),
      ...(artifactRef ? { artifact_ref: artifactRef } : {}),
    };
    const controlJournalId = await this.commitInbound(
      { operation: "capability.probe", result: proof },
      "control_result",
      undefined,
      `ctl-${request.id}`,
    );
    this.respond(request, true, { ...proof, control_journal_id: controlJournalId });
  }
}
