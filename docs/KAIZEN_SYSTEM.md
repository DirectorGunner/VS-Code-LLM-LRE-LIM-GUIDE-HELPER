<!-- kaizen-document
{
  "schema_version": 1,
  "kind": "rules"
}
-->

# Kaizen System

The Kaizen System is a five-layer approach to continually improving workflows for agentic coding work. Humans, Codex, Claude, local models, and multi-agent workflows can use it. Like a delicious 5-layer burrito, you’ll keep coming back for more… improvements.

A memorable mnemonic because every good and bad idea has one:

```text
SAVMI = Scope -> ( Adapt -> Verify -> Manage ) -> Improve
```

## 1. The Blueprint of this framework

Work must follow `Scope -> ( Adapt -> Verify -> Manage ) -> Improve` in nested cycles in terms of wheels within wheels; explicit human-in-the-loop user decisions must outrank model synthesis.

Nested cyclic product and service systems need at least five things to produce continual improvement:

| Layer | Purpose | Primary output |
| --- | --- | --- |
| `Scope` | Turn intent and evidence into plans | Iterative design specifications, assumptions, acceptance criteria |
| `Adapt` | Change the system through bounded work | Execution, contracts, patches, scripts, artifacts |
| `Verify` | Decide whether the result works | Go/no-go result, proof, structured findings |
| `Manage` | Keep work data usable | Records, hashes, source locks, reports, policies |
| `Improve` | Decide what to improve next | Retrospective, next cycle priorities, promoted work |

The Kaizen System separates responsibilities:

- Humans control and provide intent.
- Agents control synthesis and adaptation of human intent.
- Scripts control structure and repetitive work.
- Verification controls acceptance and confirmation of conformance to standards.
- Management controls memory, policies, additional monitoring, etc.
- Retrospective, IRL impact reviews, case studies, labs, etc. happen after managing completed work in an improvement-focused body of work.

In SAVMI, tasks run in an ordered nested cycle: define the goal, make the change, verify it, record what happened, and discover how the process can improve before continuing the cycle. Where change, verification, and management loop until the bounded tasks are completed or abandoned.

Evidence authority applies across the whole system. Evidence such as source code, specifications, official documentation, test output, logs, artifact hashes, and explicit user decisions outranks summaries, generated references, and model synthesis. Compiled references are useful operating layers, but when they conflict with evidence, return to the evidence and record the correction.

## 2. Scope

Before adaptation, `Scope` must turn current intent and evidence into a bounded iterative design specification with clear goals, explicit assumptions, and verifiable acceptance criteria.

Scope is the planning and discovery layer. It is where the system learns what matters before it tries to change anything.

Scope includes:

- evidence-based research into the current project and future design specifications;
- detailed human-in-the-loop interviews that clarify priorities and tradeoffs;
- assumptions and how they will be tested;
- boundaries for the current increment;
- acceptance criteria that can be verified;
- a compact **Iterative Design Specification**.

When the scope layer needs outside material such as specifications, PDFs, manuals, standards, web references, etc pull it through a managed ingestion path. Each external source becomes a source-locked artifact with a content hash, a provenance tier, and a recorded extraction method, so later cycles reopen consistent data instead of fetching potentially changed data without a baseline to compare against.

Improve the bounded Iterative Design Specification until it is ready to execute in the adapt cycle. For substantial work, the agent should ask enough targeted questions to remove risky ambiguity. For small work, the design specifications can be a few sentences, but it still needs clear goals and measurable ways to know whether the results worked.

Human-in-the-loop decision and approval gates prevent silent agent drift. If new evidence changes scope, risk, cost, data shape, security posture, user-facing behavior, or acceptance criteria, pause adaptation, return to the bounded scope cycle, and find the best solutions before continuing.

Future cycles are not for deferred scope questions. Anything you can ask and answer during the bounded scope process belongs in the scope layer.

## 3. Adapt

`Adapt` must execute only within the approved scope through bounded, adaptive increments.

Adapt is the change layer. It turns approved, bounded, scoped design specifications into adaptive execution. Just because our favorite Toys R Us stores didn't adapt doesn't mean you shouldn't either. Change is inevitable; be flexible enough to facilitate adaptive approaches to fulfill your scope.

Adapt explicitly deals with discovered problems, challenges, and observations; the unknowns and unknown unknowns encountered during execution of the bounded-scope work.

Adapt includes:

- an execution contract for substantial work;
- allowed and forbidden effects;
- required capabilities, tools, and secured credentials;
- output contracts and rollback notes;
- consistent workflow tracking through a ledger;
- small implementation increments;
- plan adaptive revisions when evidence changes.

The execution contract keeps agents from turning a narrow request into broad uncontrolled work. It should define what can be read, what can be written, what commands may run, what network access is allowed, what outputs must exist, and what terminal states are possible. The environment should enforce these processes deterministically so AI models can not violate execution contracts.

Capabilities need boundaries. Any tool, script, skill, agent, MCP server, or gateway should have an understandable contract for what it can read, write, call, and return; what credentials or approvals it requires; what schemas it accepts or emits; and what evidence proves it behaved correctly.

Deterministic work should move into maintainable coded scripts. Agents should not spend context remembering file naming rules, formatter commands, report paths, schema transitions, or ledger mechanics when a script can do those jobs with perfect repeatability. This saves substantial tokens over time and reduces inherent agentic drift.

A ledger system is the durable timeline of the work. It records decisions, adapted plans, commands run, artifacts changed, verification results, failures, and handoff notes so humans and agents can resume from evidence instead of parsing what happened from a chat history. Save on context window, save on tokens. The adapt layer in this framework expects a ledger system and progressive disclosure for token optimization.

## 4. Verify

`Verify` must make an evidence-based go/no-go decision, preferring deterministic evidence whenever possible; must conduct structured in-session code reviews, and judgment-based synthesis must cite evidence and produce actionable findings.

Verify is the acceptance layer. It answers the operational question:

```text
Can this work move forward: yes or no?
```

Use deterministic evidence first whenever possible:

- tests;
- linters and formatters;
- type checks;
- schema validators;
- rendered screenshots;
- command output;
- artifact hashes;
- source locks.

Use human-in-the-loop auditing or LLM synthesis when the quality question requires judgment, such as maintainability, architecture fit, boundary cleanliness, code review, or user-facing clarity. AI model synthesis-based review must still cite evidence and produce actionable findings.

Structured durability is part of acceptance. A durable record should pass a schema contract before it is written: required fields present, no invented fields, controlled vocabularies honored. The same contracts can steer a local model you control to emit valid structure at generation time, and they catch malformed records from any model at the write gate. But remember a perfectly valid record can still be wrong. Structure is a precondition for durability, not a substitute for evidence.

Verification records should include:

- go/no-go result;
- structured status;
- evidence locations;
- ordered findings;
- proposed remedies;
- severity, scope, and actionability labels;
- command metadata;
- artifact links and hashes where practical.

Useful status labels you could include:

- `VERIFIED_ACCEPTABLE`
- `ACCEPTABLE_WITH_CONCERNS`
- `NEEDS_HUMAN_DECISION`
- `STRUCTURAL_REWORK_RECOMMENDED`
- `VERIFICATION_FAILED`

## 5. Manage

`Manage` must keep durable work state in the managed data plane, using deterministic interfaces to validate writes and retrieve bounded context.

Manage is the durable operations layer. It is the part most agentic coding approaches underweight: records, policy, proof, context hygiene, data management, and retrieval.

The data-plane aspect of management improves automation efficiency. The process saves what happens, stores it in a structured method such as a database, and makes it available to later cycles through straightforward, error-free retrieval. Keep durable records targetable and context appropriately sized, around 1,000 characters when practical. Yay, more saving tokens if you can manage this!

Management has a write half and a read half, and the read half is where the value compounds. A session should start with a compact digest of current state, active policy, open pitfalls, blocking verification results, recent validated lessons, and open tasks, then pull deeper records on demand through progressive disclosure. Verification conclusions by task or severity, lessons with their full promotion lineage, score trends over time, etc. The data plane is a diary; read back at session start, it should ideally provide a complete operating picture, including data relationships through vectoring and graphing, etc.

The managed data plane should be written through deterministic commands or scripts. Agents should not invent schemas, filenames, IDs, timestamps, hashes, revision rules, or status transitions while doing the work. The write path should own validation and deny malformed records before they become durable.

A data plane should manage:

- tasks and plans;
- ledgers and reports;
- LEARNING, LEARNED, and GOTCHA records;
- verification and proof records;
- eval cases and run metadata;
- source locks and provenance;
- artifact references and hashes;
- subagent and diagnostic packets;
- ingested external evidence: source-locked documents, typed blocks, and retrieval chunks;
- activity traces and evaluation scores;
- IRL Review predictions, corrections, and observed outcomes;
- anti-pattern catalog entries;
- private policy or security context;
- future gateway or routing events.

Markdown can be a useful view, command stub, or export, but durable records should live in the managed data plane. This prevents agents from scattering important facts across chat transcripts, terminal scrollback, and scratch files.

The evidence plane turns outside material into context-appropriate, source-locked records: ingest a file or a page, lock its source with a hash and a provenance tier, split it into typed blocks, and chunk it for retrieval. Transformed evidence is derived evidence. OCR and layout extraction can be error-prone, so every record carries its extraction method, a confidence signal, and page or position anchors. Retrieval always keeps a thread back to the ingested source. A chunk that looks clean can still be missing the neighbor that changes its meaning, so chunks link to their neighbors and back to the original document.

Telemetry should always be managed. A trace is the tree of what happened in a task, such as model calls, tool calls, evidence reads, verifier runs. Over-instrumentation is its own kind of slop, so keep traces opt-in and context appropriately sized, and make the records earn their keep.

What are LEARNING and LEARNED records, you might ask? Frontier models are great at catching GOTCHAs, which is to say errors the model makes when executing tasks. But that doesn't mean that the AI model decided GOTCHA was the root cause or even valid. In this burrito, a human-in-the-loop reporting a problem with model execution is the instruction to record the potential learnable (metadata as LEARNING) situation. Yes, please pardon the fact that tensor-weight models learn nothing at this time.

When a potential model-execution issue graduates from a learning state to an evidence-proven, verified learned state, the human-in-the-loop decides whether it becomes a GOTCHA. GOTCHAs shape potential environment and codebase changes to address the verified issue with model execution. So human-in-the-loop is critical for deciding how to handle these validated, user-promoted GOTCHAs. A user may defer this decision to an orchestration AI model, but that is not advised for many reasons.

## 6. Improve

The `Improve` cycle must use verified, managed evidence to choose the next bounded improvement and feed it through the scope cycle; no improvement auto-applies or bypasses those layers.

Improve is the retrospective and next-cycle planning layer.

Improve asks:

- What failed or almost failed?
- What repeated friction appeared?
- What should become deterministic tooling?
- What should become an eval?
- What should become a quality rule?
- What should be removed because it adds complexity?
- What should enter the next Scope cycle?

LEARNING, LEARNED, and GOTCHAs are management records and potential shareable AI model behavior lessons, but the improve cycle decides how to use them.

Promotion path:

1. LEARNING: a user-reported problem or a confirmed real bug with AI model performance that autonomous triage could not resolve; suspicion, expected test failures, transient tool noise, and already fixed bugs do not enter the pipeline.
2. LEARNED: the report is validated and traceable through sufficient research and record state changed to this validated learned state. The verified record is made available to the user for review.
3. GOTCHA: A learned record approved by the user moves to a GOTCHA state. This then triggers planned improvements in the environment, scripts, evals, docs, system behavior, etc.

Promotion pays back at read time: a promoted GOTCHA carries its lineage, so a later session pulls the history and its evidence in one cheap query instead of re-deriving it.

A concept of in-real-life (IRL) impact and review belongs here. For major architecture, schema, migration, security, cost, and workflow decisions, agents can forecast likely consequences, failure modes, maintenance costs, and user friction. Those forecasts are only hypotheses and should not be the primary rubric for decision-making. But you should identify and address inherently incorrect assumptions at this step before work moves forward.

The improvement lab is how the improve cycle compounds. It borrows the good ideas from program-not-prompt frameworks without dragging in their machinery. The lab generates candidate variants of a design, a trigger, a verifier, etc., scores each against the case set, and proposes the winner with before-and-after numbers. Nothing auto-applies. A human promotes the winner. Continual improvement, within reason: bounded, grounded, and gated.

Improve does not bypass the scope and adapt cycles. It feeds the next bounded scope cycle with better priorities and stronger evidence.

Enjoy your continually improving burrito; now go make something amazing!
