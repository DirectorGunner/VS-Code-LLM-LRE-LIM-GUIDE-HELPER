# kaizen.py manage model probe

[Area index and available verbs](CLI_MANAGE_model.md).

Probes model availability and saves each endpoint's health and advertised models: one endpoint with --id, or else the configured local backends, loading weights where required, and every enabled endpoint. Use after registering an endpoint or when a model lane fails.

With --id, probe only that endpoint, including a disabled endpoint. Without --id, probe the configured local backends, loading weights where required, then every enabled endpoint.

Each endpoint result includes the model ids it lists at <base_url>/models as advertised_models. model_advertised reports whether its registered model is in that list. The endpoint row saves both fields alongside health and last_probe.

An unavailable or malformed model list sets advertised_models and model_advertised to null; it does not replace the independently measured health. Inspect the lane results and endpoint configuration when a probe fails.

Usage: `kaizen.py manage model probe [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage model probe --output_json`
