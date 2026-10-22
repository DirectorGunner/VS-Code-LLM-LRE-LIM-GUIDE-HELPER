# kaizen.py improve blocker_eval

Investigate a codebase blocker with immutable observations, evidence, findings and limitations. Search requires a blocker ID. Recording findings never resolves the blocker.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the investigations of one blocker, given its id, newest first. Use before investigating a blocker again, to read what earlier investigations found. | [CLI_IMPROVE_blocker_eval_search.md](CLI_IMPROVE_blocker_eval_search.md) |
| `return` | Returns one blocker investigation by id with its question, method, observations, findings, limitations, subjects and evidence. Use when resolving a blocker or reviewing why it was cleared. | [CLI_IMPROVE_blocker_eval_return.md](CLI_IMPROVE_blocker_eval_return.md) |
| `create` | Records one investigation of a codebase blocker, bound to its current event and task revision: the question, method, observations, findings and limitations, with the tested files and registered evidence, each checked against its sha256. It runs no checks and never resolves the blocker. Use after reproducing or checking a blocker's condition and registering the evidence, before `adapt blocker resolve`, which needs the investigation's id. | [CLI_IMPROVE_blocker_eval_create.md](CLI_IMPROVE_blocker_eval_create.md) |
