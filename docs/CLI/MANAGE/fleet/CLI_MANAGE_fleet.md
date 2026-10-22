# kaizen.py manage fleet

Fleet registry: register and reconcile machines. Leases, heartbeats, and coordinator epochs stay internal. Every fleet verb runs only when the KAIZEN_DIST_MODE environment variable is observe or active. With the default, off, each answers DENIED_DIST_MODE_OFF.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the fleet's node roster, or the nodes matching text. Use when finding a node id or checking which machines are registered. | [CLI_MANAGE_fleet_search.md](CLI_MANAGE_fleet_search.md) |
| `return` | Returns one fleet node from the roster by node id. Use when a node's role, capabilities or last heartbeat is needed. | [CLI_MANAGE_fleet_return.md](CLI_MANAGE_fleet_return.md) |
| `register` | Registers this machine as a fleet node with its role, display name and capabilities. Use when a machine joins the fleet as a coordinator, worker, hub or model-server. | [CLI_MANAGE_fleet_register.md](CLI_MANAGE_fleet_register.md) |
| `reconcile` | Fetches the hub's fleet records and reconciles them into this machine's, or with action sweep judges which nodes went stale by heartbeat age, or with action status reports the fleet's state without writing. Use after the hub changes or when a machine stops answering. | [CLI_MANAGE_fleet_reconcile.md](CLI_MANAGE_fleet_reconcile.md) |
