import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController } from "../../extension/src/conversationController";
import { Backend, localCapability, MemoryMemento, prompts } from "./conversationControllerHelpers";

test("capabilities canonicalize the claude_cli alias and prefer the canonical descriptor", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = {
    status: "OK",
    engines: [
      localCapability(),
      localCapability({ id: "claude_cli", label: "Legacy Claude", auth_modes: ["subscription"] }),
      localCapability({ id: "claude", label: "Claude", auth_modes: ["subscription"] }),
    ],
  };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  assert.deepEqual(controller.snapshot().capabilities.map(({ id }) => id), ["local_llm", "claude"]);
  assert.equal(controller.snapshot().capabilities.find(({ id }) => id === "claude")?.label, "Claude");
});

test("model changes replace an invalid stale effort with the selected model default or clear it", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = {
    status: "OK",
    engines: [localCapability({
      models: [
        { id: "model-a", label: "A", reasoning_efforts: ["high"], default_effort: "high" },
        { id: "model-b", label: "B", reasoning_efforts: ["low"], default_effort: "low" },
        { id: "model-c", label: "C", reasoning_efforts: [] },
      ],
      default_model: "model-a",
      default_reasoning_effort: "high",
    })],
  };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  assert.equal(controller.snapshot().selectedProfile.reasoning_effort, "high");
  await controller.handle({
    type: "profileChange",
    engine: "local_llm",
    profile: { model: "model-b", reasoning_effort: "high", permission_mode: "plan", auth_mode: "none" },
  });
  assert.equal(controller.snapshot().selectedProfile.reasoning_effort, "low");
  await controller.handle({
    type: "profileChange",
    engine: "local_llm",
    profile: { model: "model-c", reasoning_effort: "low", permission_mode: "plan", auth_mode: "none" },
  });
  assert.equal(controller.snapshot().selectedProfile.reasoning_effort, undefined);
});
