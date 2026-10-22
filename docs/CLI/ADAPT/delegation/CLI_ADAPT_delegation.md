# kaizen.py adapt delegation

Delegate programs, plans, research, tasks, or selected tasks using the design agreed with the user. Keep each assignment and its linked responses as retrievable packets.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds delegation packets by exact target, by text, or by state answered or unanswered. Use when tracking which assignments still wait for a worker's response. | [CLI_ADAPT_delegation_search.md](CLI_ADAPT_delegation_search.md) |
| `return` | Returns a saved request or response packet with its body, sources, integrity facts and linked packets. Use when giving an assignment to a worker, or when reviewing what a worker answered. | [CLI_ADAPT_delegation_return.md](CLI_ADAPT_delegation_return.md) |
| `prepare` | Saves an assignment packet for a program, plan, research record, task or chosen tasks, bound to the design specification agreed with the user and its source revisions. Use when handing bounded work to a subagent or another worker after the user's decisions are recorded and the specification is bound to the plan. | [CLI_ADAPT_delegation_prepare.md](CLI_ADAPT_delegation_prepare.md) |
| `accept` | Records a worker's response against the original request packet, which marks the request answered. Use when a delegated worker returns its result; the parent still reviews scope, changes and evidence, and checks them with `verify delegation check`, before completing any task. | [CLI_ADAPT_delegation_accept.md](CLI_ADAPT_delegation_accept.md) |

Workflow:

1. Agree on the design with the user; record decisions through scope question ask and scope answer create.
2. Organize the design into a small core and complete conditional files, each with a reading condition.
3. Bind that specification to a plan revision. Preparation help explains the manifest and binding.
4. Prepare an assignment for the chosen target; keep its final body within the configured character limit.
5. Return the saved request and give it to a worker. Your agent host launches the worker.
6. Track unanswered requests with search or adapt situation report for the whole hierarchy.
7. Accept the worker's response, linked to the original request.
8. Review scope, changes, and evidence; use verify delegation check before completing the work.

Open only the details for the step you need:
    kaizen.py adapt delegation prepare --help
    kaizen.py adapt delegation return --help
    kaizen.py adapt delegation search --help
    kaizen.py adapt delegation accept --help
    kaizen.py verify delegation check --help
