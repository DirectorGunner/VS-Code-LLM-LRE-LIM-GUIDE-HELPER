# Fleet hub runbook — star exchange on the current main (CP-4)

This is the Fleet & Engines operator runbook the engine's `DENIED_EPOCH_REGRESSION` denial points at. Trust model per the CP-4 rulings: the private tailnet IS the trust boundary — no keys, no signing, no auth machinery; every transfer carries SHA-256 checks against errors. One machine holds the main (coordinator) role at a time; avoiding two simultaneous mains is the user's responsibility.

## Start the hub on main

1. On the main machine, set `KAIZEN_CONTROL_BIND` to its tailnet address and port (for example `mainbox.tailnet-name.ts.net:8377`; loopback `127.0.0.1:8377` works for local exercises) and `KAIZEN_DIST_MODE=observe` or `active`, then start the daemon. The boot payload reports `control.active` and the bound address. Wildcard binds are always refused; a non-loopback bind requires tailnet membership.
2. Claim the role at the main machine: `python kaizen.py D4 --action claim --summary "Claim main." --json`.

## Exchange from a sibling

- Push local events to main: `python kaizen.py D10 --action push --hub-url http://<main>:<port> --json`.
- Pull the canonical ledger back: `python kaizen.py D10 --action pull --hub-url http://<main>:<port> --json`. Replay is idempotent (node-tagged event ids dedupe), and the pull arms the epoch-regression refusal below.
- Send work for approval: `python kaizen.py D10 --action submit --hub-url http://<main>:<port> --name "few words" --paths "path/one.py,path/two.ts" --summary "Why this change." --json`. Files stage on main under the retained allocation `AI/work/<run-id>/fleet_submission/`; nothing touches main's working tree.

## Approve and apply on main

1. List staged submissions: `python kaizen.py D10 --action status --json` (each row carries its integrity verdict).
2. Apply your decision: `python kaizen.py D10 --action apply --submission-id <dir-name> --mode copy --json` for a deterministic copy-over, or `--mode model` to record approval and evaluate the staged folder in a model session first (some changes are not copy-safe). Apply refuses paths outside the repo or under `AI/` and `.git/`.

## Transfer the main role

1. At the current main: `python kaizen.py D4 --action release --summary "Releasing main." --json`.
2. At the chosen machine, the USER runs: `python kaizen.py D4 --action claim --summary "Claiming main." --json`. Siblings learn the new holder on their next pull. Never leave two machines claiming main; the digest surfaces the current holder.

## DENIED_EPOCH_REGRESSION — hub-restore recovery

The refusal means this machine's un-exchanged `max_seen_epoch` watermark (kaizen.db) is HIGHER than the ledger the hub just served — the main was restored from an older snapshot, and ingesting it silently would rewind governance history.

1. Verify the main machine really was restored (check its ledger and backups). If the main is healthy and only THIS machine is wrong, stop here and investigate this machine instead.
2. If the restore is real and intended, re-bootstrap this sibling: fleet.db is DISPOSABLE — stop the local daemon, delete `AI/db/fleet.db` (plus `-wal`/`-shm` sidecars), restart, then `D10 --action pull` to rebuild from the hub's ledger.
3. Alternatively accept the rewind once without deleting anything: re-run the pull with `KAIZEN_FLEET_ACCEPT_EPOCH_REGRESSION=1`. That records a divergence event, resets the watermark down to the hub's epoch, and clears on its own — a one-shot deliberate acknowledgment.

## Integrity checks

`fleet.ledger_verify.verify_ledger(store)` recomputes every row's content hash (errors-only lens); submissions verify every file hash and the manifest's own hash before they count as staged. A pre-migration `fleet.db` with an unreadable header is renamed aside to `fleet.db.turso-retired` automatically and a fresh database is created.
