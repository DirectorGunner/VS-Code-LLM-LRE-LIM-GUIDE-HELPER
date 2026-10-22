# kaizen.py verify configuration

Check the newest recorded configuration generation against `configuration.toml`, key by key. Writes nothing.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `check` | Reports whether the newest recorded configuration generation still matches the bytes of configuration.toml, and which keys were added or removed since it was recorded; writes nothing. Use after editing configuration.toml, or when a setting seems not to take effect, to learn whether `manage configuration sync` must run. | [CLI_VERIFY_configuration_check.md](CLI_VERIFY_configuration_check.md) |
