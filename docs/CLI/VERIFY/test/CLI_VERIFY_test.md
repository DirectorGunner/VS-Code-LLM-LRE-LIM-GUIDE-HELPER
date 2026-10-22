# kaizen.py verify test

Run a registered test target. A test module is fast or verbose by the seconds its last recorded run took, `last_seconds`, against `tests.verbose_threshold_seconds` in configuration.toml, and a module with no recorded run is fast. A lane target runs the lane's fast modules, the target `verbose` runs every verbose module of both lanes, and a module named directly runs whatever its class. Every run records each module's seconds, so a module that runs faster after a refactor is fast again on its next run.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Lists the test lanes and every registered test module with its selector, lane and subjects, or those matching text, with the registry's findings, such as a lane member without declarations. Use when choosing which test target covers a change, or checking that every lane member is registered. | [CLI_VERIFY_test_search.md](CLI_VERIFY_test_search.md) |
| `return` | Returns one registered test module, named by registry identity, selector or declared subject, with its lane, effect, subjects, the seconds of its last recorded run as last_seconds and the runtime class, fast or verbose, derived from them. Use when choosing a test target for a change or checking how a test module is declared. | [CLI_VERIFY_test_return.md](CLI_VERIFY_test_return.md) |
| `run` | Runs one test target, a lane, which runs the lane's fast modules, the target verbose, which runs every verbose module of both lanes, a registry identity, a declared subject or tests.<module>, records each module's seconds, and answers OK or FAILED with the exit code and the tail of the runner's output. With targets it resolves several targets before any runs, runs each as one target runs, and answers each one's result, OK only when every target passed. Use after changing code, to run the tests that cover it. | [CLI_VERIFY_test_run.md](CLI_VERIFY_test_run.md) |
