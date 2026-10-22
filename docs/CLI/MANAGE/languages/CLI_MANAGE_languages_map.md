# kaizen.py manage languages map

[Area index and available verbs](CLI_MANAGE_languages.md).

Generates the maintenance index of every language folder from the packs' language metadata: docs/LANGUAGE_MAP.md for English and docs/languages/<language>/LANGUAGE_MAP.md for every other language with a pack. Use after adding, moving or splitting a language pack.

Use --generate to discover packs by their language metadata. Every source file must declare its language and role. No action, or --help immediately after the verb, displays help without writes. Write docs/LANGUAGE_MAP.md for English and docs/languages/<language>/LANGUAGE_MAP.md for every other language with a pack, each in its own language. Exclude caches, state and links. Errors identify file, field, example and action; preserve the previous map.

The answer's translation_drift counts the documents the language's SOURCES.json pins and lists each whose source or translation changed since its pin, whose header names another source digest, or is missing, and the English documents beside a tracked source that have no translation; the map lists them too.

Usage: `kaizen.py manage languages map [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--generate` | flag | generate the map of every language; preserve the file on failure |

Example: `kaizen.py manage languages map --generate`
