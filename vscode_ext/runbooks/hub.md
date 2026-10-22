# Fleet hub runbook: star exchange on the current main

This is the Fleet & Engines operator runbook the engine's `DENIED_EPOCH_REGRESSION` denial points at. Trust model: the private tailnet IS the trust boundary, with no keys, no signing, no auth machinery; every transfer carries SHA-256 checks against errors. One machine holds the main (coordinator) role at a time; avoiding two simultaneous mains is the user's responsibility.

## Start the hub on main

On the main machine, set `KAIZEN_CONTROL_BIND` to its tailnet address and port (for example `mainbox.tailnet-name.ts.net:8377`; loopback `127.0.0.1:8377` works for local exercises) and `KAIZEN_DIST_MODE=observe` or `active`, then start the daemon. The boot payload reports `control.active` and the bound address. Wildcard binds are always refused; a non-loopback bind requires tailnet membership.

## Exchange and the main role

No `kaizen.py` command claims, transfers, or releases the main role, or pushes, pulls, or applies a hub exchange. The running daemon serves those only through its `fleet/coordinator` and `fleet/hub` loopback operations, and no extension command sends them. No command builds, sends, or lists a submission either; the hub accepts one over its control address. `kaizen.py manage fleet register` and `manage fleet reconcile` maintain the machine registry inside a task. Never leave two machines claiming main; the digest surfaces the current holder.

## DENIED_EPOCH_REGRESSION: hub-restore recovery

The refusal means this machine's un-exchanged `max_seen_epoch` (kaizen.db), the highest fleet epoch it has seen, is HIGHER than the ledger the hub just served. The main was restored from an older snapshot, and ingesting it silently would rewind governance history.

1. Verify the main machine really was restored (check its ledger and backups). If the main is healthy and only THIS machine is wrong, stop here and investigate this machine instead.
2. If the restore is real and intended, re-bootstrap this sibling. fleet.db is DISPOSABLE: stop the local daemon, delete `db/fleet.db` (plus `-wal`/`-shm` sidecars), and restart; the next pull through the daemon's `fleet/hub` operation rebuilds it from the hub's ledger.
3. Alternatively accept the rewind once without deleting anything: repeat the pull with `KAIZEN_FLEET_ACCEPT_EPOCH_REGRESSION=1` set for the daemon. That records a divergence event, resets `max_seen_epoch` down to the hub's epoch, and clears on its own, as a one-shot deliberate acknowledgment.

## Integrity checks

`fleet.ledger_verify.verify_ledger(store)` recomputes every row's content hash (errors-only lens); submissions verify every file hash and the manifest's own hash before they count as staged. A pre-migration `fleet.db` with an unreadable header is renamed aside to `fleet.db.turso-retired` automatically and a fresh database is created.
