# GOTCHA

This file is a Kaizen command surface, not the durable source of truth.

Use the Kaizen data-plane CLI to write and inspect records:

```powershell
python kaizen.py G2
python kaizen.py G3 --query "search text"
python kaizen.py G4 --id <record-id>
```

Generated views or reports may be pasted below this stub when explicitly requested.

---

## Backup export — 2026-07-21 (pre-wipe, all 21 records)

### g_20260718202615_5899b77cd2 — Truncated tool output copied into untracked source
Status: active · Created: 2026-07-18T20:26:15
Summary: Never reconstruct source from a rendered tool response until bounded chunk coverage, EOF, and truncation-marker absence are verified.

### g_20260714013056_c03d7cfc90 — VS Code --user-data-dir leaves shared storage on the system drive
Status: active · Created: 2026-07-14T01:30:56
Summary: A VS Code Extension Development Host launched with D-side user-data and extension roots still attempted system-drive shared storage because that plane has an independent CLI root.

### g_20260713123111_aaf1ad0e3b — Unpinned test TEMP escaped the D workspace
Status: resolved · Created: 2026-07-13T12:31:11
Summary: Canonical Python and Node test entrypoints now fail closed onto unique D-workspace temp roots and clean them without escaping containment.

### g_20260711024052_e07f834c1f — Serial named-pipe accept loop starved every loopback client during long-polls
Status: active · Created: 2026-07-11T02:40:52
Summary: The Windows loopback pipe server held ONE instance and served each request inline on the accept thread, so a parked session/events long-poll (up to 25s, sent back-to-back by the idle chat event pump since H2.2) left no listening instance - every status/observed/timeline poll flapped DAEMON_UNREACHABLE ('no loopback transport present') and even 30 shutdown attempts could not get through.

### g_20260711005210_a0ef0687c1 — Fake-CLI profile echo masked real vendor mismatch denials
Status: active · Created: 2026-07-11T00:52:10
Summary: The fake claude CLI echoed the REQUESTED model and always emitted an effort field in its init event, so the adapter's profile-verification backstop stayed green offline while the real 2.1.195 vendor reports the RESOLVED model id (opus -> claude-opus-4-8) and omits effort entirely - every explicit alias/effort selection failed live with DENIED_PROFILE_MISMATCH.

### g_20260710201519_2877f25ec7 — Doc-examples test executed a forever-running service example and deadlocked the suite
Status: active · Created: 2026-07-10T20:15:19
Summary: setup/SETUP.md documented 'kaizen.py daemon run' and test_doc_examples executed every doc example with NO subprocess timeout, so the spawned foreground daemon parked the full suite indefinitely (twice on 2026-07-10, ~4m50s in). Doc tests must bound every subprocess and skip foreground service commands by design.

### g_20260710191602_5399414df4 — Nested test plane lets a live model escape relative paths to the enclosing repo
Status: active · Created: 2026-07-10T19:16:02
Summary: A live-leg plane nested under the real repo at AI/work/harness-ui-v1 plus a prompt naming that same relative path made the real model resolve the target against the ENCLOSING repo, so the approved write landed in the real repo while the plane-path assertion read None. Live prompts must name absolute in-plane targets.

### g_20260710191506_9cf7663af8 — Vendor-runtime identity masks break subscription auth
Status: active · Created: 2026-07-10T19:15:06
Summary: The supervisor's vendor-runtime isolation env (HOME/USERPROFILE/APPDATA/CLAUDE_CONFIG_DIR/CODEX_HOME -> private empty dirs) hid the installed OAuth login, so every live subscription claude turn returned an auth error result while the fake-CLI suite stayed green. Subscription children must restore ambient identity vars; only api-key children keep the full seal.

### g_20260710102730_6d3b102cb2 — Live smoke asserting terminal-only passes vacuously on backend errors
Status: active · Created: 2026-07-10T10:27:30
Summary: A live driven-turn smoke asserted terminal + row presence but not terminal_state==success, so a BACKEND_ERROR turn (404 from a /v1-less KAIZEN_LLM_BASE_URL; the provider joins {base}/chat/completions) still passed.

### g_20260708084954_0e9ded06c0 — JSON --json emit crashes on Windows cp1252 with non-ASCII payloads
Status: active · Created: 2026-07-08T08:49:54
Summary: emit/emit_error used json.dumps(ensure_ascii=False), so any non-ASCII in a --json payload crashed with UnicodeEncodeError on a Windows cp1252 stdout/pipe.

### g_20260707065541_20637d53ab — Un-validated model substitution passed review with no default-pin test
Status: active · Created: 2026-07-07T06:55:41
Summary: The Ollama judge default drifted to an un-validated 1B granite model (for the planned Qwen3.5-9B) and no test asserted defaults==plan, so it silently shipped in installer/docs/tests.

### g_20260707054431_0f38614926 — nvidia-smi per-process VRAM is [N/A] on Windows WDDM; use typeperf PDH counters
Status: active · Created: 2026-07-07T05:44:31
Summary: Under WDDM, nvidia-smi --query-compute-apps used_memory returns [N/A]; Task Manager's per-process GPU data comes from PDH perf counters instead.

### g_20260707031346_05e7168d58 — A monitor must observe the system, not its own env config
Status: active · Created: 2026-07-07T03:13:46
Summary: The backend monitor first showed lanes derived from its OWN KAIZEN_* env, so it read 'off' while other processes ran models -- useless as a monitor.

### g_20260707024705_498b3e74d1 — pythonw GUI subprocess flashes a console and steals focus without CREATE_NO_WINDOW
Status: active · Created: 2026-07-07T02:47:05
Summary: A GUI launched with pythonw that shells out on a timer pops a transient console window per call, which blinks on screen and steals focus mid-drag.

### g_20260705064653_60f43c8e5b — Do not edit another OS's files while working on one OS
Status: active · Created: 2026-07-05T06:46:53
Summary: Linux-installer work must never touch the Windows installer/tests or shared docs; keep OS environments strictly separated.

### g_20260704012215_a1f1b59f1b — Pushed without an explicit push command
Status: active · Created: 2026-07-04T01:22:15
Summary: The agent pushed a fix commit after reading planning language as authorization; the owner requires a direct explicit push instruction every time.

### g_20260704000353_55b4fe9498 — Invented a fact in owner-signed draft text
Status: active · Created: 2026-07-04T00:03:53
Summary: The commit-message draft described the predecessor three-layer method as plan-act-review, a fabrication; the real method is Spec, Verifier, Environment.

### g_20260703234321_9ad3b59829 — Published owner-signed text without the decision gate
Status: active · Created: 2026-07-03T23:43:21
Summary: The release commit message including an invented 0.1.0 version lead was committed and force-pushed without presenting Decision/Options/Recommendation/Confirmation to the owner.

### g_20260703083749_7af0ead4be — Turso Windows lock errors not classified retryable
Status: active · Created: 2026-07-03T08:37:49
Summary: Concurrent K1 processes failed at connect because is_retryable() missed turso's Windows file-lock error.

### g_20260630051243_bee5451758 — Turso engine: FTS experimental, native vectors available
Status: active · Created: 2026-06-30T05:12:43
Summary: The installed Turso engine exposes native vector functions (vector32, vector_distance_cos/_l2) but its Tantivy FTS is gated as experimental and fts_match is unavailable. Use LIKE for lexical search and Turso-native vectors for semantic; FTS is opt-in via KAIZEN_TURSO_FTS=1.

### g_20260630025252_d1c0758c35 — Subagents git clone repos to C: temp during inspection
Status: active · Created: 2026-06-30T02:52:52
Summary: Explore subagents told to inspect external repo source ran git clone into the OS temp dir (LOCALAPPDATA Temp) on the C: drive, breaking the no-writes-to-C rule. The 11 clones were relocated to AI/work/repo-inspection-20260629/ and verified gitignored.

## Backup export - 2026-07-29 (pre-wipe, 5 records not previously exported)

Written before clearing the control database during post-migration integration. Full bodies are included because these records have no other durable home.

### g_20260721215713_1aac9f74d8 - Broad env pin silently collapsed a toolchain-dependent test class into one skip
Status: active · Scope: project · Created: 2026-07-21T21:57:13.941704+00:00
Source command: G1
Summary: Pinning DEVROOT to an empty temp root for hermeticity made CompiledFakeWorkerTest.setUpClass raise SkipTest, so 24 real worker-protocol tests stopped running while the lane stayed green.

Symptom: slow lane 'Ran' dropped 1319->1298 with only +1 skip and OK status - a setUpClass SkipTest reports one class holder, not per-test skips, so the drop is nearly invisible. Root cause: the hermetic pin hid the whole DEVROOT (Node/TypeScript toolchain) when only the ARC-031 runtime-pointer surface needed hiding. Correction: scope the override (KAIZEN_LOCAL_RUNTIME_DEVROOT consulted before DEVROOT in resolve_devroot); the runner pins only that. Detection rule: after any test-env change, compare the lane's Ran count against collected countTestCases - a delta with stable skips means silently ungated tests. Verified: slow lane back to 1322/0/15 matching collection.

### g_20260722035221_985f161e34 - Windows drive-letter casing divergence defeats case-sensitive path comparisons
Status: active · Scope: project · Created: 2026-07-22T03:52:21.667778+00:00
Source command: G1
Summary: VS Code hands the workspace root over as D:\ or d:\ depending on how the window was opened, so any case-sensitive path comparison across activations (PID-record root match, command-line includes) silently fails and reopens the bug the check guards.

Found 2026-07-21 auditing the daemon-lifecycle fix: daemonPidTracker.ts compared record.workspaceRoot with strict inequality while the process probe in extension.ts already lowercased both sides on win32; a persisted D:\ root vs a d:\ activation cleared the record, leaving the stale daemon unadopted and unreaped (dual-daemon bug reopens). Detection signal: one agent ran tests from a lowercase cwd and saw failures the uppercase run did not. Rule: on win32, canonicalize (toLowerCase) both sides of every persisted-vs-current path comparison; add a casing-divergence regression test next to each such comparison.

### g_20260728173720_b674cad698 - Path-opaque tooling wrote outside DEVROOT (Git Bash mktemp /tmp = D:\tmp)
Status: active · Scope: project · Created: 2026-07-28T17:37:20.519144+00:00
Source command: G1
Summary: Correction: the first deletion report was unvalidated and false; second pass deleted and Test-Path-verified D:\tmp\tmp.QaPeGKVdjF absent. Deletion claims require existence-check proof, never exit codes.

VALIDATED CORRECTION (2026-07-28, second pass): the first deletion claim was false — Git Bash rm -rf reported success but D:\tmp\tmp.QaPeGKVdjF still existed with a full AI/ data plane (MSYS vs Windows path duality; the success echo keyed on exit code, and the claim shipped while my own follow-up count already showed the entry present). Second pass: verified no process referenced the path, Remove-Item -Recurse -Force, then Test-Path VERIFIED ABSENT and zero tmp.* entries remain in D:\tmp. Also swept 976 leftover kaizen-* test planes from the Windows temp (883 removed; 93 empty July-16 husks remain with unreadable foreign ACLs — owner disposition required, likely sandbox-created). Standing lesson recorded to memory: a deletion claim requires a post-delete existence check, never an exit code.

### g_20260728185240_8a193816e3 - pyturso default isolation leaves implicit transactions open on long-lived connections
Status: active · Scope: project · Created: 2026-07-28T18:52:40.766509+00:00
Source command: G1
Summary: Bare DML under pyturso's default DEFERRED isolation opens an implicit transaction that persists, breaking later BEGIN IMMEDIATE blocks and deferring durability; long-lived mixed-use connections must use isolation_level=None with explicit transaction brackets.

pyturso connect() defaults to DB-API DEFERRED isolation: the first bare DML statement opens an implicit transaction that stays open on a long-lived connection. On the vector funnel this broke the next explicit BEGIN IMMEDIATE block with "Transaction error: cannot start a transaction within a transaction" (surfaced as ERROR_VECTOR_OP from vector/table-write after any vector/exec DML or the shard schema seed) and silently deferred durability of every bare vector/exec write to connection close. Proof: a fresh plane, one seeded INSERT via ensure_shard_schema, then a six-statement table-write batch reproduced the error deterministically; connecting with isolation_level=None made bare DML durable across a second connection while explicit BEGIN IMMEDIATE...COMMIT blocks kept working. Rule: any long-lived pyturso connection that mixes bare statements with explicit transaction blocks MUST connect with isolation_level=None (autocommit) and bracket every multi-statement group explicitly; never rely on the driver default. Fixed in FunnelService.__init__ (kaizen_components/vector_funnel.py) during the W3-1f gate.

### g_20260728191312_e752b2348e - pyturso close() never releases the Windows file handle; cutover must rename-away, never replace-onto
Status: active · Scope: project · Created: 2026-07-28T19:13:12.827515+00:00
Source command: G1
Summary: A closed pyturso connection's file stays open-handled for the process lifetime, so os.replace onto it is denied forever; NTFS share-delete still allows rename-away and delete, so shard cutover renames the live file away, renames the replacement in, and unlinks the retired file (delete-pending until process exit).

pyturso 0.6.1 Connection.close() never releases the underlying Windows file handle: for the rest of the process lifetime the closed database file cannot be the TARGET of os.replace (WinError 5), even after wal_checkpoint(TRUNCATE) and statement finalization, and retrying does not help. NTFS still allows the open-handled file to be renamed AWAY or deleted (share-delete: the handle follows the file object, not the name), so the working funnel cutover is: checkpoint and close -> rename the live shard to a retired name -> rename the replacement onto the freed name -> reopen -> unlink the retired file (delete-pending until process exit; it vanishes when the daemon exits). Restore the retired file's name on a failed rename-in so the cutover stays fail-closed. Proof: minimal two-file probe reproduced the denial and validated the rename dance end to end (reopen served the replacement's rows); implemented in FunnelService._swap (kaizen_components/vector_funnel.py) with tests in tests/test_vector_funnel_lifecycle.py including a concurrent soak across a live swap. Rule: never plan an in-place replace of any file a pyturso connection has ever opened in the current process; rename-away/rename-in instead.
