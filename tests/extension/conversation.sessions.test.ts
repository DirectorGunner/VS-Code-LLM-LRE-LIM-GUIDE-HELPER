import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController } from "../../extension/src/conversationController";
import { SessionIndexError } from "../../extension/src/sessionIndex";
import { DaemonUnreachable } from "../../extension/src/protocol";
import { Backend, MemoryMemento, prompts } from "./conversationControllerHelpers";

test("session-index failures preserve structured codes and classify only transport failures as daemon outages", () => {
  const controller = new ConversationController(new MemoryMemento(), new Backend().factory, prompts());
  controller.sessionIndexFailed(new SessionIndexError({ status: "DENIED", code: "DENIED_SCHEMA_DRIFT", message: "schema drift" }));
  assert.equal(controller.snapshot().banner?.code, "DENIED_SCHEMA_DRIFT");
  controller.sessionIndexFailed(new DaemonUnreachable("socket unavailable"));
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");
  controller.sessionIndexFailed(Object.assign(new Error("malformed CLI reply"), { code: "ENOENT" }));
  assert.equal(controller.snapshot().banner?.code, "SESSION_INDEX_UNAVAILABLE");
  controller.dispose();
});
