# Datastore fit for Agent Kaizen: a process-topology hypothesis (Turso Database · stdlib sqlite3)

Machine-drafted analysis. **Date:** 2026-07-27. **Scope:** the control database (`db/kaizen.db`), the vector/evidence subsystem, and the fleet coordination layer (`fleet.db`, `turso.sync`).

## Summary

Agent Kaizen has run on Turso Database (through the `pyturso` bindings) since its records layer first existed, and for most of that time the choice looked settled: an actively developed SQLite-compatible engine with MVCC concurrent writes, native vector search, offsite sync, and a roadmap aimed squarely at local-first agent systems. Then Windows started throwing lock errors, intermittently at first, then daily. A Restart Manager trace attributed them not to some interfering program but to the system's own children: the VS Code extension's five-second polling spawns short-lived `kaizen.py` read processes, and those were colliding with every other CLI command over the database file. A byte-range process gate shipped, converted the refusals into queueing, and the problems shrank, but did not stop.

That residue is what this report investigates. The question that opened it was narrow (why does the gate not finish the job?), and the answer kept widening until it reached the engine choice itself. What follows walks the same path the investigation took: what the two engines actually are, the boundary the comparison has to respect, a hypothesis, the evidence, a concept-by-concept mapping, and a phased plan with stop conditions. The failures of this datastore were topology failures, not platform failures, and that distinction drives everything downstream.

Three claim classes appear throughout. Verified claims cite a primary document or a file:line location and are the default. **[background]** marks uncontroversial engineering knowledge not re-verified here. **[model]** marks arithmetic on stated assumptions, used for scale reasoning and never presented as measurement.

## The two engines

**Turso Database** is a ground-up Rust reimplementation of SQLite (formerly Limbo), file-format compatible with SQLite, self-described on PyPI as "a work-in-progress, in-process OLTP database management system" with an Alpha classifier. Its concurrency story has two distinct parts. MVCC (`PRAGMA journal_mode = 'mvcc'` plus `BEGIN CONCURRENT`) lets several **connections inside one OS process** write simultaneously with conflict-and-retry semantics. Multi-Process Access (`multiprocess_wal`) is a separate, experimental feature that lets several **OS processes** share one database file through a memory-mapped `.tshm` coordination sidecar: a single-writer slot, a single-checkpointer slot, pooled reader slots, and a shared frame index, coordinated by POSIX byte-range locks (OFD on Linux, `fcntl` on macOS). The two features are mutually exclusive: "Choose MVCC inside one process or multi-process WAL with the default isolation model; do not combine them" (docs.turso.tech, Multi-Process Access), and Turso v0.7.0 hard-rejects co-enablement. Around the engine sit genuinely differentiated capabilities: native vector types and distance functions, page-level AEAD encryption, CDC, and `turso.sync` replication against Turso Cloud.

**stdlib sqlite3** is CPython's binding to SQLite. In WAL journal mode it provides, cross-process on Windows, unlimited concurrent reader processes plus one writer with `busy_timeout` queueing, shipped since SQLite 3.7.0 (2010) **[background]**. "One writer" means write transactions serialize database-wide (each waits milliseconds for the previous to commit rather than failing), and it is worth stating plainly that this property is shared by every option examined in this report: Turso's `multiprocess_wal` documentation specifies "Writers are serialized across processes. At any moment, only one process (and one connection in that process) owns the writer slot." Cross-process *concurrent* writes are offered by no mode of either engine; the properties that actually differ are whether a second process may open the file at all, and whether readers run concurrently with the writer. The kaizen venv links SQLite 3.49.1 with loadable-extension support and FTS5 (live probe). It has no native vector types, no sync, and no encryption; its differentiators are maturity, ubiquity, a stated support commitment through 2050 **[background]**, and zero dependency surface.

Neither engine is the wrong tool in general. The question this report tests is narrower: which one fits *this* system's shape, *today*.

## The boundary this hypothesis respects

Kaizen's access topology is fixed by architecture, not preference. The architecture routes every write through the deterministic CLI `kaizen.py`, so each operation is a short-lived OS process holding exactly one connection. The extension polls on a five-second default (`kaizen.pollSeconds`; `vscode_ext/src/extension.ts:506-508`), spawning a harness status read and one session timeline read per bound session each cycle (`extension.ts:365-417`, via `execFile` with a 30-second timeout; `kaizenCli.ts:41-67`). A long-lived daemon writes heartbeats and session events beside them (`engineSupervisor.ts:179`; `supervisor_parts/runtime_loop.py:26`). One harness status read alone performs on the order of 17 sequential connect/close cycles internally (design review of the reports code). The topology is therefore *many short-lived processes, one file, tens of opens per minute*, and any concurrency claim has to be evaluated at the **process** boundary, because that is the only boundary this system exercises.

A second boundary matters as much: data class. The control database is the irreplaceable governance record: tasks, approvals, verification gates, ledger events. The vector/evidence tables are derived data, rebuildable from source. Fleet state is coordination data with its own lifecycle. Engine risk that is acceptable for rebuildable data is not automatically acceptable under the ledger.

```mermaid
flowchart TD
    subgraph B["Figure 1a: the model the adoption assumed"]
        direction TB
        pollHarnessStatus["Extension poll process: harness status"] --> BD[("kaizen.db<br/>MVCC handles concurrent writers")]
        pollTimeline["Extension poll process: session timeline"] --> BD
        daemonProcess["Daemon process"] --> BD
        userCli["User CLI process"] --> BD
    end
```

```mermaid
flowchart TD
    subgraph A["Figure 1b: the model the documentation describes"]
        direction TB
        firstOpener["First process to open"] -->|"exclusive OS file lock"| AD[("kaizen.db")]
        otherOpener["Every other process"] -->|"refused: Locking error, os error 33"| AX["retry loop: 6 attempts / 4s budget<br/>then DENIED_DB_*_RETRY_EXHAUSTED"]
        AX -.->|"succeeds only if the first process closed within the budget"| AD
    end
```

## Core hypothesis

Engine fit for kaizen is determined by process topology and data class, not by feature lists. Under a process-per-operation topology, Turso's concurrency features are unreachable (MVCC lives inside a process this system never populates with more than one connection, and `multiprocess_wal` excludes both this platform and this journal mode), while sqlite3's WAL semantics are exactly the semantics the topology exercises. If that holds, then stdlib sqlite3 should serve every storage plane better today; the remaining Turso capabilities in actual use should reduce to replaceable surface; and the correct posture toward Turso's roadmap is inexpensive reversibility behind interfaces rather than waiting. A hypothesis that can conclude "return to Turso later under stated criteria" is the point of writing one.

## What the investigation found

### The concurrency scope finding

Normally, one Turso database file is opened by one OS process. Threads and connections inside that process may share the database safely, while a second process opening the same file is refused with a locking error (docs.turso.tech, Multi-Process Access). This is the default on **every** platform. The concurrent-writes pitch ("Enabling MVCC lets several connections perform writes at the same time") is true, in-process, and sits on a different documentation page than the boundary statement. Nothing in the API surface warns at open time when a caller's topology violates the model; the second process receives a runtime error indistinguishable at a glance from transient contention. On Windows via pyturso it surfaces as `Locking error: Failed locking file ... (os error 33)`, the exact string kaizen's retry layer was tuned to treat as transient (`db_retry.py:24-26`).

### Why the mismatch stayed invisible

Collisions require overlap, and each open-work-close window lasts milliseconds. The retry budget (`ATTEMPTS = 6`, `TOTAL_SECONDS = 4.0`; `db_retry.py:12-36`) absorbed nearly every intersection, and on Linux/macOS POSIX lock release on process exit made the exclusion effectively undetectable. The committed four-process database-check concurrency test encodes the asymmetry: on Windows it expects all four processes to win through gate serialization; on other platforms it expects "at least 1 winner" with retries absorbing contention (`tests/test_db_retry.py:180-247`). What tipped Windows over was volume: the five-second poll multiplied by ~17 connects per digest, plus daemon heartbeats and event writes. The intermittent lock errors were the design boundary becoming statistically visible, and the retry machinery that kept the system usable is also what delayed the diagnosis.

### The gate, and its four edges

The process gate (`kaizen_components/db_process_gate.py`) is a one-byte sentinel lock file beside the database, `msvcrt` non-blocking acquisition polled every 20 ms against a 30-second deadline, held for the connection lifetime, Windows-only. It did its stated job (refusals became bounded queueing), and validation at the time was real (four-process race test, 12 consecutive live schema status reads under polling). Four interactions remained outside its reach:

1. **Timeout collision.** The gate waits up to 30 s; the extension kills every CLI child at exactly 30 s. A waiter near the limit dies mid-queue.
2. **Accidental retry compounding.** The gate's `TimeoutError` message contains the word "lock", so `is_retryable()`'s regex retries it inside `connect()` (`_db_target_parts/part_01.py:39-58`), with a worst case near 6 × 30 s, invisible to a caller already killed.
3. **No queue fairness.** Fixed 20 ms polling has no FIFO; during active runs the daemon's rapid short connections can starve a polling reader for the full window.
4. **An ungated fleet path.** The supervisor holds a persistent `fleet.db` connection for its lifetime (`boot_control.py:120-125`) while `fleet/sync.py:40-60` opens raw ungated connections; the break-glass refusal (`DENIED_FLEET_DAEMON_LIVE`) covers the steady state but not boot/shutdown races.

And the structural driver stood untouched: the harness status and the session timeline have no daemon loopback equivalent (the session list does; `sessionReadClient.ts` is loopback-first), so every poll cycle manufactures fresh gate contenders by construction.

```mermaid
sequenceDiagram
    participant E as Extension (30s kill timer)
    participant R as Spawned CLI read (harness status)
    participant G as Windows process gate
    participant D as Daemon (heartbeats + event writes)
    E->>R: spawn the harness status read
    D->>G: acquire/release in rapid short bursts
    R->>G: acquire (poll LK_NBLCK every 20ms, no FIFO)
    Note over R,G: R can lose every 20ms race during daemon bursts
    G-->>R: TimeoutError after 30s
    Note over R: message matches the lock-regex, connect() re-queues
    E--xR: kill at 30s (execFile timeout)
    Note over E: read fails, pane shows stale data
```

### The state of `multiprocess_wal`

The feature that would lift the boundary is explicitly scoped: "A 64-bit Unix-like OS is required… On Windows, WASM, and 32-bit targets, Turso accepts the flag but ignores it, opening the database in single-process mode," and "Multi-process mode concurrent-simulator and stress tests are limited to 64-bit Unix targets." Its on-disk coordination format is documented as "unsuitable for long-term storage across Turso versions." The Windows port is genuinely in motion, and the timeline deserves neutral recording:

| Artifact | Date | Fact |
| --- | --- | --- |
| Issue #6538 "Complete Windows multiprocess WAL port" | closed 2026-04-23 | Port merged into the 0.6.0 line |
| Turso 0.6.0 / pyturso 0.6.1 (installed) | 2026-05-14 / 2026-05-22 | First multi-process support ships |
| Process-gate live test on this machine | 2026-07-27 | pyturso 0.6.1's Windows IO backend rejects the feature in practice |
| Issue #6814 "opening same file without lock breaks on windows" | closed 2026-07-17 | Open-locking breakage fixed (~0.7.1) |
| v0.7.0 (GitHub 2026-07-13; PyPI 2026-07-14) | July 2026 | "reject co-enablement of MVCC and multiprocess WAL"; "fix file lock of WAL for multiprocess opens" |
| pyturso 0.7.1 (latest stable) | 2026-07-22 | n/a |
| Issue #7908 "Windows IOCP with experimental multiprocess WAL hangs in execute_batch" | opened 2026-07-18, **open** | Current release still fails on Windows; #7910 fix in progress |
| Issue #7833 (multiprocess checkpoint snapshot bug) | open, milestone 0.9 | Stabilization work parked on 0.9 |

Two consequences: the endgame of the feature is readers-plus-one-writer (SQLite-WAL semantics reimplemented, not cross-process concurrent writes, which no Turso mode offers today), and adopting it ever requires first removing the MVCC journal mode kaizen runs.

### What kaizen was actually running

Every `connect()` sets `PRAGMA journal_mode = 'mvcc'` (`part_01.py:47`), and `with_retry` wraps writes in `BEGIN CONCURRENT` (`db_retry.py:54`). The `tursodb` CLI gates MVCC behind `--experimental-mvcc`, and the documentation's caveat on that feature class is direct: "These features are not ready for production, so avoid using them with critical data for now." The live filesystem shows the mode active under the governance record: `kaizen.db` at 24,461,312 bytes beside a 3,447,063-byte `kaizen.db-log` (the MVCC logical log) and a zero-byte `kaizen.db-wal`. Since each CLI process holds one connection, the mode has provided no concurrency anywhere, an observation that stands independent of every other finding, and one worth acting on in any outcome.

```mermaid
flowchart TD
    Q["Where does Turso concurrency apply?"] --> IP["Inside ONE OS process"]
    Q --> XP["Across OS processes"]
    IP --> IPC["Multiple connections / threads: safe.<br/>MVCC + BEGIN CONCURRENT: concurrent writers"]
    XP --> DEF["Default mode: second opener refused<br/>(exclusive file lock, all platforms)"]
    XP --> MPW["multiprocess_wal (experimental)"]
    MPW --> U["64-bit Unix: readers + ONE writer<br/>(.tshm sidecar, POSIX locks)"]
    MPW --> W["Windows / WASM / 32-bit: flag ignored;<br/>IOCP hang open (#7908)"]
    MPW --> MV["Not combinable with MVCC<br/>(v0.7.0 hard-rejects co-enablement)"]
    style IPC fill:#d1e7dd,stroke:#0f5132
    style DEF fill:#f8d7da,stroke:#842029
    style W fill:#f8d7da,stroke:#842029
```

### The Turso surface actually in use

Inventory compiled by direct source inspection:

| Site | Usage |
| --- | --- |
| `db_schema_ddl_records.py:268` | `chunk_embeddings.embedding` is a Turso `vector32()` BLOB |
| `model_ops.py:209`, `_evidence_target_parts/part_02.py:164`, `code_line_audit_vectors.py:107,182` | `vector32(?)` inserts |
| `_evidence_target_parts/part_02.py:233`, `code_line_audit_search.py:221,243`, `code_line_audit_promotion.py:93` | `vector_distance_cos()` ranking |
| `dedup.py:117`, `_db_target_parts/part_01.py:206-208` | `vector_extract()` reads |
| `db_retry.py:54`; `part_01.py:47` | `BEGIN CONCURRENT`; MVCC pragma |
| Architecture vector-storage rule | Names "the Turso authority" and `F32_BLOB(4096)` |

Notable absences: no `vector_top_k` (every search is an exact scan), no confirmed Turso FTS in record tables (spike item), no CDC, no encryption in use. As used, the vector dependency is packed float32 storage plus one cosine function: the same bytes and the same arithmetic numpy computes directly.

## Concept-by-concept mapping

Verdict vocabulary: **Meets** (works natively today), **Prospective** (roadmap, not usable today), **Unreachable** (feature exists but this topology cannot exercise it), **Category-mismatch** (mechanism exists but its semantics are wrong for the data class), **Gap** (absent).

| Requirement | Turso today | stdlib sqlite3 today | Verdict |
| --- | --- | --- | --- |
| Concurrent cross-process reads on Windows (the 5s poll) | Exclusive single-process open; gate required | WAL: unlimited reader processes | Turso: Prospective (~0.9) · sqlite3: Meets |
| Cross-process write queueing on Windows | Gate + retry machinery (ours to maintain) | Single writer + `busy_timeout` (engine-native) | Turso: Prospective · sqlite3: Meets |
| In-process concurrent writers | MVCC: real, but one connection per process here | Single writer per DB (retries absorb) | Turso: Unreachable · sqlite3: N/A at current rates |
| Vector search as used (exact cosine over float32) | Native SQL functions | Blobs + numpy; `sqlite-vec` optional | Both: Meets (different layers) |
| In-DB ANN at scale | `vector_top_k` exists upstream; unused here | Extension or external adapter | Both: Prospective, behind the seam |
| Cross-machine sync for governance records | `turso.sync`: merge semantics | None built in | Both: Category-mismatch (ledgers need partitioned authority + append-only events, any engine) |
| Durability posture for the irreplaceable ledger | Alpha engine; experimental journal mode in use | Decades of hardening; 2050 commitment **[background]** | Turso: Gap (as configured) · sqlite3: Meets |
| Dependency and format surface | Pinned native wheel; fast release train; experimental formats version-unstable | Stdlib; archival-standard format | sqlite3: Meets |
| Reversibility of the engine choice | Reads SQLite format → return trip is a driver flip behind seams | Same property in reverse | Both: Meets (the decisive symmetry) |

One row deserves emphasis because it is easy to misread. "Cross-process write queueing" is not a euphemism for concurrent writes: under sqlite3 WAL, overlapping writers take turns, each waiting inside the engine for the write lock, and under Turso's `multiprocess_wal` endgame they would do exactly the same, one writer slot cluster-wide. The comparison never contained an option with cross-process concurrent writes; the live difference is that today's Turso refuses the second process at open (reads included) while sqlite3 admits every process and serializes only the commits. At kaizen's write profile (millisecond transactions arriving tens of times per minute against an engine class benchmarked in thousands of small write transactions per second **[background]**), serialization is invisible: **[model]** utilization sits several orders of magnitude below the ceiling, so a colliding writer waits about as long as one write takes, without error and without any coordination code of ours. The workload property kaizen genuinely needs simultaneously is *reads during writes* (the five-second poll landing while the daemon commits events), and that is precisely what WAL provides. If sustained write rates ever grow by orders of magnitude, the mitigation is already in the plan (Phase 2 daemon-first routing funnels writes through one process), and that single-process world is, not coincidentally, also the only topology where Turso's MVCC would finally have multiple connections to offer concurrency to.

## Where Turso exceeds the asked mechanism

Credit where the evidence supports it. Native vector SQL is real and in production use in this codebase: the inventory above is working machinery, not aspiration. `turso.sync` exists and functions as designed for data whose semantics tolerate merge. Page-level AEAD encryption is shipped capability kaizen has not yet asked for. Most notably, the roadmap targets exactly this project's pattern, in the vendor's own words: "`multiprocess_wal` allows multiple processes, such as agent sessions and a CLI, to open the file safely at the same time… No coordinating daemon." The Windows port is being built in public with visible commits and issues. Nothing in this report argues Turso is a poor engine; the argument is that its strengths sit on the far side of a topology boundary this system cannot cross yet, and its one crossed strength (vector SQL) reduces to replaceable surface at current usage.

## Where the fit fails: the gap list

1. **The process boundary.** Default-mode exclusivity turns every poll cycle into contention on Windows; the mitigation stack (gate, budgets, fairness, coverage) is machinery this project must own indefinitely.
2. **MVCC scope.** The feature that motivated adoption operates inside a process this topology never populates, and its journal mode is experimental, currently active under the irreplaceable record with a live logical log.
3. **`multiprocess_wal` timing and terms.** Unix-only today, hanging on Windows in the current release, format-unstable by documentation, and priced at giving up MVCC, for an endgame equal to what sqlite3 ships now.
4. **Sync semantics vs. ledger semantics.** Last-write-wins or merge resolution on mutable gate state silently discards enforced constraints: two machines consuming one approval merges into corruption with no error anywhere. This is a category property, not a Turso defect; it rules out merge-based replication of the control DB on any engine.

## Alternatives examined

Four architectures were compared, each given a strongest-case and an adversarial reading; the sequence is part of the evidence because each shift was driven by a specific finding.

```mermaid
flowchart TD
    allTurso["All-Turso + controls<br/>(harden gate, daemon-served reads, MVCC exit)"] -->|"the VectorStore seam (adopted for enterprise reasons)<br/>removes vectors from the control DB regardless of engine,<br/>dissolving the migration-cost argument"| hybrid["Hybrid<br/>sqlite3 control DB; Turso vectors + fleet"]
    hybrid -->|"shard READS reimport the process boundary;<br/>sync merge semantics wrong for ledgers;<br/>remaining role = one convenience function"| sqliteOnly["sqlite3-only<br/>(adopted)"]
    replicaSibling["sqlite3-to-Turso replication sibling<br/>for fleet sync"] -->|"dual-write divergence; double schema;<br/>merge corrupts gate state;<br/>the codebase already holds the correct model"| REJ["Rejected"]
    style sqliteOnly fill:#d1e7dd,stroke:#0f5132
    style REJ fill:#f8d7da,stroke:#842029
```

**The hybrid** held the lead briefly on an attractive risk allocation (the alpha engine holds only rebuildable data, the mature engine holds the ledger) until two findings ended it: per-corpus vector shards are single-writer at *build* time but read by arbitrary processes at *query* time, so Turso shards reimport the exact boundary this work exists to escape; and with storage as packed blobs either way, Turso's remaining contribution measured one SQL function against an entire second engine's maintenance surface.

**The replication sibling** (dual-write the sqlite3 control DB into a Turso mirror for `turso.sync` to ship) was rejected on four grounds: dual-write without distributed transactions guarantees divergence (the correct form is an outbox relay **[background]**, a permanently owned pipeline); every schema migration lands twice; merge resolution corrupts ledgers (gap 4 above); and fleet machines need work distribution and read visibility, not a writable merged replica. That rejection stands, and it stands independent of engine choice. The constructive finding underneath it: the codebase already contains the correct multi-machine model, unfinished: single-owner-per-record epoch fencing (`owning_node`/`node_epoch`, `DENIED_STALE_FENCE` enforced on the write connection; `part_02.py:147-199`) plus an append-only `agent_events` stream with a JSONL bridge. Partitioned authority plus append-only event replication has no conflicts to resolve, and plain HTTP event shipping satisfies its transport needs.

**Postgres** was placed rather than rejected: wrong on a developer machine (a server process to operate, against a local-first idempotent-installer tool), right later as adapters: pgvector behind the `VectorStore` interface when enterprise platform teams mandate approved infrastructure, possibly a later fleet rendezvous (`SELECT … FOR UPDATE SKIP LOCKED` **[background]**) if event shipping proves insufficient.

### The enterprise lens

The project's target scale includes enterprise audit scenarios: hundreds of thousands of codebases, systems spanning twenty years, semantic retrieval targeting evidence no context window holds. The decomposition that survives that scale separates three planes by growth driver; the arithmetic is **[model]** reasoning on that scenario, not measurement. The control plane grows with work performed (~200k audits × a few KB ≈ single-digit GB, laptop-class indefinitely). The evidence plane grows with corpus content (200k corpora × 1 to 5k chunks × 16 KB per 4096-dim float32 vector ≈ 3 to 16 TB in total, but 16 to 80 MB *per corpus*, and audit access is naturally corpus-local). The compute plane scales horizontally as fleet workers. The layout that follows (one evidence database per corpus, behind a `VectorStore` interface, with a corpus registry in the control DB) is parallel to build, cacheable, deletable per corpus (a retention property compliance teams favor), and keeps exact search exact where audit claims depend on it: per-shard scans stay brute-force and perfect-recall; cross-corpus questions become fleet map-reduce or route through a derived, rebuildable corpus-level index; approximation, if ever adopted (HNSW/IVF/DiskANN with quantization **[background]**), is confined to routing.

```mermaid
flowchart TD
    W["Work performed<br/>tasks, sessions, approvals,<br/>ledger events, verifications"] --> CDB[("Control DB: sqlite3 WAL<br/>grows with WORK")]
    C["Corpus content<br/>chunks, embeddings,<br/>code vectors, rerank caches"] --> VS["VectorStore interface"]
    VS --> shardA[("corpus-A.db")]
    VS --> shardB[("corpus-B.db")]
    VS --> shardN[("corpus-N.db<br/>rebuildable, deletable")]
    C -. "MUST NOT enter" .-> CDB
    CDB --> REG["corpus registry only<br/>(id, root, hash, model identity, backend, state)"]
    style CDB fill:#d1e7dd,stroke:#0f5132
    style shardN fill:#fff3cd,stroke:#664d03
```

## Testable predictions

Each prediction names its instrument and its falsification condition.

- **Lock extinction.** After Phase 1 (control DB on sqlite3 WAL, gate deleted), the lock-error class disappears from the extension log under the process gate's live procedure (12 consecutive schema status reads during five-second polling with concurrent CLI writes, a final database integrity check with VS Code running). Falsified by any `database is locked` surfacing to the UI under that procedure.
- **Vector equivalence.** The Phase 3 sqlite3+numpy backend returns rankings identical to `vector_distance_cos` on identical corpora for evidence search, code-audit file and line search, promotion scans, and dedup clustering. Instrument: an output-equivalence harness run old-versus-new before cutover. Falsified by any ranking divergence not attributable to floating-point tie order.
- **Control-plane growth.** With the corpus-separation rules enforced, control DB size tracks work performed, not corpus content. Instrument: schema status size tracking across indexing runs. Falsified if indexing a new corpus moves the control DB by more than registry-row bytes.
- **Conflict-free fleet.** The fleet event-shipping design requires no merge conflict resolution: append-only events dedupe by identity, and fenced ownership prevents concurrent mutable writes. Instrument: the event-shipping design review plus the existing fence denials. Falsified if any cross-machine flow requires reconciling divergent mutable rows.
- **Re-entry conditions are decidable.** By pyturso 0.9, the capability probe (flag accepted, no hang, mode honored on Windows) yields an unambiguous pass/fail on this machine. Instrument: a pinned-version branch venv lane. Falsified if the probe cannot distinguish support from silent single-process fallback.

## SWOT of the adopted direction

**Strengths.** The lock-error class is extinguished by engine semantics rather than managed by owned machinery; the irreplaceable ledger moves to the most-proven storage engine available and off an experimental journal mode; the dependency surface drops to stdlib; one engine spans all planes; reversal stays cheap.

**Weaknesses.** The vector rework runs through the semantic core (mitigated by the vector-equivalence harness and by coinciding with the already-committed seam refactor); fleet event shipping must be designed and operated where `turso.sync` was configuration; stdlib transaction semantics (`isolation_level` autocommit legacy **[background]**) require deliberate mapping onto the explicit `BEGIN IMMEDIATE` discipline.

**Opportunities.** The per-corpus layout plus registry becomes the enterprise seam (pgvector/Qdrant as adapters, not rearchitecture); the retry stack simplifies as the engine absorbs busy-handling; Phase 0 alone improves durability posture immediately.

**Threats.** Upstream matures faster than expected and a return trip is paid (bounded: format compatibility plus the seam make it a driver flip, and the re-entry probe makes the timing decidable); write rates someday exceed single-writer WAL comfort (bounded: daemon-first routing exists as an optimization path); migration execution risk on live source-of-truth data (bounded: `VACUUM INTO` snapshots, integrity gates, and a spike before any cutover).

## What's deliberately not being adopted

No Postgres control plane, no multi-tenant RBAC, no server deployment, no global ANN index, consistent with the project's YAGNI principle; the seams they would attach to are the deliverables instead. No replication sibling. No version ceremony around the migration since at this time the project is publicly in use. And no waiting posture toward `multiprocess_wal`: the roadmap is tracked through the re-entry probe, not through deferred architecture. Keep it simple stupid or keep it stupid simple.

## Conclusions

**On the control database:** its requirements (concurrent cross-process reads under polling, honest write queueing, durability worthy of a governance record) are met natively by sqlite3 today and only prospectively by Turso. The gate and its budgets were competent machinery compensating for a topology mismatch, and the correct resolution is to remove the mismatch, not to perfect the machinery.

**On vectors:** at current usage (exact cosine over packed float32), the engines are equivalent in capability and different in layer; the deciding factor is that per-corpus shard *reads* under sqlite3 require no coordination machinery on any platform. The `VectorStore` seam makes this choice (and any future reversal or enterprise adapter) a module swap.

**On fleet:** merge-based sync is the wrong category for governance data on any engine; the model the codebase already carries (fenced ownership, append-only events) needs completion, not replacement, and its transport is engine-independent.

**Overall:** the hypothesis holds. Engine fit followed topology and data class, and both point the same direction. Turso's trajectory genuinely targets this project's pattern, and the fit fails on timing and topology rather than on quality, which is exactly why re-entry is kept inexpensive and criteria-gated rather than foreclosed. The five-second polling loop, incidentally, was never the villain: it was the instrument that surfaced a boundary that would otherwise have been met later, at higher stakes, on fleet machines.

## Phased moves, each gated

Each phase gates on the previous phase's verification; any phase that fails its gate stops the sequence pending review.

- **Phase 0: Dialect neutralization** (engine-agnostic; valuable in every outcome). Drop the MVCC pragma; `BEGIN CONCURRENT` → `BEGIN IMMEDIATE`; checkpoint the logical log. Gate: a database backup beforehand; database check and schema status verification after; the DB runs on the default journal path.
- **Phase 1: Control-DB migration.** Spike first (snapshot opens clean under sqlite3 3.49; FTS surface audit; transaction-semantics mapping; error-taxonomy check), then the driver swap inside `db.connect()` with WAL + `busy_timeout`, retry simplification, gate deletion, migration via a `VACUUM INTO` snapshot. Gate: the full database check and schema status plus the lock-extinction live procedure.
- **Phase 2: Daemon-first read routing** (loopback harness status and session timeline reads) as a latency optimization, no longer correctness-critical. Gate: zero spawned reads per poll while the daemon is live; CLI fallback verified with the daemon down.
- **Phase 3: `VectorStore` seam + per-corpus shards.** Interface, first backend (per-corpus sqlite3 + numpy), registry, chunk placement resolved, the six-module rework. Gate: the vector-equivalence harness passes; the corpus-separation rule amendments land through the protected-document flow.
- **Phase 4: Fleet.** `fleet.db` to local sqlite3; `turso.sync` removed; partitioned authority + append-only event shipping land. Gate: the conflict-free fleet prediction holds in design review before any cross-machine write path ships.

**Re-entry criteria (all three required before reconsidering Turso, behind the seam):** `multiprocess_wal` generally available on Windows in a stable pyturso (the re-entry probe passes); a concrete need for in-DB ANN or offline-first sync the sqlite3 design demonstrably fails to serve; clean validation on the project's own test lanes.

```mermaid
flowchart TD
    subgraph P["Any number of OS processes"]
        direction TB
        pollReads["Extension poll reads (harness status, session timeline)"]
        userCommands["User CLI commands"]
        daemonNode["Daemon (writes, loopback reads)"]
        fleetWorkers["Fleet workers"]
    end
    P -->|"WAL: N concurrent readers + 1 writer,<br/>busy_timeout queueing, no gate,<br/>no daemon required for correctness"| CDB[("Control DB: sqlite3")]
    daemonNode -->|"loopback session reads: latency optimization"| P
    P --> VSI["VectorStore interface"]
    VSI --> SH[("per-corpus sqlite3 shards<br/>numpy ranking; sqlite-vec optional")]
    VSI -.->|"future enterprise adapters"| PG["pgvector / Qdrant"]
    fleetWorkers --> EV["append-only event shipping<br/>(control_http / JSONL bridge)"]
    EV --> FDB[("fleet.db: local sqlite3<br/>partitioned authority, epoch fences")]
```

## Open questions for this discussion

1. Does any record table carry a Turso FTS index? The schema's additive-column path references an FTS precedent; the answer sets Phase 1's effort envelope.
2. Where do evidence chunks live in the per-corpus split: traveling with their shard (keeping the `chunk_embeddings JOIN evidence_chunks` local) or staying beside the registry with app-side joins?
3. When does multi-machine fleet work actually start? Event-shipping design effort is justified by that date, not before.
4. What cadence should the re-entry probe run: every pyturso minor release, or on the 0.9 milestone specifically?
5. Once daemon-first routing lands, is `BEGIN IMMEDIATE` queueing sufficient for in-daemon write concurrency, or does the thread-pool design want finer scheduling?

## References

**Turso documentation** (docs.turso.tech, local reference snapshot; quoted in the findings): Concurrent Writes / Enable MVCC / `BEGIN CONCURRENT`; Multi-Process Access (default single-process rule, `.tshm` mechanics, platform requirements, mixing-mode errors, MVCC incompatibility, experimental-format caveat); agent guides ("No coordinating daemon"); experimental-features note ("not ready for production").

**Upstream** (retrieved 2026-07-27): github.com/tursodatabase/turso: releases v0.7.0 (2026-07-13), v0.7.1 (2026-07-22), v0.8.0-pre.1/-pre.2 (2026-07-20/26); issues #6538, #6814, #7908, #7910, #7833; changelog 0.6.0 (2026-05-14). pypi.org/project/pyturso: 0.6.0 through 0.8.0rc2 with dates; Alpha classifier; "work-in-progress" description (confirmed locally via `pip show pyturso`).

**Kaizen code** (direct inspection, 2026-07-27): `kaizen_components/db_process_gate.py`; `_db_target_parts/part_01.py:34-67,206-208`; `db_retry.py:12-83`; `_db_target_parts/part_02.py:147-199,238+`; `code_line_audit_schema.py:172-274`; `args_parts/dispatch.py:174-212`; `orchestration/supervisor_parts/boot_control.py:120-125`; `fleet/_store_target_class_parts/part_01.py:39-58`; `fleet/sync.py:40-60`; `supervisor_parts/runtime_loop.py:26`; `tests/test_db_retry.py:180-247`; extension surfaces `extension.ts:365-417,506-508`, `kaizenCli.ts:21-67`, `sessionReadClient.ts`, `protocol.ts:59-61`, `engineSupervisor.ts:179`; the architecture rules on CLI-only writes, control-database record authority, persisted capability snapshots, code-file size, and vector storage.

**Local probes** (2026-07-27): `db` listing (file sizes as cited); venv sqlite3 probe (3.49.1, `enable_load_extension`); the process gate's build-ledger entry with its validation record.

**Preparation:** compiled 2026-07-27 from three independent read-only code surveys, one implementation-design review, and targeted verification against the upstream sources listed above.

## Addendum: owner ruling of 2026-07-28 (supersedes the sqlite3-everywhere conclusion in part)

This report's conclusion recommended stdlib sqlite3 for every tier. The owner's final ruling, recorded here so the report and the decision stay reconciled, adopts sqlite3 for two of the three tiers and retains Turso for the third with a topology fix rather than an engine swap.

The control database (`db/kaizen.db`) and the fleet databases migrate to stdlib sqlite3 in WAL mode, exactly as the report argues: the Windows contention class dissolves under open admission plus readers-during-writes, and fleet machines hold local databases with epoch-fenced write scoping and append-only event replication, never a shared database file over the network.

The vector tier stays on Turso, restructured as one shard per corpus under `db/vectors/`, and every shard is opened by exactly one process: its own dedicated funnel daemon, spawned on demand and idle-shutdown, with all other processes reaching vector data only through the funnel's operations. This dissolves the single-process-exclusive objection per shard by construction while keeping Turso's native vector tooling (`F32_BLOB`, `vector32`, `vector_distance_cos`) fully utilized, the owner's stated priority. One funnel per shard, never one global funnel, so funnels scale horizontally with corpora.

Two deliberate owner overrides accompany the ruling: in-place incremental vector writes route through the funnel from the start (a YAGNI exception, chosen so the funnel design is fully exercised), and the evidence tier starts fresh: no legacy chunk data migrates; corpora repopulate only through the governed conformance pipeline (deterministic segmentation of documents into conformant files, embeddings referencing file identity and span, never duplicated source text).

The governance rules landed with the ruling: the code-file size rule's domain is now defined positively (code files are tool-consumed files), and four rules govern ingestable-document sizing, owner-mandated deterministic ingestion, corpus files as source of truth, and the two-tier (file + line) vector model. Prediction status: the funnel topology makes lock-extinction and vector-equivalence contention outcomes moot for the vector tier; the sqlite3 predictions for the control tier remain testable as written.
