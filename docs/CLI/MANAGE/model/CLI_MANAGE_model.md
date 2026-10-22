# kaizen.py manage model

Local models and remote model endpoints. `register` relinks a local model in the workspace catalog, or registers a remote endpoint with the lanes it serves and a failover priority. `search` and `return` read endpoints, `probe` measures local backends and endpoints, `purge` deletes an endpoint, and `reconcile` checks the catalog. Model identity is measured by probe, never caller-asserted.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the registered model endpoints, or those matching text. Use when finding an endpoint id or reviewing which endpoints serve each lane. | [CLI_MANAGE_model_search.md](CLI_MANAGE_model_search.md) |
| `return` | Returns one registered model endpoint by id with its lanes, model, priority, health and last probe. Use when checking an endpoint's configuration or health. | [CLI_MANAGE_model_return.md](CLI_MANAGE_model_return.md) |
| `register` | Relinks a local model in the workspace catalog, or, given endpoint fields, registers a remote OpenAI-compatible endpoint with the lanes it serves and a failover priority. Use when adding a model source. | [CLI_MANAGE_model_register.md](CLI_MANAGE_model_register.md) |
| `probe` | Probes model availability and saves each endpoint's health and advertised models: one endpoint with --id, or else the configured local backends, loading weights where required, and every enabled endpoint. Use after registering an endpoint or when a model lane fails. | [CLI_MANAGE_model_probe.md](CLI_MANAGE_model_probe.md) |
| `reconcile` | Checks the workspace's local model catalog, or with action relink or delete changes one local model's entry. Use when local model files moved or a model call cannot find its weights. | [CLI_MANAGE_model_reconcile.md](CLI_MANAGE_model_reconcile.md) |
| `purge` | Deletes one registered remote model endpoint by id. Use when an endpoint is retired. | [CLI_MANAGE_model_purge.md](CLI_MANAGE_model_purge.md) |
