# kaizen.py adapt delegation return

Read the [area workflow and shared prerequisites](CLI_ADAPT_delegation.md) before using this command.

Returns a saved request or response packet with its body, sources, integrity facts and linked packets. Use when giving an assignment to a worker, or when reviewing what a worker answered.

Read the saved body, caller metadata, source routes, integrity facts, and request/result links. A request lists its recorded responses; a response identifies its request.

Give the saved assignment to a worker through your agent host. The host performs worker launch. For a program, open each member's core/index before executing that member. Open complete conditional files when their reading conditions apply.
The packet retains its original sources after later plan or Q&A changes. Check content_hash_verified and any source_integrity_ok/source_problems before relying on it; changed or missing managed files are reported.

To record the worker's response: kaizen.py adapt delegation accept --help.

Usage: `kaizen.py adapt delegation return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py adapt delegation return --id PACKET_ID --output_json`
