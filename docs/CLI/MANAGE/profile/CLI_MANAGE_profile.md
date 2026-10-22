# kaizen.py manage profile

Owner mode profiles: create, revise, select.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the owner mode profiles with their permission modes and write roots, or those matching text. Use when choosing or reviewing profiles. | [CLI_MANAGE_profile_search.md](CLI_MANAGE_profile_search.md) |
| `return` | Returns one owner mode profile by name with its permission mode, write roots and summary. Use when checking what a profile allows. | [CLI_MANAGE_profile_return.md](CLI_MANAGE_profile_return.md) |
| `create` | Runs the body's action on owner mode profiles: set saves a profile's permission mode, write roots under the data root, never db/, and summary, while list and show read profiles; `manage profile revise` and `manage profile select` do the same. Use when the owner defines a new mode profile. | [CLI_MANAGE_profile_create.md](CLI_MANAGE_profile_create.md) |
| `revise` | Runs the body's action on owner mode profiles: set changes a profile's permission mode, write roots under the data root, never db/, or summary, while list and show read profiles; `manage profile create` and `manage profile select` do the same. Use when the owner changes an existing profile. | [CLI_MANAGE_profile_revise.md](CLI_MANAGE_profile_revise.md) |
| `select` | Runs the body's action on owner mode profiles: list them, show one, or set one, exactly as `manage profile create` and `manage profile revise` do. Use when reading or setting the profile the owner names. | [CLI_MANAGE_profile_select.md](CLI_MANAGE_profile_select.md) |
