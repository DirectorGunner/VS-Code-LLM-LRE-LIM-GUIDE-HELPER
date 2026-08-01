/** Exact Kaizen MCP tool schema contract and SDK callback bridge; no tool executes locally in this module. */

import { tool } from "@anthropic-ai/claude-agent-sdk";
import { z } from "zod";

import type { JsonObject } from "./protocol.js";

export type ToolCallResult = Awaited<ReturnType<Parameters<typeof tool>[3]>>;
export type ToolName = typeof TOOL_NAMES[number];
export type ToolInvoker = (name: ToolName, input: JsonObject) => Promise<ToolCallResult>;

interface RefinementContext {
  addIssue(issue: { code: "custom"; message: string }): void;
}

export const TOOL_NAMES = [
  "kaizen_read_file",
  "kaizen_list_files",
  "kaizen_search_text",
  "kaizen_run_process",
  "kaizen_propose_changes",
] as const;
export const TOOL_SCHEMA_CONTRACT = [
  {
    name: "kaizen_read_file",
    description: "Read a bounded UTF-8 workspace file range.",
    input_schema: { type: "object", additionalProperties: false, required: ["path"], properties: {
      path: { type: "string", minLength: 1, maxLength: 1024 },
      start_line: { type: "integer", minimum: 1 },
      end_line: { type: "integer", minimum: 1 },
      max_bytes: { type: "integer", minimum: 1, maximum: 262144 },
    } },
  },
  {
    name: "kaizen_list_files",
    description: "List sorted workspace-relative entries without following reparse points.",
    input_schema: { type: "object", additionalProperties: false, properties: {
      path: { type: "string", minLength: 1, maxLength: 1024, default: "." },
      glob: { type: "string", minLength: 1, maxLength: 1024 },
      max_depth: { type: "integer", minimum: 0, maximum: 8, default: 8 },
      max_entries: { type: "integer", minimum: 1, maximum: 500, default: 500 },
    } },
  },
  {
    name: "kaizen_search_text",
    description: "Search workspace text with bounded sorted results.",
    input_schema: { type: "object", additionalProperties: false, required: ["query"], properties: {
      query: { type: "string", minUtf8Bytes: 1, maxUtf8Bytes: 4096 },
      path: { type: "string", minLength: 1, maxLength: 1024, default: "." },
      mode: { type: "string", enum: ["literal", "regex"], default: "literal" },
      glob: { type: "string", minLength: 1, maxLength: 1024 },
      case_sensitive: { type: "boolean", default: false },
      max_results: { type: "integer", minimum: 1, maximum: 200, default: 200 },
    } },
  },
  {
    name: "kaizen_run_process",
    description: "Request a permission-mediated direct-argv process; effects are not exhaustively knowable.",
    input_schema: { type: "object", additionalProperties: false, required: ["executable"], properties: {
      executable: { type: "string", minUtf8Bytes: 1, maxUtf8Bytes: 4096 },
      argv: { type: "array", maxItems: 64, default: [], items: { type: "string", maxUtf8Bytes: 4096 } },
      cwd: { type: "string", minLength: 1, maxLength: 1024 },
      timeout_ms: { type: "integer", minimum: 1000, maximum: 1800000, default: 120000 },
    } },
  },
  {
    name: "kaizen_propose_changes",
    description: "Propose one whole create/modify/delete/rename request for user review; this tool never applies files.",
    input_schema: { type: "object", additionalProperties: false, required: ["changes"], properties: {
      summary: { type: "string", minLength: 1, maxLength: 256, nonWhitespace: true },
      changes: { type: "array", minItems: 1, maxItems: 64, items: {
        type: "object", additionalProperties: false, required: ["kind", "path"],
        properties: {
          kind: { type: "string", enum: ["create", "modify", "delete", "rename"] },
          path: { type: "string", minLength: 1, maxLength: 1024 },
          old_path: { type: "string", minLength: 1, maxLength: 1024 },
          content: { type: "string", maxUtf8Bytes: 8388608 },
        },
        crossFieldRules: ["create_modify_require_content", "rename_requires_old_path", "old_path_is_rename_only", "delete_forbids_content"],
      } },
    } },
  },
] as const;
export const WORKFLOW_TOOL_NAME = "Workflow";
export const MCP_TOOL_NAMES = new Set(TOOL_NAMES.map((name) => `mcp__kaizen__${name}`));
export const SDK_TOOL_NAMES = new Set([...MCP_TOOL_NAMES, WORKFLOW_TOOL_NAME]);

const MAX_TOOL_PATH_CHARS = 1_024;
const MAX_GLOB_CHARS = 1_024;
const MAX_SEARCH_QUERY_BYTES = 4_096;
const MAX_PROCESS_ARGS = 64;
const MAX_PROCESS_ARG_BYTES = 4_096;
const MAX_PROPOSAL_FILE_BYTES = 8 * 1024 * 1024;
const MAX_PROPOSAL_SUMMARY_CHARS = 256;

/** Build a bounded tool path validator shared by all file-oriented tool schemas. */
function toolPathString() {
  return z.string().min(1).max(MAX_TOOL_PATH_CHARS);
}

/** Create a UTF-8 byte ceiling predicate for one schema value. */
function utf8Limit(maximum: number): (text: string) => boolean {
  /** Test one candidate against the captured UTF-8 byte ceiling without mutating it. */
  function withinUtf8Limit(text: string): boolean {
    return Buffer.byteLength(text, "utf8") <= maximum;
  }
  return withinUtf8Limit;
}

/** Build a string schema constrained by both optional non-emptiness and encoded UTF-8 byte length. */
function utf8BoundedString(maximum: number, requireNonEmpty = false) {
  const value = requireNonEmpty ? z.string().min(1) : z.string();
  return value.refine(utf8Limit(maximum), { message: `UTF-8 value exceeds ${maximum} bytes` });
}

/** Add exact cross-field denials for whole-file create, modify, delete, and rename proposals. */
function validateChange(change: { kind: string; old_path?: string; content?: string }, context: RefinementContext): void {
  if ((change.kind === "create" || change.kind === "modify") && change.content === undefined) {
    context.addIssue({ code: "custom", message: "create/modify requires complete final content" });
  }
  if (change.kind === "rename" && change.old_path === undefined) {
    context.addIssue({ code: "custom", message: "rename requires old_path" });
  }
  if (change.kind !== "rename" && change.old_path !== undefined) {
    context.addIssue({ code: "custom", message: "old_path is rename-only" });
  }
  if (change.kind === "delete" && change.content !== undefined) {
    context.addIssue({ code: "custom", message: "delete cannot carry content" });
  }
}

/** Accept only summaries containing at least one non-whitespace character. */
function hasNonWhitespace(text: string): boolean {
  return text.trim().length > 0;
}

const readFileShape = {
  path: toolPathString(),
  start_line: z.number().int().min(1).optional(),
  end_line: z.number().int().min(1).optional(),
  max_bytes: z.number().int().min(1).max(262_144).optional(),
};
const listFilesShape = {
  path: toolPathString().default("."),
  glob: z.string().min(1).max(MAX_GLOB_CHARS).optional(),
  max_depth: z.number().int().min(0).max(8).default(8),
  max_entries: z.number().int().min(1).max(500).default(500),
};
const searchTextShape = {
  query: utf8BoundedString(MAX_SEARCH_QUERY_BYTES, true),
  path: toolPathString().default("."),
  mode: z.enum(["literal", "regex"]).default("literal"),
  glob: z.string().min(1).max(MAX_GLOB_CHARS).optional(),
  case_sensitive: z.boolean().default(false),
  max_results: z.number().int().min(1).max(200).default(200),
};
const runProcessShape = {
  executable: utf8BoundedString(MAX_PROCESS_ARG_BYTES, true),
  argv: z.array(utf8BoundedString(MAX_PROCESS_ARG_BYTES)).max(MAX_PROCESS_ARGS).default([]),
  cwd: toolPathString().optional(),
  timeout_ms: z.number().int().min(1_000).max(1_800_000).default(120_000),
};
const changeSchema = z.object({
  kind: z.enum(["create", "modify", "delete", "rename"]),
  path: toolPathString(),
  old_path: toolPathString().optional(),
  content: utf8BoundedString(MAX_PROPOSAL_FILE_BYTES).optional(),
}).strict().superRefine(validateChange);
const proposeChangesShape = {
  summary: z.string().min(1).max(MAX_PROPOSAL_SUMMARY_CHARS)
    .refine(hasNonWhitespace, { message: "summary must contain non-whitespace text" }).optional(),
  changes: z.array(changeSchema).min(1).max(64),
};

/** Create the exact five-tool MCP bridge, binding each SDK callback to host mediation without local execution. */
export function createKaizenTools(invoke: ToolInvoker) {
  return [
    tool("kaizen_read_file", TOOL_SCHEMA_CONTRACT[0].description, readFileShape, invoke.bind(undefined, "kaizen_read_file")),
    tool("kaizen_list_files", TOOL_SCHEMA_CONTRACT[1].description, listFilesShape, invoke.bind(undefined, "kaizen_list_files")),
    tool("kaizen_search_text", TOOL_SCHEMA_CONTRACT[2].description, searchTextShape, invoke.bind(undefined, "kaizen_search_text")),
    tool("kaizen_run_process", TOOL_SCHEMA_CONTRACT[3].description, runProcessShape, invoke.bind(undefined, "kaizen_run_process")),
    tool("kaizen_propose_changes", TOOL_SCHEMA_CONTRACT[4].description, proposeChangesShape, invoke.bind(undefined, "kaizen_propose_changes")),
  ];
}

/** Re-run representative strict schema probes for controlled-tool capability attestation. */
export function controlledToolSchemasPass(): boolean {
  return [
    z.object(readFileShape).strict().safeParse({ path: "probe.txt" }).success,
    z.object(listFilesShape).strict().safeParse({ path: "." }).success,
    z.object(searchTextShape).strict().safeParse({ query: "probe", path: "." }).success,
    z.object(proposeChangesShape).strict().safeParse({
      changes: [{ kind: "modify", path: "probe.txt", content: "replacement" }],
    }).success,
  ].every(Boolean);
}

/** Prove direct-argv process acceptance while rejecting shell injection and a subminimum timeout. */
export function processToolSchemaPass(): boolean {
  const schema = z.object(runProcessShape).strict();
  const valid = schema.safeParse({ executable: "probe.exe", argv: ["--version"], cwd: ".", timeout_ms: 1_000 });
  const shellInjection = schema.safeParse({ executable: "probe.exe", argv: [], shell: true });
  const badTimeout = schema.safeParse({ executable: "probe.exe", timeout_ms: 999 });
  return valid.success && !shellInjection.success && !badTimeout.success;
}
