# kaizen.py manage runtime

Lifecycle of the managed local ComfyUI runtime: start, stop and reconcile.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `start` | Starts the managed local ComfyUI runtime as one detached loopback process, records its process id and log, and waits up to the timeout for it to answer; a runtime already running is refused. Use before running a ComfyUI workflow when the runtime is not up. | [CLI_MANAGE_runtime_start.md](CLI_MANAGE_runtime_start.md) |
| `stop` | Stops the managed local ComfyUI runtime and reports it stopped only once its process is gone. Use when generation work is finished and the runtime's memory should be freed. | [CLI_MANAGE_runtime_stop.md](CLI_MANAGE_runtime_stop.md) |
| `reconcile` | Reports the managed local ComfyUI runtime's installation, process and whether its loopback endpoint answers, changing nothing. Use before running a ComfyUI workflow, or when a generation call fails. | [CLI_MANAGE_runtime_reconcile.md](CLI_MANAGE_runtime_reconcile.md) |
