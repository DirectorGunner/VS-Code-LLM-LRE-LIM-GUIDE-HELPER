# kaizen.py manage intake

Register content stores, stage structured YouTube captions and frame references, and admit verified packages with source lineage. Originals stay in generation/transcriptor/YT_transcripts. Retry the same complete request after an interruption. This area is being developed. Until the feature is designed, every invocation answers DENIED_UNDER_DEVELOPMENT.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds registered content stores. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT. | [CLI_MANAGE_intake_search.md](CLI_MANAGE_intake_search.md) |
| `return` | Returns one registered content store. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT. | [CLI_MANAGE_intake_return.md](CLI_MANAGE_intake_return.md) |
| `register` | Registers a content store: YouTube ingest uses youtube-ingest/v1 at db/ingest.db and digest uses youtube-digest/v1 at db/digest.db. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT. | [CLI_MANAGE_intake_register.md](CLI_MANAGE_intake_register.md) |
| `stage` | Imports exact caption units and optional frame references from one YouTube video folder into structured storage and returns the package identity and hashes for later selection and verification. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT. | [CLI_MANAGE_intake_stage.md](CLI_MANAGE_intake_stage.md) |
| `admit` | Admits an exact source package into a digest store after an acceptable source-conformance receipt, persisting structured units and admission lineage while preserving original asset paths. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT. | [CLI_MANAGE_intake_admit.md](CLI_MANAGE_intake_admit.md) |
| `reconcile` | Compares registered package bindings with stored content and current source assets and returns the drift and pending request identities. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT. | [CLI_MANAGE_intake_reconcile.md](CLI_MANAGE_intake_reconcile.md) |

For YouTube intake, register the `youtube-ingest/v1` store at `db/ingest.db` and the `youtube-digest/v1` store at `db/digest.db`; each file holds typed rows. Stage a transcript JSON from `generation/transcriptor/YT_transcripts/<channel>/<video>/`, optionally naming its frame manifest. The default package key is `youtube/<video_id>/<track>/<language>`.

`adapt source conform` returns bounded units with optional kind, text and time filters. Caption time intervals include their start and exclude their end; frame times match exactly. `adapt source submit` records a statement, support/contradiction/context relation, rationale and 1..100 distinct unit keys under an exact research revision, with optional task/question ownership.

`verify source check` checks package hashes and current assets. Admission requires a `VERIFIED_ACCEPTABLE` source-conformance receipt with no findings naming `candidate_id`, `object_sha256`, `to_store_id` and `object_key`. Admission persists structured data and lineage; source assets stay at their original paths. Temporal overlap and source fidelity do not establish semantic support. `manage intake reconcile` reports drift and pending requests without retrying them.
