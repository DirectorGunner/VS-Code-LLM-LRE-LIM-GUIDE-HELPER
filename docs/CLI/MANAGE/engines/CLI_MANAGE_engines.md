# kaizen.py manage engines

Create, rename, delete and run reprose campaigns over document directories. A campaign's files live in generation/reprose/campaigns/<campaign ID>/ and its work in work/<campaign ID>/. Exactly one action flag selects what happens, so nothing here takes a payload file or selects a record by ID.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `reprose` | Reproses and conforms documentation for use by inference models: technical manuals become skill reference material, and documentation becomes more appropriate for model consumption once retrieval and graph relationships choose which file a model loads into context. Creates, renames, deletes, lists, searches and runs reprose campaigns, whose Codex or Claude Code workers under an AI controller rewrite a folder of Markdown documents and conform it into a skill whose folder and file names say what each file holds, and shuts down, stops and recovers their launches and previews and activates their content templates. Use to reprose or conform documentation, or to control a running campaign. | [CLI_MANAGE_engines_reprose.md](CLI_MANAGE_engines_reprose.md) |
