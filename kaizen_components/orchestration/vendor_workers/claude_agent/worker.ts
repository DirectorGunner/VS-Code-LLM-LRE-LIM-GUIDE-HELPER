/** Fail-closed line-delimited JSON entry point for the split Claude Agent SDK worker. */

import {
  ProtocolFailure,
  createInterface,
  validateRequest,
  type RequestFrame,
} from "./worker-support.js";
import { WorkerResults } from "./worker-results.js";

class Worker extends WorkerResults {}

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity, terminal: false });
const worker = new Worker(() => {
  lines.close();
  process.stdin.destroy();
});
let explicitlyClosed = false;
const inFlight = new Set<Promise<void>>();

try {
  for await (const line of lines) {
    if (!line.trim()) continue;
    let request: RequestFrame;
    try {
      request = validateRequest(line);
    } catch (error) {
      worker.fail(error);
      break;
    }
    const operation = worker.handle(request);
    if (["journal.put", "journal.ack", "tool.result", "compaction.result"].includes(request.op)) {
      await operation;
    } else {
      inFlight.add(operation);
      void operation.finally(() => inFlight.delete(operation));
    }
    if (request.op === "session.close") {
      explicitlyClosed = true;
      void operation.finally(() => lines.close());
    }
  }
  await Promise.allSettled([...inFlight]);
  if (!explicitlyClosed) worker.fail(new ProtocolFailure("WORKER_DIED", "stdin"));
} catch (error) {
  worker.fail(error);
}
