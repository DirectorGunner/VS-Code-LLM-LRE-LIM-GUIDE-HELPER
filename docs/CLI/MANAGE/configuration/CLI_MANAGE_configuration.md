# kaizen.py manage configuration

Record what `configuration.toml` holds as generations (`sync`) and delete every generation but the newest (`prune`). The file stays the single authority; recorded generations are how an operator sees what a value used to be.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the recorded configuration generations, newest first. Use when choosing a generation to read or compare. | [CLI_MANAGE_configuration_search.md](CLI_MANAGE_configuration_search.md) |
| `return` | Returns one recorded configuration generation by id with every value it held, or, given a setting key, that key's value in every generation. Use when checking what a setting used to be. | [CLI_MANAGE_configuration_return.md](CLI_MANAGE_configuration_return.md) |
| `sync` | Records what configuration.toml holds now as one new generation; the file stays the only authority. Use after editing configuration.toml, when `verify configuration check` reports the file differs from the newest generation. | [CLI_MANAGE_configuration_sync.md](CLI_MANAGE_configuration_sync.md) |
| `prune` | Deletes every recorded configuration generation but the newest, with its settings. Use when the recorded history of configuration.toml is no longer needed. | [CLI_MANAGE_configuration_prune.md](CLI_MANAGE_configuration_prune.md) |
