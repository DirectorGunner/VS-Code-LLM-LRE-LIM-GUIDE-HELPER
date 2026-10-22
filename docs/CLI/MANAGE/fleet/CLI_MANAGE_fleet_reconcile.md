# kaizen.py manage fleet reconcile

[Area index and available verbs](CLI_MANAGE_fleet.md).

Fetches the hub's fleet records and reconciles them into this machine's, or with action sweep judges which nodes went stale by heartbeat age, or with action status reports the fleet's state without writing. Use after the hub changes or when a machine stops answering.

Usage: `kaizen.py manage fleet reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `action` | optional field | reconcile, sweep, or status; reconcile when omitted. Accepted values: reconcile \| sweep \| status. |
| `hub_remote` | optional field | git remote to fetch from during a reconcile; the environment's remote when omitted |
| `stale_after_s` | optional field | seconds without a heartbeat before sweep treats a node as stale |
| `skew_margin_s` | optional field | seconds of clock skew sweep allows before judging a heartbeat stale |
| `summary` | optional field | why the reconcile is being run; a reference line is recorded when omitted |

Example: `kaizen.py manage fleet reconcile --input_json request.json --output_json`
