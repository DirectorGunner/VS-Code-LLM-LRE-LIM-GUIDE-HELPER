# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English words of the arguments shared by every family: each flag token and the help line it carries."""

from __future__ import annotations

# Flag tokens and their help lines.
PACK: dict[str, str] = {
    "flag.batch": "--batch",
    "flag.batch.help": "strict UTF-8 JSON Lines file of requests, one per line, each the payload one call takes with the record's id field; every line is checked before any is applied, each line is its own write, and the batch stops at the first refused line; refused together with --id, --input_json and --set",
    "flag.id": "--id",
    "flag.id.help": "ID of the record to read or change",
    "flag.id.annotation.search.help": "a goal, plan, or task id; the notes nearest that position up the work hierarchy are returned",
    "flag.help": "--help",
    "flag.input_json": "--input_json",
    "flag.input_json.help": "strict UTF-8 JSON file for structured input (no public inline JSON)",
    "flag.limit": "--limit",
    "flag.limit.help": "most rows returned; each leaf's own default when omitted",
    "flag.match": "--match",
    "flag.match.help": "a code position as path or path:line; the notes nearest that position are returned",
    "flag.output_json": "--output_json",
    "flag.output_json.help": "emit exactly one machine-readable JSON document on stdout",
    "flag.permids": "--permids",
    "flag.permids.help": "doctrine ids are permanent ids in place of display ids: the ids given on create and revise, and the ids shown on return",
    "flag.plan": "--plan",
    "flag.plan.help": "exact id of the owning plan or research record; bounds the search to what it owns",
    "flag.query": "--query",
    "flag.query.help": "search text; without it, search enumerates every eligible record in deterministic order",
    "flag.status": "--status",
    "flag.status.help": "keep only the rows whose state is exactly this value",
}
